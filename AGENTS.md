# 🤖 AI Agent & Developer Hand-off Guidelines — StaticPredictor

Welcome, Agent! This document outlines the architecture, extreme performance optimizations, and critical design decisions of the **StaticPredictor** codebase to help you build, test, and maintain this application smoothly.

---

## 📂 Core File Map & Architecture

```
StaticPredictor/
├── .venv/                         # Dedicated isolated virtual environment
├── app/                           # Backend & frontend codebase
│   ├── core/
│   │   ├── config.py              # Enums, bounding modes, constants
│   │   └── engine.py              # Parallel brute-force search calculations (Optimized)
│   ├── services/
│   │   ├── data_service.py        # CSV parsing, automated cleaning, In-Sample/OOS split
│   │   └── report_service.py      # Standalone HTML and PDF (WeasyPrint) report compilers
│   ├── templates/                 # SPA static elements
│   │   ├── css/style.css          # Premium Dark Theme style definitions (Glassmorphism)
│   │   ├── js/app.js              # State manager, WS connection, Chart.js wrappers
│   │   └── index.html             # Layout and template panels
│   └── main.py                    # FastAPI app, WS router, DataFrame cache manager
├── data_cache/                    # Ingested datasets and compiled search reports
├── run.py                         # FastAPI uvicorn runner
├── PRD.md                         # Product Requirements Document
└── AGENTS.md                      # This hand-off document
```

---

## ⚡ High-Performance Optimization Architecture

StaticPredictor uses a highly customized, dual-phase brute-force search engine designed to evaluate **200K+ combinations per second** on local CPUs. When making changes, keep these core speed optimizations intact:

### 1. Zero-IPC Shared Array Initialization (`_worker_init`)
* **The Problem**: Standard `ProcessPoolExecutor.submit()` pickles the full training array (`is_data`) and sends it over IPC on *every single chunk*, creating a massive serialization bottleneck.
* **The Solution**: Data arrays are passed **exactly once per worker** when the process spawns via the `_worker_init` initializer. The worker stores this in module-level global variables (`_W_DATA`, etc.), reducing chunk IPC overhead to near zero.

### 2. Pre-computed Column Mask Matrices
* **The Problem**: Performing string comparisons (`mode == BOUND_BOTH`) and array allocations per combination inside the parallel hot loop is extremely slow.
* **The Solution**: Before starting the search, the engine pre-computes boolean mask matrices for every column spec.
* **The Loop**: Combinations are represented as index tuples. Filtering a multi-variable combination is reduced to simple bitwise index lookups:
  ```python
  mask = np.ones(n_rows, dtype=bool)
  for col_i, cand_i in enumerate(cand_indices):
      mask &= col_masks[col_i][cand_i]
  ```

### 3. Vectorized Analytical NumPy Formulas
* Bypasses heavy library initializations (SciPy, Scikit-Learn) inside parallel loops.
* **T-Statistic**: Computes `(mean - H0) / (std / sqrt(n))` directly via vectorized NumPy.
* **R² Linear Regression**: Computes analytically using the Pearson correlation formula `R² = cov(x, y)² / (var(x) * var(y))`.
* High-precision SciPy/sklearn evaluations are only executed on the **top 10 rules** during parent enrichment phase.

### 4. In-Memory Upload Cache
* In `main.py`, an in-memory dictionary `_parsed_cache` stores the parsed Pandas DataFrames upon `/api/upload`.
* When `/api/run` triggers, it pulls the data directly from memory, completely bypassing costly disk re-reads, encoding checks, and type coercions.

---

## 🎨 Premium UI Components & Visual Layout

* **Design**: Vibrant premium dark-mode theme utilizing harmonized Tailwind-like colors, glassmorphism (`backdrop-filter: blur()`), and continuous progress micro-animations.
* **Pillows Section**: Displays a horizontal flex row with pink, cyan, purple, and gold styled chips representing:
  * ⏱️ Processing Time
  * 🔢 Number of Rows
  * 🎯 Baseline (Train): `fmtPct(baselineIs)`
  * 🎯 Baseline (OOS): `fmtPct(baselineOos)`
  * 📊 Avg Target Value
* **Discovered Rules Details**: Stacked cleanly inside a **vertical flex list** container (`display:flex;flex-direction:column;gap:1.25rem`) rather than a multi-column grid, enabling clean reading of complex multi-variable intervals.

---

## 🎯 Target Minimum Auto-Calculation

* When a file is uploaded, the default Target Minimum Value is initialized to `Math.round(avg_target * 1.01)`.
* When the user changes a column's role to "Target" inside the config UI, the app automatically triggers a recalculation:
  ```javascript
  const targetMean = state.files[fi]?.column_stats?.[state.configs[fi].target_col]?.mean ?? 0;
  state.configs[fi].target_min = Math.round(targetMean * 1.01);
  ```

---

## 🛠️ Verification & Sandbox Running

* **Spawning Dev Server**:
  ```bash
  .venv\Scripts\python.exe run.py
  ```
  Runs Uvicorn on `http://127.0.0.1:8000` with WatchFiles reloader enabled.

* **Offline Script Testing**:
  * **Small search space validation**:
    ```bash
    $env:PYTHONPATH="."; .venv\Scripts\python.exe C:\Users\Ivan\.gemini\antigravity\brain\7106ef47-0a09-4104-bbe1-907bacc1c1bc\scratch\test_correct_engine_small.py
    ```
  * **Full brute-force test suite (194K combinations)**:
    ```bash
    $env:PYTHONPATH="."; .venv\Scripts\python.exe C:\Users\Ivan\.gemini\antigravity\brain\7106ef47-0a09-4104-bbe1-907bacc1c1bc\scratch\test_correct_engine.py
    ```

Keep these optimizations and configurations solid as you extend the system! Good luck coding!
