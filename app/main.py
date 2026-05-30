"""
FastAPI application — routes, WebSocket, file upload, job orchestration.
"""
from __future__ import annotations

import asyncio
import multiprocessing
import time
import uuid
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi import FastAPI, File, UploadFile, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles

from app.core.config import ALL_METRICS, DEFAULT_WORKERS, MAX_WORKERS
from app.core.engine import ColumnSpec, run_brute_force
from app.services.data_service import parse_and_validate, split_is_oos, get_column_stats
from app.services.report_service import build_html_report, export_html

BASE_DIR      = Path(__file__).parent
TEMPLATES_DIR = BASE_DIR / "templates"
CACHE_DIR     = BASE_DIR.parent / "data_cache"
CACHE_DIR.mkdir(exist_ok=True)

app = FastAPI(title="StaticPredictor", version="1.0.0")
app.mount("/static", StaticFiles(directory=str(TEMPLATES_DIR)), name="static")

_jobs:           dict[str, dict]           = {}
_ws_clients:     dict[str, list[WebSocket]] = {}
_cancelled_jobs: set[str]                  = set()

# ── In-memory parsed DataFrame cache (keyed by file_id) ─────────────────────
# Avoids re-parsing CSV from disk on every /api/run call.
_parsed_cache:   dict[str, pd.DataFrame]   = {}


# ── helpers ──────────────────────────────────────────────────────────────────

async def _broadcast(job_id: str, msg: dict):
    for ws in list(_ws_clients.get(job_id, [])):
        try:
            await ws.send_json(msg)
        except Exception:
            _ws_clients[job_id].remove(ws)


# ── SPA ──────────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def serve_spa():
    return (TEMPLATES_DIR / "index.html").read_text(encoding="utf-8")


# ── API ──────────────────────────────────────────────────────────────────────

@app.get("/api/cpu-count")
async def cpu_count():
    return {
        "count":   multiprocessing.cpu_count(),
        "default": DEFAULT_WORKERS,
        "max":     MAX_WORKERS,
    }


@app.get("/api/metrics")
async def list_metrics():
    return {"metrics": ALL_METRICS}


@app.post("/api/upload")
async def upload_files(files: list[UploadFile] = File(...)):
    results = []
    for f in files:
        raw = await f.read()
        try:
            info = parse_and_validate(raw, f.filename)
        except ValueError as e:
            results.append({"filename": f.filename, "error": str(e)})
            continue

        file_id    = str(uuid.uuid4())
        cache_path = CACHE_DIR / f"{file_id}.csv"
        cache_path.write_bytes(raw)

        # Cache the parsed DataFrame in memory so /api/run never re-parses
        _parsed_cache[file_id] = info["df"]

        results.append({
            "file_id":         file_id,
            "filename":        f.filename,
            "shape":           info["shape"],
            "columns":         info["columns"],
            "numeric_columns": info["numeric_columns"],
            "column_stats":    get_column_stats(info["df"]),
            "warnings":        info["warnings"],
        })
    return {"files": results}


@app.post("/api/run")
async def start_run(payload: dict):
    job_id = str(uuid.uuid4())
    _jobs[job_id]       = {"status": "queued", "payload": payload}
    _ws_clients[job_id] = []
    asyncio.create_task(_run_job(job_id, payload))
    return {"job_id": job_id}


@app.post("/api/cancel/{job_id}")
async def cancel_run(job_id: str):
    _cancelled_jobs.add(job_id)
    return {"status": "cancelling"}


async def _run_job(job_id: str, payload: dict):
    _cancelled_jobs.discard(job_id)
    _jobs[job_id]["status"] = "running"

    metric    = payload.get("metric", "win_rate")
    n_workers = min(int(payload.get("n_workers", DEFAULT_WORKERS)), MAX_WORKERS)
    is_ratio  = float(payload.get("is_ratio", 0.666))
    file_cfgs = payload.get("files", [])
    total     = len(file_cfgs)
    all_results = []

    for fi, fcfg in enumerate(file_cfgs):
        if job_id in _cancelled_jobs:
            _jobs[job_id]["status"] = "cancelled"
            await _broadcast(job_id, {"type": "error", "msg": "Search stopped by user."})
            return

        label      = fcfg.get("filename", f"File {fi+1}")
        file_id    = fcfg["file_id"]
        target_col = fcfg["target_col"]
        target_min = float(fcfg.get("target_min", 0.0))
        min_rows   = int(fcfg.get("min_rows", 100))
        target_min_pct = float(fcfg.get("target_min_pct", 0.5))
        features   = fcfg.get("features", [])

        await _broadcast(job_id, {
            "type": "progress", "file_idx": fi,
            "total_files": total, "pct": 0.0,
            "msg": f"[{fi+1}/{total}] Loading {label}…",
        })

        try:
            # Use in-memory cache; fall back to disk only if evicted
            if file_id in _parsed_cache:
                df = _parsed_cache[file_id]
            else:
                raw  = (CACHE_DIR / f"{file_id}.csv").read_bytes()
                info = parse_and_validate(raw, label)
                df   = info["df"]
                _parsed_cache[file_id] = df

            is_df, oos_df = split_is_oos(df, is_ratio=is_ratio)
        except Exception as e:
            await _broadcast(job_id, {"type": "error", "msg": str(e)})
            continue

        col_names      = list(df.columns)
        target_col_idx = col_names.index(target_col)
        is_arr  = np.ascontiguousarray(is_df.values,  dtype=np.float64)
        oos_arr = np.ascontiguousarray(oos_df.values, dtype=np.float64)

        col_specs = [
            ColumnSpec(
                name=f["name"],
                col_idx=col_names.index(f["name"]),
                range_min=float(f["range_min"]),
                range_max=float(f["range_max"]),
                step=float(f.get("step", 0.1)),
            )
            for f in features if f["name"] in col_names
        ]

        loop = asyncio.get_event_loop()

        def progress_callback(pct: float, msg: str):
            if job_id in _cancelled_jobs:
                raise RuntimeError("CANCELLED")
            asyncio.run_coroutine_threadsafe(
                _broadcast(job_id, {
                    "type": "progress", "file_idx": fi,
                    "total_files": total, "pct": round(pct, 1),
                    "msg": f"[{fi+1}/{total}] {label}: {msg}",
                }),
                loop,
            )

        start_t = time.time()
        try:
            rules = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: run_brute_force(
                    is_arr, oos_arr, col_names, target_col_idx,
                    col_specs, metric, target_min,
                    n_workers=n_workers,
                    progress_callback=progress_callback,
                    min_rows=min_rows,
                    target_min_pct=target_min_pct,
                ),
            )
        except Exception as e:
            if "CANCELLED" in str(e):
                _jobs[job_id]["status"] = "cancelled"
                await _broadcast(job_id, {"type": "error", "msg": "Search stopped by user."})
                return
            await _broadcast(job_id, {"type": "error", "msg": f"{label}: {e}"})
            continue

        duration = time.time() - start_t

        avg_target = float(df[target_col].mean())
        html = build_html_report(label, rules, metric, target_col,
                                 target_min, len(is_df), len(oos_df), duration, avg_target)
        report_dir = CACHE_DIR / job_id
        report_dir.mkdir(exist_ok=True)
        export_html(html, report_dir / f"report_{fi}.html")

        all_results.append({
            "file_idx":   fi,
            "filename":   label,
            "is_rows":    len(is_df),
            "oos_rows":   len(oos_df),
            "rules":      rules,
            "metric":     metric,
            "target_col": target_col,
            "target_min": target_min,
            "duration":   duration,
        })

    _jobs[job_id]["status"]  = "done"
    _jobs[job_id]["results"] = all_results
    await _broadcast(job_id, {"type": "done", "job_id": job_id})


@app.get("/api/results/{job_id}")
async def get_results(job_id: str):
    job = _jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@app.get("/api/report/{job_id}/{file_idx}/html")
async def dl_html(job_id: str, file_idx: int):
    p = CACHE_DIR / job_id / f"report_{file_idx}.html"
    if not p.exists():
        raise HTTPException(404, "Report not found")
    return FileResponse(str(p), media_type="text/html")




# ── WebSocket ─────────────────────────────────────────────────────────────────

@app.websocket("/ws/{job_id}")
async def ws_endpoint(websocket: WebSocket, job_id: str):
    await websocket.accept()
    _ws_clients.setdefault(job_id, []).append(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        if websocket in _ws_clients.get(job_id, []):
            _ws_clients[job_id].remove(websocket)
