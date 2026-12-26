# Zippto Night Owl — Analytics & Executive Decision Repository

End-to-end, reproducible analytics submission answering:
> *"Are late-night (00:00–04:00 IST) orders making or losing money, and should Zippto continue, pivot, or shut down the program?"*

**Verdict: PIVOT** — End `free_delivery` immediately (Week 16 lift decayed to **−0.03%**, `p = 0.994`), keep **Bengaluru (4 stores)** and **Mumbai (4→3 consolidated stores)** at the ₹25 delivery fee, and **pause Gurugram & Hyderabad (8 stores)**.
Projected annualized P&L swing: **−₹41.05 L/yr → +₹8.13 L to +₹14.71 L/yr** (up to **+₹55.76 L/yr improvement**).

---

## Live Submission Links
- **Live Interactive Dashboard (Streamlit Cloud):** [https://zippto-night-owlgit-ivbngp6gbrizyapodz8ajg.streamlit.app/](https://zippto-night-owlgit-ivbngp6gbrizyapodz8ajg.streamlit.app/) *(works out-of-the-box, zero API key required)*
- **Report PDF (Page 1 = strictly 1-page CFO Memo M6):** [`report/Zippto_Night_Owl_Report.pdf`](https://github.com/Navaneeth15-28/zippto-night-owl/blob/main/report/Zippto_Night_Owl_Report.pdf)
- **Full Report (Markdown):** [`report/Zippto_Night_Owl_Report.md`](report/Zippto_Night_Owl_Report.md)
- **Live Walkthrough Defense Notes:** [`report/walkthrough_notes.md`](report/walkthrough_notes.md)
- **Data Quality Audit (M1):** [`report/phase1_dq_audit.md`](report/phase1_dq_audit.md)
- **Pure DuckDB SQL Deliverables:** [`sql/unit_economics.sql`](sql/unit_economics.sql), [`sql/12_questions.sql`](sql/12_questions.sql)

## Repository Structure
```text
├── .streamlit/config.toml         # Executive light theme config
├── dashboard/
│   ├── app.py                     # 6-tab Streamlit + Plotly dashboard
│   └── ask_the_data.py            # Read-only NL→DuckDB SQL chat (zero API key needed)
├── data/
│   ├── raw/                       # Unzipped dataset (orders, customers, stores, riders, costs)
│   └── cleaned/                   # zippto.duckdb (34 MB), Parquet, verified CSV/JSON outputs
├── report/
│   ├── Zippto_Night_Owl_Report.pdf
│   ├── Zippto_Night_Owl_Report.md
│   ├── phase1_dq_audit.md
│   ├── walkthrough_notes.md
│   └── figures/                   # 6 300-DPI report charts
├── sql/
│   ├── unit_economics.sql         # M2 SQL views (zero-order store-night safe)
│   └── 12_questions.sql           # M3 exact queries for Q1–Q12
├── src/
│   ├── clean_data.py              # Phase 1: cleaning pipeline & DuckDB builder
│   ├── unit_economics.py          # Phase 2: M2 waterfall & break-even model
│   ├── verify_12_questions.py     # Phase 3: M3 SQL ↔ Pandas verification
│   ├── experiment_analysis.py     # Phase 4: M4 SRM, ITT, novelty decay, SUTVA
│   ├── bonus_analyses.py          # Phase 5: Halo/habit DiD + 4-week HW forecast
│   ├── scenario_model.py          # CFO strategic scenarios P&L model
│   ├── generate_figures.py        # Publication-grade 300-DPI Matplotlib charts
│   ├── build_report.py            # Programmatic Markdown + ReportLab PDF builder
│   └── verify_all.py              # End-to-end automated reconciliation suite
└── requirements.txt
```

## Reproducing End-to-End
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
```

## Running & Deploying the Streamlit Dashboard
Run locally:
```bash
streamlit run dashboard/app.py
```

### Deploy on Streamlit Community Cloud (Zero API Key Required)
1. Push this repo to a **public GitHub repository** (ensure `data/cleaned/zippto.duckdb` and all `data/cleaned/*.csv|json` are committed — `zippto.duckdb` is 34 MB, safely below GitHub's 100 MB limit).
2. Go to [share.streamlit.io](https://share.streamlit.io) → **New app**.
3. Select your repo, branch `main`, and main file path: `dashboard/app.py`.
4. Click **Deploy!** — no secrets required. (*Optional:* add `OPENAI_API_KEY` in **App Settings → Secrets** to enable LLM-powered SQL generation in the **Ask the Data** tab; otherwise the deterministic NL→SQL DuckDB fallback works out-of-the-box.)

## Pre-Submission Public Links Checklist
- [x] GitHub repository is **Public** (`https://github.com/Navaneeth15-28/zippto-night-owl`)
- [x] Streamlit Community Cloud URL deployed **without** requiring an API key (`https://zippto-night-owlgit-ivbngp6gbrizyapodz8ajg.streamlit.app/`)
- [x] `report/Zippto_Night_Owl_Report.pdf` is committed and opens via direct GitHub link
- [x] All verification checks pass via `python src/verify_all.py` (30/30 passing)
