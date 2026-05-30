# 📘 User Guide & Researcher Handbook — StaticPredictor

Welcome to the **StaticPredictor User Guide**. This document explains how researchers, quantitative analysts, and data scientists can use the engine to upload data, set target parameters, run brute-force searches, and evaluate out-of-sample statistical significance.

---

## 🧭 Step-by-Step Workflow

### 1. Ingesting Datasets (Upload Panel)
1. **Prepare your file**: Ensure your dataset is in `.csv` (comma-separated value) format. All columns of interest must contain numerical data. StaticPredictor automatically ignores column names with purely non-numeric variables.
2. **Handle encodings & separation**: StaticPredictor supports `UTF-8`, `UTF-16`, and other common formats. If you drop tab-delimited (`\t`) or semicolon-delimited (`;`) files, the engine automatically detects it.
3. **Automated Cleaning**: Upon upload, fully-empty columns are dropped, and missing numeric data (`NaN`) is automatically imputed with the column's median value. A warning notification will summarize any cleaning steps performed.

---

### 2. Customizing Search Rules (Configure Panel)

Once uploaded, navigate to the **Configure** panel to set up your analysis:

#### A. Define Column Roles
* **Feature**: Included in the brute-force search grid. The engine evaluates intervals on this column.
* **Target**: The column that contains your independent target variable (e.g. returns, outcome probabilities).
* **Ignore**: Skipped entirely by the engine to speed up calculations.

#### B. Setup Target Parameters
* **Target Column Minimum Value**: The default is auto-calculated as `Avg Target * 1.01` (representing a 1% outperformance baseline). Only rows where the Target Column meets or exceeds this value are counted as "wins".
* **Target Minimum Percentage (%)**: The minimum acceptable Win Rate required for an interval to be reported (e.g. `50%`). Rules falling below this are pruned immediately.
* **Minimum Rows Number**: The minimum size of the dataset filter matching a rule (defaults to `100` rows). This acts as a protection against small-sample noise.

#### C. Set the Splitting Ratio (IS / OOS Split)
Use the sliding bar to choose how the dataset is sliced sequentially:
* **📐 In-Sample (IS / Train)**: The historical data (e.g. first `80%`) used by the parallel engine to discover rules.
* **🛡️ Out-of-Sample (OOS / Validation)**: The future data (e.g. last `20%`) reserved exclusively for validation to test robustness and detect overfitting.

---

### 3. Running the Search (Run Panel)
Click **Start Brute-Force Search**. The dashboard will transition to the execution panel:
1. **Parallel In-Sample Search**: Displays live computation completion percentages.
2. **Out-of-Sample Verification**: Progress bar tracking validation of the top 10 rules.
3. **Live Engine Log**: Displays detailed real-time performance indicators and worker events.

---

### 4. Reading Results (Results Panel)

StaticPredictor presents a comprehensive tabular summary and a detailed list of rules:

#### A. Out-of-Sample Robustness Summary
The main summary table displays results in the following column order:
* **Rule**: Evaluated candidate number (Rule 1 through 10), ranked by their In-Sample Score.
* **Score**: The value of the chosen return metric computed on In-Sample (Train) data. It lets you quickly see which rule is numerically superior on training data.
* **Train Confidence**: The Win Rate (percentage of rows matching Target $\ge$ Min Value) on In-Sample (Train) data.
* **Support (Train)**: The number of rows in the training dataset that fall within the rule's criteria.
* **Out-of-Sample Confidence**: The Win Rate of the rule when tested on the validation (OOS) dataset.
* **Support (Out-of-Sample)**: The number of rows in the OOS validation dataset that fall within the rule's criteria.
* **Lift over Baseline**: The performance improvement of OOS Confidence compared to the OOS Baseline Win Rate.
* **Status**: Auto-classified robustness level based on the Lift:
  * ❌ **Overfitted (Collapses to baseline)**: Lift is $< 1.0\%$.
  * ⚠️ **Moderate**: Lift is between $1.0\%$ and $5.0\%$.
  * ✅ **Robust**: Lift is between $5.0\%$ and $7.0\%$.
  * ✅ **Extremely Robust**: Lift is $\ge 7.0\%$.

#### B. Discovered Rules Details
Displays the exact boundary constraints for each rule. For example:
* **Interval**: `0.5 <= B < 0.75` and `2.25 <= C < 4.0`.
* **In-Sample Chance (Train)**: In-sample performance and sample size details.

---

### 5. Exporting Standalone Reports
Click the **Download HTML Report** button to export a premium, styled standalone report containing all analysis figures, metadata, pillows, and the Out-of-Sample Robustness Summary to share with stakeholders.
