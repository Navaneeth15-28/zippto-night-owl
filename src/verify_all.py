"""
Automated End-to-End Verification & Reconciliation Suite (Zippto Night Owl).

Checks:
  1. Phase 1 reconciliation (raw - dups - test - refunds - cancelled == cleaned)
  2. Unique order_ids, valid IST timestamps, zero orphan refunds, 56 nights / 896 store-nights
  3. Phase 2 SQL <-> Pandas unit economics exact match (< ₹0.01)
  4. Phase 3 all 12 questions present & non-empty
  5. Phase 4 & 5 outputs exist and pass sanity bounds
  6. Phase 6 dashboard syntax & Ask-the-Data deterministic SQL smoke test (read-only)
  7. Phase 7 report PDF, Markdown, figures, and walkthrough notes exist & non-empty
"""

from __future__ import annotations

import json
import py_compile
import sys
from pathlib import Path
import duckdb
import pandas as pd

ROOT_DIR = Path(__file__).resolve().parents[1]
CLEAN_DIR = ROOT_DIR / "data" / "cleaned"
REPORT_DIR = ROOT_DIR / "report"
DASH_DIR = ROOT_DIR / "dashboard"
DB_PATH = CLEAN_DIR / "zippto.duckdb"


def main() -> None:
    failures: list[str] = []

    def check(cond: bool, msg: str) -> None:
        if cond:
            print(f"  [PASS] {msg}")
        else:
            print(f"  [FAIL] {msg}")
            failures.append(msg)

    print("=" * 72)
    print("ZIPPTO NIGHT OWL — END-TO-END VERIFICATION SUITE")
    print("=" * 72)

    # 1. Database & Phase 1 reconciliation
    with duckdb.connect(str(DB_PATH), read_only=True) as con:
        raw_n = con.execute("SELECT COUNT(*) FROM raw_orders").fetchone()[0]
        dup_n = con.execute("SELECT COUNT(*) FROM raw_orders WHERE is_order_id_dup").fetchone()[0]
        test_u = con.execute("SELECT COUNT(DISTINCT order_id) FROM raw_orders WHERE is_test").fetchone()[0]
        ref_u = con.execute("SELECT COUNT(*) FROM refunds_clean").fetchone()[0]
        canc_u = con.execute("SELECT COUNT(*) FROM orders_cancelled").fetchone()[0]
        deliv_u = con.execute("SELECT COUNT(*) FROM orders_delivered").fetchone()[0]
        deliv_dist = con.execute("SELECT COUNT(DISTINCT order_id) FROM orders_delivered").fetchone()[0]
        early_hrs = con.execute("SELECT COUNT(*) FROM orders_delivered WHERE ist_hour IN (4, 5)").fetchone()[0]
        sn_cnt = con.execute("SELECT COUNT(*) FROM store_nights").fetchone()[0]
        sn_cost = con.execute("SELECT SUM(fixed_cost_inr) FROM store_nights").fetchone()[0]
        orphans = con.execute("SELECT COUNT(*) FROM refunds_clean r LEFT JOIN orders_delivered o ON r.base_order_id = o.order_id WHERE o.order_id IS NULL").fetchone()[0]
        view_cnt = con.execute("SELECT COUNT(*) FROM v_orders_enriched").fetchone()[0]

        # SQL vs Pandas UE check
        sql_ue = con.execute("SELECT * FROM v_ue_night_vs_day").df().set_index("period")

    check(raw_n - dup_n - test_u - ref_u - canc_u == deliv_u, f"Exact row waterfall ({raw_n:,} - {dup_n:,} - {test_u:,} - {ref_u:,} - {canc_u:,} == {deliv_u:,})")
    check(deliv_u == deliv_dist, "Zero duplicate order_ids in orders_delivered")
    check(view_cnt == deliv_u, "Zero fan-out in v_orders_enriched")
    check(early_hrs == 0, "Zero delivered orders in 04:00-05:59 IST post-conversion")
    check(orphans == 0, "Zero orphan refunds")
    check(sn_cnt == 896 and abs(sn_cost - 2060800.0) < 0.01, f"Exact store-night spine (896 store-nights = ₹20,60,800)")

    # 2. Phase 2 CSV <-> SQL match
    ue_csv = pd.read_csv(CLEAN_DIR / "ue_night_vs_day.csv").set_index("period")
    for p in ["Night (00-04 IST)", "Day (04-24 IST)"]:
        diff = abs(float(sql_ue.loc[p, "full_cm_per_order"]) - float(ue_csv.loc[p, "full_cm_per_order"]))
        check(diff < 0.01, f"UE {p} SQL <-> CSV match (diff = {diff:.6f})")

    # 3. Phase 3 12 questions
    q12 = pd.read_csv(CLEAN_DIR / "q12_answers.csv")
    check(len(q12) == 12 and q12["Exact_Answer"].notna().all() and q12["SQL_Query"].notna().all(), "All 12 business questions populated with SQL")

    # 4. Phase 4 & 5 outputs
    exp_s = json.loads((CLEAN_DIR / "exp_summary.json").read_text(encoding="utf-8"))
    bon_s = json.loads((CLEAN_DIR / "bonus_summary.json").read_text(encoding="utf-8"))
    check(not exp_s["srm"]["srm_detected"], f"SRM check passed (p={exp_s['srm']['p_value']})")
    check(len(bon_s["forecast_4wk"]["backtest_w15_w16"]) == 4, "All 4 forecast models backtested")

    # 5. Phase 6 syntax & Ask-the-Data smoke tests
    for pyf in [DASH_DIR / "app.py", DASH_DIR / "ask_the_data.py"]:
        try:
            py_compile.compile(str(pyf), doraise=True)
            check(True, f"Syntax OK: {pyf.name}")
        except py_compile.PyCompileError as e:
            check(False, f"Syntax error in {pyf.name}: {e}")

    sys.path.insert(0, str(DASH_DIR))
    from ask_the_data import answer_question, is_safe_select

    check(not is_safe_select("DROP TABLE orders_delivered"), "Ask-the-Data blocks DROP statements")
    for test_q in [
        "Which city has the worst night margin?",
        "Show weekly experiment novelty lift",
        "Rank all 16 night stores",
        "Compare night vs day refund rates",
        "Show duplicate and UTC counts",
        "What is night repeat rate in Bengaluru?",
    ]:
        res = answer_question(test_q, DB_PATH)
        check(res["error"] is None and len(res["df"]) > 0, f"Ask-the-Data OK: '{test_q}' ({len(res['df'])} rows)")

    # 6. Phase 7 report artifacts
    for p in [
        REPORT_DIR / "Zippto_Night_Owl_Report.pdf",
        REPORT_DIR / "Zippto_Night_Owl_Report.md",
        REPORT_DIR / "walkthrough_notes.md",
        REPORT_DIR / "phase1_dq_audit.md",
        REPORT_DIR / "figures" / "fig1_ue_waterfall.png",
        REPORT_DIR / "figures" / "fig2_city_store_margin.png",
        REPORT_DIR / "figures" / "fig3_novelty_decay.png",
        REPORT_DIR / "figures" / "fig4_experiment_city_cm.png",
        REPORT_DIR / "figures" / "fig5_halo_did.png",
        REPORT_DIR / "figures" / "fig6_forecast_scenarios.png",
    ]:
        check(p.exists() and p.stat().st_size > 1000, f"Artifact present: {p.name} ({p.stat().st_size/1024:.1f} KB)")

    print("=" * 72)
    if failures:
        print(f"FAILED: {len(failures)} check(s)")
        sys.exit(1)
    print("ALL VERIFICATION CHECKS PASSED!")
    print("=" * 72)


if __name__ == "__main__":
    main()
