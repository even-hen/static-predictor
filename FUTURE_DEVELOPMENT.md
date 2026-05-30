# 🔮 Future Development Roadmap & Architectural Blueprint — StaticPredictor

This document serves as the primary technical specification for future engineering enhancements on the **StaticPredictor** codebase. It outlines core avenues for expanding search capabilities, mathematical metrics, scaling systems, and machine learning integrations.

---

## 📐 1. Integrating New Mathematical & Statistical Metrics

Currently, StaticPredictor supports four return metrics: **Win Rate**, **Mean Target Value**, **$R^2$**, and **T-Statistic**. Future developers can easily add new metrics by following this pattern:

### Standardized Interface
1. **Extend Constants**: In [config.py](file:///d:/Google%20Antigravity/StaticPredictor/app/core/config.py), declare the new metric identifier:
   ```python
   METRIC_SHARPE: str = "sharpe_ratio"
   ```
2. **Add to Fast Path**: In [engine.py:219](file:///d:/Google%20Antigravity/StaticPredictor/app/core/engine.py#L219) (`_fast_score`), implement a vectorized NumPy formula to bypass SciPy:
   ```python
   if metric == METRIC_SHARPE:
       mean_v = np.mean(target_vals)
       std_v  = np.std(target_vals, ddof=1)
       return float(mean_v / std_v) if std_v > 1e-9 else -math.inf
   ```
3. **Add to Enrichment Path**: In [engine.py:80](file:///d:/Google%20Antigravity/StaticPredictor/app/core/engine.py#L80) (`_compute_metric`), implement the high-precision version for the top 10 rules.

### Highly Requested Metrics
* **Sharpe / Sortino Ratio**: For financial risk-adjusted return analysis.
* **Information Coefficient (IC)**: Rank correlation between active feature values and targets.
* **F1-Score / Precision / Recall**: Traditional binary classification benchmarks.

---

## 🌳 2. Expanding Rule Topologies & Combinatorics

The current engine evaluates combinations of single-interval constraints per active feature combined with `AND` operators. The following extensions represent high-value architectural improvements:

### Multi-Variable Combinatorics
* **Current state**: Product of candidates of features.
* **Future state**: Allowing rules with $N$ active conditions from $M$ features ($N < M$).
* **Implementation Plan**: Modify the combination builder to use `itertools.combinations` to select a subset of active columns, then perform the candidate cross product.

### OR operators & Logic Tree Topologies
* **The Goal**: Enabling rule sets like `(A >= 0.5 AND B < 2) OR (C >= 1.5)`.
* **Implementation**:
  * Instead of a 1D index tuple, express rules as small decision trees.
  * Vectorize tree execution using compiled Python (Cython or Numba) to compile boolean logic expressions dynamically.

---

## ⚡ 3. Scaling & Hardware Acceleration

Evaluating millions of combinations dynamically on local CPUs will eventually encounter limits. The engine can be scaled with:

### A. GPU Acceleration (CUDA / PyTorch)
* **The Concept**: Boolean mask operations are extremely efficient on GPUs.
* **Implementation**:
  * Upload the dataset `is_data` and all candidate mask matrices as pre-computed boolean tensors directly onto GPU VRAM using **PyTorch**.
  * Use PyTorch's native parallel GPU bitwise operations to check rule activations. This can boost evaluation speeds to **10M+ combinations per second**.

### B. Distributed Workers (Ray / Celery)
* **The Concept**: Distributing grid chunks across a local cluster or cloud network.
* **Implementation**:
  * Replace the local `ProcessPoolExecutor` in [engine.py](file:///d:/Google%20Antigravity/StaticPredictor/app/core/engine.py) with a **Ray** cluster context.
  * Workers pull chunk tasks from a centralized broker and stream discovered results back to the primary FastAPI controller.

---

## 🤖 4. Machine Learning & Ensemble Modeling Interfaces

StaticPredictor operates at the boundary of mathematical rule mining and machine learning. Integrating both paradigms represents a major future improvement:

### A. Auto-Exporting to Scikit-Learn Estimators
* Build an API endpoint `/api/export/model` that converts the top-ranked rules into custom scikit-learn compatible classifiers (`RuleEnsembleClassifier`).
* This enables developers to fit rules directly into standard model validation pipelines:
  ```python
  from sklearn.model_selection import cross_val_score
  model = RuleEnsembleClassifier(rules=selected_rules)
  scores = cross_val_score(model, X, y, cv=5)
  ```

### B. Using Rule Miners as Feature Generators
* Mine robust rules to generate new synthetic boolean columns (e.g. `rule_1_active = 1 else 0`).
* Feed these sparse boolean vectors into gradient-boosted trees (e.g., XGBoost, LightGBM) to significantly improve model explainability and linear baseline modeling.
