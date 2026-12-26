# Zippto Night Owl — Profitability & Experiment Analysis

[![Live Dashboard](https://img.shields.io/badge/Streamlit-Live%20Dashboard-FF4B4B?logo=streamlit&logoColor=white)](https://zippto-night-owlgit-ivbngp6gbrizyapodz8ajg.streamlit.app/)
[![Report PDF](https://img.shields.io/badge/Report-PDF%20(5%20Pages)-4F46E5)](https://github.com/Navaneeth15-28/zippto-night-owl/blob/main/report/Zippto_Night_Owl_Report.pdf)
[![DuckDB](https://img.shields.io/badge/SQL-DuckDB-FFF000?logo=duckdb&logoColor=black)](sql/12_questions.sql)
[![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)](requirements.txt)

End-to-end analytics and decision-science submission evaluating:

> *"Are late-night (00:00–04:00 IST) orders making or losing money, and should Zippto continue, pivot, or shut down the program?"*

---

## Executive Verdict: **PIVOT**

Night Owl currently loses **−₹6.32 L over 8 weeks (−₹41.05 L annualized)** — not because night orders fail on variable economics, but because fixed store overhead in low-density cities and an uneconomic free-delivery promotion erode margins.

**Recommended Strategy:**
1. **End `free_delivery` immediately** — revert all users to the ₹25 night delivery fee (Week 16 lift decayed to **−0.03%**, `p = 0.994`).
2. **Keep Bengaluru (4 stores) and Mumbai (4→3 consolidated stores)** — both achieve profitability/break-even at the ₹25 fee.
3. **Pause Gurugram and Hyderabad (8 stores)** — together they account for **83.8%** of total Night Owl losses.

| Metric | Status Quo (50% FD, 16 stores) | Pivot A (BLR 4 + MUM 4, ₹25 fee) | Pivot B (BLR 4 + MUM 3 hub, ₹25 fee) |
|---|---:|---:|---:|
| **8-Week Full Night CM** | −₹6.32 L | **+₹1.25 L** | **+₹2.26 L** |
| **Annualized Full Night CM** | −₹41.05 L | **+₹8.13 L** | **+₹14.71 L** |
| **CM per Night Order** | −₹21.52 | **+₹6.69** | **+₹12.41** |
| **Annualized P&L Swing vs. Status Quo** | — | **+₹49.18 L/yr** | **+₹55.76 L/yr** |

---

## Deliverables & Live Links

| Deliverable | Link |
|---|---|
| **Live Interactive Dashboard** *(6 views + read-only "Ask the Data" SQL chat)* | [Open Streamlit App](https://zippto-night-owlgit-ivbngp6gbrizyapodz8ajg.streamlit.app/) |
| **Executive Report (PDF)** *(Page 1 = strictly 1-page CFO Memo M6)* | [Zippto_Night_Owl_Report.pdf](https://github.com/Navaneeth15-28/zippto-night-owl/blob/main/report/Zippto_Night_Owl_Report.pdf) |
| **Full Analytics Report (Markdown)** *(M1–M7 + Bonus 1–3)* | [Zippto_Night_Owl_Report.md](report/Zippto_Night_Owl_Report.md) |
| **Data Quality Audit (M1)** | [phase1_dq_audit.md](report/phase1_dq_audit.md) |
| **Walkthrough Defense Notes** | [walkthrough_notes.md](report/walkthrough_notes.md) |
| **SQL Views & 12 Questions (M2 & M3)** | [unit_economics.sql](sql/unit_economics.sql) · [12_questions.sql](sql/12_questions.sql) |

---

## Key Analytical Findings

- **M1 — Data Quality & Audit:** Reconciled **340,249** raw rows to **316,981** cleaned delivered orders (`340,249 − 3,702 dups − 900 test − 10,005 refunds − 8,661 cancelled = 316,981`). Identified **2,569 hidden cross-format duplicates** missed by naive row deduplication and **102,224 UTC-stamped rows (30.04%)** whose conversion to IST shifts **+5,506 net post-launch orders** into the night window and **171 orders** across the launch boundary.
- **M2 — Unit Economics:** Night orders earn **+₹48.71/order** variable CM, offset by **−₹70.23/order** fixed night store cost (16 stores × 56 nights × ₹2,300 = ₹20.61 L across 896 store-nights; 0 zero-order nights), yielding **−₹21.52/order** fully loaded vs. **+₹97.17/order** during the day. Only **1 of 16 stores (`SBEN01`, +₹0.25/ord)** is profitable today.
- **M3 — 12 Business Questions:** Every metric is computed in pure DuckDB SQL ([`sql/12_questions.sql`](sql/12_questions.sql)) and independently cross-verified in Pandas ([`src/verify_12_questions.py`](src/verify_12_questions.py)) to `≥ 2` decimal places.
- **M4 — A/B Experiment Readout:** Randomization and compliance pass (SRM `p = 0.339`, 100% fee compliance). Pooled 8-week ITT lift is **+14.85%** vs. **+66.37%** required to break even, reducing variable CM by **−₹12.48/assigned user (`p = 5.50e-48`)**. Weekly lift decays at **−4.26 pp/week (`p = 0.0022`)**, reaching **−0.03% in Week 16 (`p = 0.994`)**.
- **Bonus 1 — Halo / Habit Effect:** No daytime spillover detected. Causal ITT on post-launch day orders is **+0.95% (`p = 0.275`)**; stratum-matched DiD is **−0.0323 orders/user (`p = 0.256`)**; combined Night+Day variable CM/user is **−₹7.47 (`p = 0.020`)**.
- **Bonus 2 — 4-Week Demand Forecast (W17–W20):** Selected **Holt-Winters (Damped + Day-of-Week)** via W15–W16 holdout backtesting (**0.31% weekly MAPE**). Status-quo projection: **14,158 night orders** (95% PI: `13,673–14,641`), losing **−₹3.41 L** over 4 weeks.
- **Bonus 3 — "Ask the Data" Chat:** Integrated directly into the Streamlit dashboard with strictly read-only DuckDB SQL execution and a deterministic NL→SQL engine (no API key required; optional `OPENAI_API_KEY` supported).
- **M7 — AI Judgment Log:** Documents real bugs and traps caught during development (refund ratio bucket overlap, hidden cross-format duplicates, raw vs. delivered max-date night count, city vs. total forecast model mismatch, and PDF rendering/layout fixes).

---

## Repository Structure

```text
├── .streamlit/config.toml         # Dashboard light theme configuration
├── dashboard/
│   ├── app.py                     # 6-tab Streamlit + Plotly executive dashboard
│   └── ask_the_data.py            # Safe read-only NL→DuckDB SQL query engine
├── data/
│   ├── raw/                       # Source CSV/JSON dataset
│   └── cleaned/                   # zippto.duckdb (34 MB), Parquet, verified outputs
├── report/
│   ├── Zippto_Night_Owl_Report.pdf
│   ├── Zippto_Night_Owl_Report.md
│   ├── phase1_dq_audit.md
│   ├── walkthrough_notes.md
│   └── figures/                   # 6 300-DPI publication charts
├── sql/
│   ├── unit_economics.sql         # M2 SQL views (store-night spine safe)
│   └── 12_questions.sql           # M3 exact queries for Q1–Q12
├── src/
│   ├── clean_data.py              # M1 cleaning pipeline & DuckDB builder
│   ├── unit_economics.py          # M2 waterfall & break-even analysis
│   ├── verify_12_questions.py     # M3 SQL ↔ Pandas cross-verification
│   ├── experiment_analysis.py     # M4 SRM, ITT, novelty decay & SUTVA checks
│   ├── bonus_analyses.py          # Halo/habit DiD + 4-week HW forecast
│   ├── scenario_model.py          # Strategic P&L scenario modeling
│   ├── generate_figures.py        # 300-DPI Matplotlib figure generator
│   ├── build_report.py            # Programmatic Markdown + PDF report builder
│   └── verify_all.py              # End-to-end automated test & audit suite
└── requirements.txt
```

---

## Reproducing Locally

```bash
pip install -r requirements.txt

python src/clean_data.py
python src/unit_economics.py
python src/verify_12_questions.py
python src/experiment_analysis.py
python src/bonus_analyses.py
python src/scenario_model.py
python src/generate_figures.py
python src/build_report.py
python src/verify_all.py

streamlit run dashboard/app.py
```

---

## Tech Stack
`Python 3.11` · `DuckDB` · `Pandas` · `SciPy` · `Statsmodels` · `Plotly` · `Streamlit` · `Matplotlib` · `ReportLab`
