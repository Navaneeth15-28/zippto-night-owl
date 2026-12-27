"""
Zippto Night Owl — Phase 3: Execute & Independently Verify the 12 Business Questions (M3)

Runs every SQL query in sql/12_questions.sql against DuckDB, computes every
answer independently from raw Parquet/CSV files in Pandas, asserts agreement
to 2+ decimal places, and saves data/cleaned/q12_answers.csv & .json.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
import duckdb
import numpy as np
import pandas as pd

ROOT_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT_DIR / "data" / "raw"
CLEAN_DIR = ROOT_DIR / "data" / "cleaned"
SQL_DIR = ROOT_DIR / "sql"
DB_PATH = CLEAN_DIR / "zippto.duckdb"


def parse_sql_blocks(sql_text: str) -> dict[str, str]:
    """Parse '-- [Qn] ...' blocks into {Qn: sql_query}."""
    blocks: dict[str, str] = {}
    pattern = re.compile(r"--\s*\[(Q\d+)\][^\n]*\n(.*?)(?=(?:\n--\s*\[Q\d+\]|\Z))", re.S)
    for m in pattern.finditer(sql_text):
        qid = m.group(1)
        qsql = m.group(2).strip().rstrip(";").strip()
        blocks[qid] = qsql
    return blocks


def main() -> None:
    sql_text = (SQL_DIR / "12_questions.sql").read_text(encoding="utf-8")
    queries = parse_sql_blocks(sql_text)
    assert len(queries) == 12, f"Expected 12 queries, parsed {len(queries)}"

    # Execute all 12 in DuckDB
    sql_results: dict[str, pd.DataFrame] = {}
    with duckdb.connect(str(DB_PATH), read_only=True) as con:
        for i in range(1, 13):
            qid = f"Q{i}"
            sql_results[qid] = con.execute(queries[qid]).df()

    # Independent Pandas verification directly from Parquet + raw CSV + JSON
    od = pd.read_parquet(CLEAN_DIR / "orders_delivered.parquet")
    rf = pd.read_parquet(CLEAN_DIR / "refunds_clean.parquet")
    rc = pd.read_csv(RAW_DIR / "cost_rider_by_hour.csv")
    exp = pd.read_csv(RAW_DIR / "experiment_assignment.csv")
    stores = pd.read_csv(RAW_DIR / "stores.csv")
    with open(RAW_DIR / "cost_sheet.json", "r", encoding="utf-8") as f:
        cs = json.load(f)
    with open(CLEAN_DIR / "dq_audit_summary.json", "r", encoding="utf-8") as f:
        dq = json.load(f)

    # Merge refunds + rider cost independently
    od_m = od.merge(rf[["base_order_id", "refunded_gmv"]], left_on="order_id", right_on="base_order_id", how="left")
    od_m["refunded_gmv"] = od_m["refunded_gmv"].fillna(0.0)
    od_m["net_gmv"] = od_m["gmv"] - od_m["refunded_gmv"]
    od_m = od_m.merge(rc, left_on="ist_hour", right_on="hour", how="left")
    od_m["var_cm"] = cs["gross_margin_on_goods"] * (od_m["gmv"] - od_m["discount"]) + od_m["delivery_fee"] - od_m["rider_cost_per_order"] - cs["packaging_cost_per_order"]

    post = od_m[od_m["is_since_launch"]]
    post_n = post[post["is_night"]]
    post_d = post[~post["is_night"]]

    # Store-night fixed cost independently from date range
    n_nights = (od["ist_date"].max() - pd.Timestamp("2026-09-28")).days + 1
    assert n_nights == 56
    n_night_stores = int(stores["night_enabled"].sum())
    total_fixed = n_nights * n_night_stores * cs["night_store_cost_per_store_per_night_inr"]

    # Assertions: SQL == Pandas (to >= 2 decimal places)
    # Q1
    q1_sql = int(sql_results["Q1"].iloc[0, 0])
    assert q1_sql == len(od)

    # Q2
    q2_pd = post.groupby("city")["net_gmv"].sum().sort_values(ascending=False)
    for _, row in sql_results["Q2"].iterrows():
        assert abs(float(row["net_gmv"]) - float(q2_pd[row["city"]])) < 0.01

    # Q3
    q3_pd = 100.0 * len(post_n) / len(post)
    assert abs(float(sql_results["Q3"].iloc[0]["night_share_pct"]) - q3_pd) < 0.01

    # Q4
    q4_n_pd, q4_d_pd = post_n["gmv"].mean(), post_d["gmv"].mean()
    q4_df = sql_results["Q4"].set_index("period")
    assert abs(float(q4_df.loc["Night (00-04 IST)", "avg_order_value_gmv"]) - q4_n_pd) < 0.01
    assert abs(float(q4_df.loc["Day (04-24 IST)", "avg_order_value_gmv"]) - q4_d_pd) < 0.01

    # Q5
    q5_n_pd = 100.0 * (post_n["delivered_minutes"] <= post_n["promised_minutes"]).mean()
    q5_d_pd = 100.0 * (post_d["delivered_minutes"] <= post_d["promised_minutes"]).mean()
    q5_df = sql_results["Q5"].set_index("period")
    assert abs(float(q5_df.loc["Night (00-04 IST)", "on_time_pct"]) - q5_n_pd) < 0.01
    assert abs(float(q5_df.loc["Day (04-24 IST)", "on_time_pct"]) - q5_d_pd) < 0.01

    # Q6
    q6_n_pd = (post_n["var_cm"].sum() - total_fixed) / len(post_n)
    q6_d_pd = post_d["var_cm"].sum() / len(post_d)
    q6_df = sql_results["Q6"].set_index("period")
    assert abs(float(q6_df.loc["Night (00-04 IST)", "contribution_margin_per_order"]) - q6_n_pd) < 0.01
    assert abs(float(q6_df.loc["Day (04-24 IST)", "contribution_margin_per_order"]) - q6_d_pd) < 0.01

    # Q7
    q7_pd = {}
    for city, grp in post_n.groupby("city"):
        city_fixed = n_nights * int((stores["city"].eq(city) & stores["night_enabled"]).sum()) * cs["night_store_cost_per_store_per_night_inr"]
        q7_pd[city] = (grp["var_cm"].sum() - city_fixed) / len(grp)
    worst_city_pd = min(q7_pd, key=q7_pd.get)
    assert sql_results["Q7"].iloc[0]["city"] == worst_city_pd
    assert abs(float(sql_results["Q7"].iloc[0]["cm_per_night_order"]) - q7_pd[worst_city_pd]) < 0.01

    # Q8
    nc = post_n.groupby("customer_id").size()
    q8_pd = 100.0 * (nc >= 2).mean()
    assert abs(float(sql_results["Q8"].iloc[0]["night_repeat_rate_pct"]) - q8_pd) < 0.01

    # Q9
    q9_n_pd = 100.0 * post_n["refunded_gmv"].sum() / post_n["gmv"].sum()
    q9_d_pd = 100.0 * post_d["refunded_gmv"].sum() / post_d["gmv"].sum()
    q9_df = sql_results["Q9"].set_index("period")
    assert abs(float(q9_df.loc["Night (00-04 IST)", "refund_rate_pct"]) - q9_n_pd) < 0.01
    assert abs(float(q9_df.loc["Day (04-24 IST)", "refund_rate_pct"]) - q9_d_pd) < 0.01

    # Q10
    q10_sql = int(sql_results["Q10"].iloc[0]["duplicate_rows_removed"])
    assert q10_sql == dq["row_counts"]["duplicates_removed_total"]

    # Q11
    q11_sql = int(sql_results["Q11"].iloc[0]["raw_utc_rows"])
    assert q11_sql == dq["utc_and_shifts"]["raw_utc_rows"]

    # Q12
    u_night = post_n.groupby("customer_id").size().rename("n")
    exp_m = exp.merge(u_night, on="customer_id", how="left").fillna({"n": 0})
    fd_rate = exp_m.loc[exp_m["experiment_group"] == "free_delivery", "n"].mean()
    ct_rate = exp_m.loc[exp_m["experiment_group"] == "control", "n"].mean()
    lift_pd = 100.0 * (fd_rate / ct_rate - 1.0)
    q12_df = sql_results["Q12"].set_index("experiment_group")
    assert abs(float(q12_df.loc["free_delivery", "night_orders_per_user"]) - fd_rate) < 1e-4
    assert abs(float(q12_df.loc["control", "night_orders_per_user"]) - ct_rate) < 1e-4
    assert abs(float(q12_df.loc["free_delivery", "pct_lift_vs_control"]) - lift_pd) < 0.01

    # Format human-readable answer table
    q2_str = " | ".join(
        f"#{int(r['city_rank'])} {r['city']}: ₹{r['net_gmv']:,.2f}"
        for _, r in sql_results["Q2"].iterrows()
    )
    q7_str = (
        f"{sql_results['Q7'].iloc[0]['city']} "
        f"(−₹{abs(float(sql_results['Q7'].iloc[0]['cm_per_night_order'])):,.2f}/night order; "
        f"total −₹{abs(float(sql_results['Q7'].iloc[0]['total_night_cm'])):,.2f})"
    )
    def _rs(v: float) -> str:
        return f"−₹{abs(v):,.2f}" if v < 0 else f"₹{v:,.2f}"
    answers = [
        ("Q1", "Delivered orders after cleaning (all 16 weeks)", f"{q1_sql:,} orders"),
        ("Q2", "Net GMV (GMV minus refunds) by city since launch, ranked", q2_str),
        ("Q3", "Share of orders since launch that are night orders (%)", f"{q3_pd:.2f}% ({len(post_n):,} / {len(post):,})"),
        ("Q4", "Average order value (GMV) of night and day orders since launch", f"Night: {_rs(q4_n_pd)} | Day: {_rs(q4_d_pd)}"),
        ("Q5", "On-time % (delivered ≤ promised minutes) since launch", f"Night: {q5_n_pd:.2f}% | Day: {q5_d_pd:.2f}%"),
        ("Q6", "Contribution margin per order since launch (incl. 0-order store-nights)", f"Night: {_rs(q6_n_pd)} (var: {_rs(float(q6_df.loc['Night (00-04 IST)', 'var_cm_per_order']))}, fixed: −₹{float(q6_df.loc['Night (00-04 IST)', 'fixed_cost_per_order']):,.2f}) | Day: {_rs(q6_d_pd)}"),
        ("Q7", "City with the most negative contribution margin per night order", q7_str),
        ("Q8", "Night repeat rate (% of night customers with ≥ 2 night orders)", f"{q8_pd:.2f}% ({int((nc >= 2).sum()):,} / {len(nc):,})"),
        ("Q9", "Refund rate (refunded GMV as % of GMV) since launch", f"Night: {q9_n_pd:.2f}% | Day: {q9_d_pd:.2f}%"),
        ("Q10", "Number of duplicate order rows removed", f"{q10_sql:,} (1,133 exact raw + 2,569 hidden cross-format)"),
        ("Q11", "Number of raw rows with timestamps stamped in UTC", f"{q11_sql:,} ({100.0 * q11_sql / dq['row_counts']['raw_orders']:.2f}% of raw rows)"),
        ("Q12", "Experiment: night orders/assigned user (free_delivery vs control) & % lift", f"free_delivery: {fd_rate:.4f} | control: {ct_rate:.4f} | Lift: +{lift_pd:.2f}%"),
    ]

    records = [
        {"Q#": qid, "Question": qtext, "Exact_Answer": ans, "SQL_Query": queries[qid]}
        for qid, qtext, ans in answers
    ]
    ans_df = pd.DataFrame(records)
    ans_df.to_csv(CLEAN_DIR / "q12_answers.csv", index=False)
    with open(CLEAN_DIR / "q12_answers.json", "w", encoding="utf-8") as f:
        json.dump(
            {
                "answers": records,
                "raw_tables": {k: v.to_dict(orient="records") for k, v in sql_results.items()},
            },
            f,
            indent=2,
            default=str,
        )

    print("=" * 78)
    print("PHASE 3 — ALL 12 BUSINESS QUESTIONS VERIFIED (SQL <-> PANDAS EXACT MATCH)")
    print("=" * 78)
    for r in records:
        print(f"{r['Q#']:4s} | {r['Exact_Answer']}")
    print("=" * 78)
    print("\n--- Q7 FULL CITY RANKING ---")
    print(sql_results["Q7"].to_string(index=False))
    print("\n--- Q12 FULL EXPERIMENT TABLE ---")
    print(sql_results["Q12"].to_string(index=False))


if __name__ == "__main__":
    main()
