"""
Report compilation service — builds HTML reports for each file's results.
"""
from __future__ import annotations

import math
from datetime import datetime
from pathlib import Path

from app.core.config import METRIC_MEAN, METRIC_WIN_RATE, METRIC_R2, METRIC_TSTAT


def _fmt(val, decimals=4):
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return "—"
    return f"{float(val):.{decimals}f}"


def _metric_label(metric_id: str) -> str:
    return {
        METRIC_MEAN:     "Mean Target Value",
        METRIC_WIN_RATE: "Win Rate",
        METRIC_R2:       "R²",
        METRIC_TSTAT:    "T-Statistic",
    }.get(metric_id, metric_id)


def _cond_str(cond: dict) -> str:
    mode = cond["mode"]
    col  = cond["column"]
    if mode == "lower": return f"{col} ≥ {cond['lower']}"
    if mode == "upper": return f"{col} < {cond['upper']}"
    if mode == "both":  return f"{cond['lower']} ≤ {col} < {cond['upper']}"
    return col


def build_html_report(
    filename: str, rules: list[dict], metric_id: str,
    target_col: str, target_min: float, is_rows: int, oos_rows: int,
    duration: float, avg_target: float,
) -> str:
    metric_lbl = _metric_label(metric_id)
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # ── Build Out-of-Sample Robustness Summary and Discovered Rules Details ──
    broadest_support_idx = -1
    max_support = -1
    best_balance_idx = -1
    max_lift = -float('inf')

    top_rules = rules[:10]

    for idx, rule in enumerate(top_rules):
        n_rows = rule.get("n_rows", 0)
        if n_rows > max_support:
            max_support = n_rows
            broadest_support_idx = idx

        oos = rule.get("oos", {})
        baseline = rule.get("baseline_oos_win_rate", 0.0)
        win_rate = oos.get("win_rate")
        if win_rate is not None and not math.isnan(win_rate):
            lift = win_rate - baseline
            if lift > max_lift:
                max_lift = lift
                best_balance_idx = idx

    # OOS Robustness Summary Table rows
    oos_summary_rows = ""
    for idx, rule in enumerate(top_rules):
        oos = rule.get("oos", {})
        baseline = rule.get("baseline_oos_win_rate", 0.0)
        win_rate = oos.get("win_rate")
        has_oos = win_rate is not None and not math.isnan(win_rate)
        
        train_confidence = f"{rule.get('win_rate', 0.0) * 100:.2f}%" if rule.get("win_rate") is not None else "—"
        train_support = f"{rule.get('n_rows', 0)} rows" if rule.get("n_rows") is not None else "—"
        score_val = _fmt(rule.get("score"), 4)
        confidence = f"{win_rate * 100:.2f}%" if has_oos else "—"
        support = f"{oos.get('n_rows', 0)} rows" if oos.get('n_rows') is not None else "—"
        
        lift_html = "—"
        status_html = "—"
        
        if has_oos:
            lift = (win_rate - baseline) * 100
            lift_html = f"+{lift:.2f}%" if lift >= 0 else f"{lift:.2f}%"
            
            if lift < 1.0:
                status_html = '<span style="color:var(--red);font-weight:600">❌ Overfitted (Collapses to baseline)</span>'
            elif lift < 5.0:
                status_html = '<span style="color:var(--yellow);font-weight:600">⚠️ Moderate</span>'
            elif lift < 7.0:
                status_html = '<span style="color:var(--green);font-weight:600">✅ Robust</span>'
            else:
                status_html = '<span style="color:var(--green);font-weight:700">✅ Extremely Robust</span>'
                
        oos_summary_rows += f"""
        <tr>
          <td style="font-weight:700">Rule {idx + 1}</td>
          <td style="font-family:'JetBrains Mono',monospace;">{score_val}</td>
          <td>{train_confidence}</td>
          <td>{train_support}</td>
          <td>{confidence}</td>
          <td>{support}</td>
          <td style="font-family:'JetBrains Mono',monospace;font-weight:600">{lift_html}</td>
          <td>{status_html}</td>
        </tr>"""

    # Discovered Rules Details list items
    rule_desc_items = ""
    for idx, rule in enumerate(top_rules):
        sublabel = ""
        if idx == 0:
            sublabel = " (Highest In-Sample Probability)"
        elif idx == best_balance_idx and best_balance_idx != 0:
            sublabel = " (Best Balance & Most Robust)"
        elif idx == broadest_support_idx and broadest_support_idx != 0 and broadest_support_idx != best_balance_idx:
            sublabel = " (Broadest Support)"
            
        def _get_cond_html(c: dict) -> str:
            if c["mode"] == "lower":
                return f'{c["column"]} &gt;= {c["lower"]}'
            if c["mode"] == "upper":
                return f'{c["column"]} &lt; {c["upper"]}'
            return f'{c["lower"]} &lt;= {c["column"]} &lt; {c["upper"]}'

        conds_html = " <span style=\"color:var(--text-s);font-weight:500\">and</span> ".join(
            f'<code class="rule-code">{_get_cond_html(c)}</code>'
            for c in rule.get("conditions", [])
        ) or "(all rows)"
        
        win_rate = rule.get("win_rate", 0.0)
        n_rows = rule.get("n_rows", 0)
        
        rule_desc_items += f"""
        <div class="rule-desc-item" style="margin-bottom:0">
          <div style="font-weight:700;font-size:0.92rem;color:var(--text);margin-bottom:0.4rem">Rule {idx + 1}{sublabel}</div>
          <ul style="padding-left:1.2rem;color:var(--text-s);font-size:0.83rem;list-style-type:disc">
            <li style="margin-bottom:0.3rem"><strong>Interval</strong>: {conds_html}</li>
            <li><strong>In-Sample Chance (Train)</strong>: {win_rate * 100:.2f}% (Support: {n_rows} rows)</li>
          </ul>
        </div>"""

    best = rules[0] if rules else {}

    # Values for Pillows
    baseline_is = best.get("baseline_is_win_rate", 0.0)
    baseline_oos = best.get("baseline_oos_win_rate", 0.0)
    total_rows = is_rows + oos_rows
    baseline_is_str = f"{baseline_is * 100:.1f}%"
    baseline_oos_str = f"{baseline_oos * 100:.1f}%"
    duration_str = f"{duration:.2f}"
    avg_target_str = f"{avg_target:.4f}"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>StaticPredictor Report — {filename}</title>
<style>
@import url('https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;500;600;700;800&family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@400;500&display=swap');

:root {{
  --bg-base:     #080b14;
  --bg-layer1:   #0e1220;
  --bg-layer2:   #141828;
  --bg-card:     rgba(20,25,45,0.7);
  --border:      rgba(255,255,255,0.08);
  --border-h:    rgba(124,106,247,0.4);
  --accent:      #7c6af7;
  --accent-l:    #a78bfa;
  --accent-glow: rgba(124,106,247,0.25);
  --cyan:        #22d3ee;
  --cyan-glow:   rgba(34,211,238,0.2);
  --green:       #34d399;
  --red:         #f87171;
  --yellow:      #fbbf24;
  --text:        #e2e8f0;
  --text-s:      #94a3b8;
  --text-m:      #4b5563;
  --r-sm: 8px; --r-md: 12px; --r-lg: 18px; --r-xl: 24px;
  --shadow: 0 4px 24px rgba(0,0,0,0.4);
}}

*,*::before,*::after{{box-sizing:border-box;margin:0;padding:0;}}
body {{
  background: var(--bg-base);
  color: var(--text);
  font-family: 'Inter', sans-serif;
  min-height: 100vh;
  padding: 2rem;
  line-height: 1.6;
  position: relative;
}}

/* background mesh */
.bg-mesh{{
  position:fixed;inset:0;pointer-events:none;z-index:0;
  background:
    radial-gradient(ellipse 80% 60% at 20% 10%,rgba(124,106,247,.12) 0%,transparent 60%),
    radial-gradient(ellipse 60% 50% at 80% 80%,rgba(34,211,238,.08) 0%,transparent 60%),
    radial-gradient(ellipse 50% 40% at 50% 50%,rgba(52,211,153,.05) 0%,transparent 70%);
}}

.report-container {{
  position: relative;
  z-index: 1;
  max-width: 1200px;
  margin: 0 auto;
  width: 100%;
}}

/* ── Header ── */
.header{{
  display:flex;align-items:center;justify-content:space-between;
  padding:1rem 2rem;
  background:rgba(8,11,20,.85);backdrop-filter:blur(20px);
  border:1px solid var(--border);
  border-radius: var(--r-md);
  margin-bottom: 2rem;
}}
.header-logo{{
  display:flex;align-items:center;gap:.75rem;
  font-family:'Outfit',sans-serif;font-weight:800;font-size:1.3rem;
  background:linear-gradient(135deg,var(--accent-l),var(--cyan));
  -webkit-background-clip:text;-webkit-text-fill-color:transparent;
}}
.header-logo svg{{width:28px;height:28px;flex-shrink:0;}}
.header-subtitle{{color:var(--text-s);font-size:.8rem;}}
.header-badge{{
  background:var(--accent-glow);color:var(--accent-l);
  border:1px solid rgba(124,106,247,.3);
  border-radius:99px;padding:.3rem .9rem;font-size:.75rem;font-weight:600;
}}

/* ── Cards ── */
.card{{
  background:var(--bg-card);border:1px solid var(--border);
  border-radius:var(--r-lg);backdrop-filter:blur(16px);
  box-shadow:var(--shadow);
  margin-bottom: 1.5rem;
}}
.card-header{{
  padding:1.25rem 1.5rem;border-bottom:1px solid var(--border);
  display:flex;align-items:center;justify-content:space-between;
}}
.card-title{{
  font-family:'Outfit',sans-serif;font-weight:700;font-size:.95rem;
  display:flex;align-items:center;gap:.5rem;
}}
.card-body{{padding:1.5rem;}}

/* ── Pillows ── */
.pillows-row {{
  display: flex;
  gap: 0.75rem;
  margin-bottom: 1.5rem;
  flex-wrap: wrap;
}}
.result-pill {{
  padding: 0.4rem 1.0rem;
  border-radius: 999px;
  font-size: 0.8rem;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
}}

/* ── Results table ── */
.results-table{{width:100%;border-collapse:collapse;font-size:.79rem;}}
.results-table th{{
  padding:.7rem .85rem;background:rgba(20,24,40,.9);color:var(--text-s);
  font-size:.67rem;text-transform:uppercase;letter-spacing:.06em;
  font-weight:700;white-space:nowrap;border-bottom:1px solid var(--border);
  text-align: left;
}}
.results-table td{{padding:.6rem .85rem;border-bottom:1px solid rgba(255,255,255,.04);vertical-align:middle;}}
.results-table tr:hover td{{background:rgba(124,106,247,.06);}}
.results-table tr:last-child td{{border-bottom:none;}}

.cond-cell{{
  font-family:'JetBrains Mono',monospace;
  font-size:.71rem;
  color:var(--accent-l);
  max-width:280px;
  word-break:break-all;
}}

/* ── Rule descriptions and highlights ── */
.rule-desc-item {{
  background: rgba(255,255,255,0.015);
  border-left: 3px solid var(--accent);
  padding: 0.8rem 1.2rem;
  border-radius: 0 var(--r-md) var(--r-md) 0;
}}
.rule-code {{
  background: rgba(255, 255, 255, 0.05);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 4px;
  padding: 0.12rem 0.38rem;
  font-family: 'JetBrains Mono', monospace;
  font-size: 0.8rem;
  color: var(--yellow);
  word-break: break-all;
}}

@media(max-width:900px){{
  body {{ padding: 1rem; }}
  .header {{ flex-direction: column; gap: 1rem; align-items: flex-start; padding: 1rem; }}
  .header-subtitle {{ margin: 0.25rem 0; }}
}}
</style>
</head>
<body>

<div class="bg-mesh"></div>

<div class="report-container">

  <!-- Header -->
  <header class="header">
    <div class="header-logo">
      <svg viewBox="0 0 28 28" fill="none" xmlns="http://www.w3.org/2000/svg">
        <rect width="28" height="28" rx="8" fill="url(#grad1)"/>
        <defs>
          <linearGradient id="grad1" x1="0" y1="0" x2="28" y2="28" gradientUnits="userSpaceOnUse">
            <stop stop-color="#7c6af7"/><stop offset="1" stop-color="#22d3ee"/>
          </linearGradient>
        </defs>
        <polyline points="5,20 10,12 15,16 20,8" stroke="white" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" fill="none"/>
        <circle cx="20" cy="8" r="2" fill="white"/>
      </svg>
      StaticPredictor
    </div>
    <div class="header-subtitle">Local Automated Statistical Research &amp; Predictive Modeling Engine</div>
    <div class="header-badge">⚡ Report Export</div>
  </header>

  <!-- Title Section -->
  <div style="margin-bottom: 1.5rem; padding-left: 0.5rem;">
    <h1 style="font-family:'Outfit',sans-serif; font-size: 1.8rem; font-weight: 700; margin-bottom: 0.25rem;">📊 {filename}</h1>
    <p style="color: var(--text-s); font-size: 0.85rem;">
      Generated: {ts} &nbsp;·&nbsp; Metric: <strong style="color: var(--accent-l);">{metric_lbl}</strong> &nbsp;·&nbsp;
      Target: <strong style="color: var(--cyan);">{target_col}</strong> (min={target_min})
    </p>
  </div>

  <!-- Pillows Section -->
  <div class="pillows-row">
    <div class="result-pill" style="background:rgba(124,106,247,0.15);border:1px solid rgba(124,106,247,0.3);color:#a78bfa;">
      ⏱️ Processing Time: <strong style="color:#fff; margin-left: 0.25rem;">{duration_str}s</strong>
    </div>
    <div class="result-pill" style="background:rgba(34,211,238,0.15);border:1px solid rgba(34,211,238,0.3);color:#22d3ee;">
      🔢 Number of Rows: <strong style="color:#fff; margin-left: 0.25rem;">{total_rows:,}</strong>
    </div>
    <div class="result-pill" style="background:rgba(236,72,153,0.15);border:1px solid rgba(236,72,153,0.3);color:#f472b6;">
      🎯 Baseline (Train): <strong style="color:#fff; margin-left: 0.25rem;">{baseline_is_str}</strong>
    </div>
    <div class="result-pill" style="background:rgba(52,211,153,0.15);border:1px solid rgba(52,211,153,0.3);color:#34d399;">
      🎯 Baseline (OOS): <strong style="color:#fff; margin-left: 0.25rem;">{baseline_oos_str}</strong>
    </div>
    <div class="result-pill" style="background:rgba(251,191,36,0.15);border:1px solid rgba(251,191,36,0.3);color:#fbbf24;">
      📊 Avg Target Value: <strong style="color:#fff; margin-left: 0.25rem;">{avg_target_str}</strong>
    </div>
  </div>

  <!-- Out-of-Sample Robustness Summary -->
  <div class="card">
    <div class="card-header">
      <div class="card-title">🛡️ Out-of-Sample Robustness Summary</div>
    </div>
    <div class="card-body" style="padding:0">
      <div style="overflow-x:auto">
        <table class="results-table">
          <thead>
            <tr>
              <th>Rule</th>
              <th>Score</th>
              <th>Train Confidence</th>
              <th>Support (Train)</th>
              <th>Out-of-Sample Confidence</th>
              <th>Support (Out-of-Sample)</th>
              <th>Lift over Baseline</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {oos_summary_rows}
          </tbody>
        </table>
      </div>
    </div>
  </div>

  <!-- Discovered Rules Details -->
  <div class="card">
    <div class="card-header">
      <div class="card-title">📜 Discovered Rules Details</div>
    </div>
    <div class="card-body">
      <div style="display:flex;flex-direction:column;gap:1.25rem">
        {rule_desc_items}
      </div>
    </div>
  </div>

</div>
</body>
</html>"""


def export_html(html: str, path: Path) -> None:
    path.write_text(html, encoding="utf-8")
