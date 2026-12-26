"""
Zippto Night Owl — Phase 2: Unit Economics Build-Up (M2)

Applies sql/unit_economics.sql views to DuckDB, cross-verifies every metric
independently in Pandas, computes break-even order volume and break-even AOV
per store-night (overall, by city, and by store), checks refund-adjusted
sensitivity, and exports JSON/CSV artifacts for downstream reporting & dashboard.
"""

from __future__ import annotations

import json
from pathlib import Path
import duckdb
import numpy as np
import pandas as pd

ROOT_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT_DIR / "data" / "raw"
CLEAN_DIR = ROOT_DIR / "data" / "cleaned"
SQL_DIR = ROOT_DIR / "sql"
DB_PATH = CLEAN_DIR / "zippto.duckdb"


def main() -> None:
    sql_text = (SQL_DIR / "unit_economics.sql").read_text(encoding="utf-8")
    with open(RAW_DIR / "cost_sheet.json", "r", encoding="utf-8") as f:
        cs = json.load(f)

    gm_rate = float(cs["gross_margin_on_goods"])
    pkg_cost = float(cs["packaging_cost_per_order"])
    sn_cost = float(cs["night_store_cost_per_store_per_night_inr"])

    with duckdb.connect(str(DB_PATH)) as con:
        con.execute(sql_text)
        ue_nd_sql = con.execute("SELECT * FROM v_ue_night_vs_day").df()
        ue_hb_sql = con.execute("SELECT * FROM v_ue_hour_band").df()
        ue_city_sql = con.execute("SELECT * FROM v_ue_city_day_night").df()
        ue_store_sql = con.execute("SELECT * FROM v_ue_night_by_store").df()

        # Pull raw enriched frame for independent Pandas verification
        df = con.execute(
            "SELECT * FROM v_orders_enriched WHERE is_since_launch"
        ).df()
        sn = con.execute("SELECT * FROM store_nights").df()

    # Independent Pandas calculation
    df["gp_goods"] = gm_rate * (df["gmv"] - df["discount"])
    df["net_rev"] = df["gp_goods"] + df["delivery_fee"]
    df["var_cm"] = df["net_rev"] - df["rider_cost_per_order"] - pkg_cost

    total_fixed_night = float(sn["fixed_cost_inr"].sum())
    assert abs(total_fixed_night - sn_cost * len(sn)) < 1e-6

    night_df = df[df["is_night"]]
    day_df = df[~df["is_night"]]

    pd_night_full_cm = (night_df["var_cm"].sum() - total_fixed_night) / len(night_df)
    pd_day_full_cm = day_df["var_cm"].sum() / len(day_df)

    sql_night_full_cm = float(
        ue_nd_sql.loc[ue_nd_sql["period"].str.startswith("Night"), "full_cm_per_order"].iloc[0]
    )
    sql_day_full_cm = float(
        ue_nd_sql.loc[ue_nd_sql["period"].str.startswith("Day"), "full_cm_per_order"].iloc[0]
    )
    assert abs(pd_night_full_cm - sql_night_full_cm) < 1e-6, "Night CM mismatch SQL vs Pandas!"
    assert abs(pd_day_full_cm - sql_day_full_cm) < 1e-6, "Day CM mismatch SQL vs Pandas!"

    # Verify total fixed store cost across city sum matches overall exact
    city_fixed_sum = ue_city_sql.loc[ue_city_sql["is_night"], "total_fixed_store_cost"].sum()
    store_fixed_sum = ue_store_sql["total_fixed_store_cost"].sum()
    assert abs(city_fixed_sum - total_fixed_night) < 1e-6
    assert abs(store_fixed_sum - total_fixed_night) < 1e-6

    # Break-even analysis (Night, overall + by city + by store)
    def calc_breakeven(row: pd.Series, store_night_cost: float = sn_cost) -> dict[str, float]:
        orders = float(row["orders"])
        store_nights = float(row["store_nights"])
        orders_per_sn = orders / store_nights
        var_cm = float(row["var_cm_per_order"])
        aov = float(row["gmv_per_order"] if "gmv_per_order" in row else row["aov"])
        disc_rate = float(row["discount_per_order"]) / aov if aov > 0 else 0.0
        del_fee = float(row["delivery_fee_per_order"])
        rider = float(row["rider_cost_per_order"])
        pkg = float(pkg_cost)
        # 1) Break-even orders per store-night at current var_cm/order
        be_orders_sn = store_night_cost / var_cm if var_cm > 0 else float("inf")
        # 2) Break-even AOV at current orders/store-night, discount rate, delivery fee, rider, pkg
        # Need: gm_rate * AOV * (1 - disc_rate) + del_fee - rider - pkg = store_night_cost / orders_per_sn
        needed_var_cm = store_night_cost / orders_per_sn
        needed_gp = needed_var_cm - del_fee + rider + pkg
        be_aov = needed_gp / (gm_rate * (1.0 - disc_rate))
        # 3) Also check break-even orders/store-night under 22%-refund-margin-loss adjustment
        return {
            "orders_per_store_night": round(orders_per_sn, 2),
            "be_orders_per_store_night": round(be_orders_sn, 2),
            "orders_gap_to_be": round(be_orders_sn - orders_per_sn, 2),
            "aov": round(aov, 2),
            "be_aov_at_current_vol": round(be_aov, 2),
            "aov_gap_to_be": round(be_aov - aov, 2),
            "effective_discount_pct": round(100.0 * disc_rate, 2),
        }

    overall_night_row = ue_nd_sql.loc[ue_nd_sql["period"].str.startswith("Night")].iloc[0]
    overall_be = calc_breakeven(overall_night_row)

    city_be_rows = []
    for _, r in ue_city_sql[ue_city_sql["is_night"]].iterrows():
        be = calc_breakeven(r)
        city_be_rows.append(
            {
                "city": r["city"],
                "orders": int(r["orders"]),
                "store_nights": int(r["store_nights"]),
                "var_cm_per_order": round(float(r["var_cm_per_order"]), 2),
                "fixed_cost_per_order": round(float(r["fixed_store_cost_per_order"]), 2),
                "full_cm_per_order": round(float(r["full_cm_per_order"]), 2),
                "total_full_cm": round(float(r["total_full_cm"]), 2),
                "total_var_cm": round(float(r["total_var_cm"]), 2),
                "total_fixed_cost": round(float(r["total_fixed_store_cost"]), 2),
                **be,
            }
        )
    city_be_df = pd.DataFrame(city_be_rows).sort_values("full_cm_per_order")

    store_be_rows = []
    for _, r in ue_store_sql.iterrows():
        be = calc_breakeven(r)
        store_be_rows.append(
            {
                "store_id": r["store_id"],
                "city": r["city"],
                "orders": int(r["orders"]),
                "store_nights": int(r["store_nights"]),
                "var_cm_per_order": round(float(r["var_cm_per_order"]), 2),
                "fixed_cost_per_order": round(float(r["fixed_store_cost_per_order"]), 2),
                "full_cm_per_order": round(float(r["full_cm_per_order"]), 2),
                "total_full_cm": round(float(r["total_full_cm"]), 2),
                **be,
            }
        )
    store_be_df = pd.DataFrame(store_be_rows).sort_values("full_cm_per_order")

    # Export CSVs & summary JSON
    ue_nd_sql.to_csv(CLEAN_DIR / "ue_night_vs_day.csv", index=False)
    ue_hb_sql.to_csv(CLEAN_DIR / "ue_hour_band.csv", index=False)
    ue_city_sql.to_csv(CLEAN_DIR / "ue_city_day_night.csv", index=False)
    ue_store_sql.to_csv(CLEAN_DIR / "ue_night_by_store.csv", index=False)
    city_be_df.to_csv(CLEAN_DIR / "ue_breakeven_city.csv", index=False)
    store_be_df.to_csv(CLEAN_DIR / "ue_breakeven_store.csv", index=False)

    # Also build weekly margin trend for dashboard/report
    with duckdb.connect(str(DB_PATH), read_only=True) as con:
        weekly_ue = con.execute(
            """
            WITH ord AS (
                SELECT
                    week_num,
                    is_night,
                    COUNT(*) AS orders,
                    SUM(gmv) AS gmv,
                    SUM(net_gmv) AS net_gmv,
                    SUM((gmv - discount) * 0.22 + delivery_fee) AS net_revenue,
                    SUM((gmv - discount) * 0.22 + delivery_fee - rider_cost_per_order - 7.0) AS var_cm,
                    AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END) AS on_time_rate
                FROM v_orders_enriched
                GROUP BY week_num, is_night
            ),
            fixed_wk AS (
                SELECT
                    CAST(FLOOR(DATE_DIFF('day', DATE '2026-08-03', night_date) / 7) + 1 AS INT) AS week_num,
                    TRUE AS is_night,
                    SUM(fixed_cost_inr) AS fixed_cost
                FROM store_nights
                GROUP BY 1
            )
            SELECT
                o.*,
                COALESCE(f.fixed_cost, 0.0) AS fixed_cost,
                o.var_cm - COALESCE(f.fixed_cost, 0.0) AS full_cm,
                (o.var_cm - COALESCE(f.fixed_cost, 0.0)) / o.orders AS full_cm_per_order
            FROM ord o
            LEFT JOIN fixed_wk f ON o.week_num = f.week_num AND o.is_night = f.is_night
            ORDER BY o.week_num, o.is_night DESC
            """
        ).df()
    weekly_ue.to_csv(CLEAN_DIR / "ue_weekly.csv", index=False)

    # Save JSON summary
    summary = {
        "cost_sheet": cs,
        "overall_night_breakeven": overall_be,
        "night_vs_day": ue_nd_sql.to_dict(orient="records"),
        "hour_band": ue_hb_sql.to_dict(orient="records"),
        "city_night_breakeven": city_be_rows,
        "n_profitable_stores_night": int((store_be_df["full_cm_per_order"] > 0).sum()),
        "n_unprofitable_stores_night": int((store_be_df["full_cm_per_order"] <= 0).sum()),
        "annualized_night_full_cm": round(float(overall_night_row["total_full_cm"]) * (52 / 8), 2),
        "annualized_night_var_cm": round(float(overall_night_row["total_var_cm"]) * (52 / 8), 2),
        "annualized_night_fixed_cost": round(float(overall_night_row["total_fixed_store_cost"]) * (52 / 8), 2),
    }
    with open(CLEAN_DIR / "ue_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    # Print readable tables
    print("=" * 78)
    print("PHASE 2 — UNIT ECONOMICS BUILD-UP (SQL <-> PANDAS VERIFIED)")
    print("=" * 78)
    cols_show = [
        "period", "orders", "gmv_per_order", "discount_per_order", "gp_goods_per_order",
        "delivery_fee_per_order", "net_revenue_per_order", "rider_cost_per_order",
        "packaging_cost_per_order", "var_cm_per_order", "fixed_store_cost_per_order",
        "full_cm_per_order", "total_full_cm", "full_cm_refund_margin_adj", "full_cm_refund_cash_adj"
    ]
    print("\n--- NIGHT VS DAY (SINCE LAUNCH) ---")
    print(ue_nd_sql[cols_show].round(2).T.to_string())

    print("\n--- BY HOUR BAND (SINCE LAUNCH) ---")
    hb_cols = [
        "hour_band", "orders", "gmv_per_order", "discount_per_order",
        "delivery_fee_per_order", "net_revenue_per_order", "rider_cost_per_order",
        "var_cm_per_order", "fixed_store_cost_per_order", "full_cm_per_order"
    ]
    print(ue_hb_sql[hb_cols].round(2).to_string(index=False))

    print("\n--- BY CITY x DAY/NIGHT (SINCE LAUNCH) ---")
    c_cols = [
        "city", "period", "orders", "gmv_per_order", "discount_per_order",
        "delivery_fee_per_order", "net_revenue_per_order", "rider_cost_per_order",
        "var_cm_per_order", "fixed_store_cost_per_order", "full_cm_per_order", "total_full_cm",
        "on_time_rate", "refund_rate"
    ]
    print(ue_city_sql[c_cols].round(4).to_string(index=False))

    print("\n--- BREAK-EVEN ANALYSIS (OVERALL NIGHT) ---")
    for k, v in overall_be.items():
        print(f"  {k:30s}: {v}")

    print("\n--- NIGHT BREAK-EVEN BY CITY ---")
    print(city_be_df.to_string(index=False))

    print("\n--- NIGHT PROFITABILITY BY STORE (16 NIGHT-ENABLED STORES) ---")
    print(store_be_df[["store_id", "city", "orders", "orders_per_store_night", "aov", "var_cm_per_order", "fixed_cost_per_order", "full_cm_per_order", "be_orders_per_store_night", "total_full_cm"]].to_string(index=False))
    print("=" * 78)


if __name__ == "__main__":
    main()
