# 📈 StaticPredictor — Local Statistical Research & Predictive Modeling Engine

Welcome to **StaticPredictor**, a premium, high-performance, local brute-force statistical research engine. It is designed to analyze millions of parameter combinations per second entirely on local hardware, mining robust feature-interval predictive rules and validating them against a sequential out-of-sample (OOS) dataset to prevent overfitting.

StaticPredictor features a state-of-the-art dual-phase brute-force search engine, an in-memory upload cache, and a stunning, responsive, glassmorphic dark-theme Single Page Application (SPA).

---

## 📂 Core Architecture & File Map

```
StaticPredictor/
├── .venv/                         # Dedicated isolated Python virtual environment
├── app/                           # Backend & frontend codebase
│   ├── core/
│   │   ├── config.py              # Configuration defaults, metric types, bound modes
│   │   └── engine.py              # Parallel brute-force search engine (zero-IPC, pre-computed masks)
│   ├── services/
│   │   ├── data_service.py        # CSV parsing, automated cleaning, median coercion, IS/OOS split
│   │   └── report_service.py      # Standalone HTML report compilers (with inline dark styling)
│   ├── templates/                 # SPA static elements
│   │   ├── css/style.css          # Premium Dark Theme style definitions (Glassmorphism)
│   │   ├── js/app.js              # State manager, WS connection, results rendering, formatting
│   │   └── index.html             # Layout and responsive template panels
│   └── main.py                    # FastAPI application, WS router, DataFrame cache manager
├── data_cache/                    # Saved uploaded datasets and compiled HTML reports
├── run.py                         # FastAPI uvicorn runner (entry point)
├── README.md                      # This master developer & developer onboarding guide
├── USER_INSTRUCTIONS.md           # Business & researcher user handbook
└── FUTURE_DEVELOPMENT.md          # Architectural blueprints and roadmap for extension
```

---

## ⚡ High-Performance Optimization Architecture

Evaluating hundreds of thousands of multi-variable combinations per second in Python is highly challenging due to interpreter overhead and the Global Interpreter Lock (GIL). StaticPredictor bypasses these bottlenecks using four critical architectural pillars:

### 1. Zero-IPC Shared Array Initialization (`_worker_init`)
* **The Bottleneck**: Standard `ProcessPoolExecutor.submit()` pickling large training datasets (`is_data`) and transmitting them via Inter-Process Communication (IPC) for every parallel chunk slows operations exponentially.
* **The Optimization**: The training array is sent **exactly once** to each worker process when the process pool spawns via the `_worker_init` initializer. The child processes save this in module-level global variables (`_W_DATA`, etc.), reducing chunk IPC payload sizes to small arrays of integers (tuples of index candidates).

### 2. Pre-computed Column Mask Matrices
* **The Bottleneck**: Performing string matching or allocating memory inside the parallel hot search loops is extremely slow.
* **The Optimization**: Prior to initiating the search, the engine pre-computes two-dimensional boolean mask matrices for every column threshold candidate.
* **The Hot Loop**: Multi-column combinations are represented as integer index tuples. Rebuilding a multi-variable combination is reduced to simple, highly efficient bitwise NumPy operations:
  ```python
  mask = np.ones(n_rows, dtype=bool)
  for col_i, cand_i in enumerate(cand_indices):
      mask &= col_masks[col_i][cand_i]
  ```

### 3. Vectorized NumPy Calculations
* StaticPredictor strictly avoids importing heavy high-level modeling libraries (like SciPy or Scikit-Learn) inside the parallelized child processes.
* **Statistical Metrics**:
  * **T-Statistic**: Calculated directly using vectorized NumPy: `(mean - H0) / (std / sqrt(n))`.
  * **R² Linear Regression Fit**: Calculated analytically using the Pearson correlation coefficient squared formula: `R² = cov(x, y)² / (var(x) * var(y))`.
* High-precision library imports (e.g. Scipy's t-test and Scikit-Learn's linear regression predictor) are **only executed on the top 10 rules** during the final parent enrichment phase.

### 4. In-Memory Upload Cache
* An in-memory dictionary `_parsed_cache` in `main.py` stores parsed Pandas DataFrames immediately upon file upload.
* When `/api/run` triggers, it pulls the data directly from RAM, bypassing expensive disk re-reads, encoding checks, and type coercions.

---

## 🎨 Premium Dark UI Design Systems

The frontend is a beautifully designed Single Page Application adopting modern glassmorphism design tokens:
* **Background Layer**: Continuous animated background mesh gradients using HSL tailored colors (`#7c6af7`, `#22d3ee`, `#34d399`).
* **Visual Components**: Premium glassmorphism (`backdrop-filter: blur(16px); background: rgba(20, 25, 45, 0.7)`), interactive sliding dividers for training/validation splits, and micro-shimmer progress indicators.
* **Flex Layout**: Displays rules sequentially in an elegant vertical container list rather than a cramped table, highlighting the complex boundary equations clearly.

---

## 🚀 Setting Up the Environment & Running Locally

### 1. Requirements
* Python 3.10+ (recommended 3.11/3.12)
* Windows, macOS, or Linux (optimized for Windows `spawn` multiprocessing context)

### 2. Sandbox Setup
1. Create a dedicated virtual environment:
   ```bash
   python -m venv .venv
   ```
2. Activate the virtual environment:
   * **Windows Powershell**:
     ```powershell
     .venv\Scripts\Activate.ps1
     ```
   * **Linux/macOS**:
     ```bash
     source .venv/bin/activate
     ```
3. Install dependencies:
   ```bash
   pip install fastapi uvicorn pandas numpy scipy scikit-learn watchfiles
   ```

### 3. Spawning the Dev Server
Launch the application locally with hot-reloading enabled:
```bash
.venv\Scripts\python.exe run.py
```
This runs Uvicorn on `http://127.0.0.1:8000` with WatchFiles reloader enabled.

---

## 🛠️ Offline Verification & Test Suites

We provide test scripts located in your workspace scratch files. Verify correctness with:
* **Small Search Space Validation**:
  ```bash
  $env:PYTHONPATH="."; .venv\Scripts\python.exe C:\Users\Ivan\.gemini\antigravity\brain\7106ef47-0a09-4104-bbe1-907bacc1c1bc\scratch\test_correct_engine_small.py
  ```
* **Full Brute-Force Verification (194K+ Combinations)**:
  ```bash
  $env:PYTHONPATH="."; .venv\Scripts\python.exe C:\Users\Ivan\.gemini\antigravity\brain\7106ef47-0a09-4104-bbe1-907bacc1c1bc\scratch\test_correct_engine.py
  ```

---

## 🧭 Developer Onboarding & Contribution Guidelines

If you are developing new features for StaticPredictor, follow these guidelines:
1. **Maintain Zero-IPC Overhead**: Never pass Pandas DataFrames or large arrays directly through executor chunk calls. Keep child arguments restricted to simple integers/index mappings.
2. **Optimize UI Flow**: Keep the CSS clean and responsive. Avoid ad-hoc styling; utilize established CSS custom properties in [style.css](file:///d:/Google%20Antigravity/StaticPredictor/app/templates/css/style.css).
3. **Respect Core Splits**: Keep the sequential temporal split (In-Sample first, Out-of-Sample second) as it preserves temporal causality, preventing data leakage in financial or chronological datasets.
