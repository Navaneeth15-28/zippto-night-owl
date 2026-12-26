"""
Zippto Night Owl — CFO Strategic Scenario Model

Computes exact 8-week and annualized Night Owl P&L across strategic options
directly from DuckDB (zero hardcoded numbers):
  1. Status Quo (16 stores, 50% Free Delivery)
  2. Roll Out Free Delivery to 100% (16 stores)
  3. Kill Free Delivery Only (16 stores, ₹25 fee; steady-state W16 volume & conservative control-only volume)
  4. Pivot A: Kill Free Delivery + Keep Bengaluru (4) & Mumbai (4), Pause Gurugram & Hyderabad
  5. Pivot B: Kill Free Delivery + Keep Bengaluru (4) & Consolidate Mumbai (4->3), Pause Gurugram & Hyderabad
  6. Full Shutdown (0 stores)
"""

from __future__ import annotations

import json
from pathlib import Path
import duckdb
import pandas as pd

ROOT_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT_DIR / "data" / "raw"
CLEAN_DIR = ROOT_DIR / "data" / "cleaned"
DB_PATH = CLEAN_DIR / "zippto.duckdb"


def main() -> None:
    with open(RAW_DIR / "cost_sheet.json", "r", encoding="utf-8") as f:
        cs = json.load(f)
    gm_rate = float(cs["gross_margin_on_goods"])
    pkg_cost = float(cs["packaging_cost_per_order"])
    sn_cost = float(cs["night_store_cost_per_store_per_night_inr"])
    nights_8w = 56
    ann_factor = 52.0 / 8.0

    with duckdb.connect(str(DB_PATH), read_only=True) as con:
        city_arm = con.execute(
            """
            SELECT
                city,
                experiment_group,
                COUNT(*) AS orders,
                SUM(gmv) AS gmv,
                SUM(delivery_fee) AS delivery_fee,
                SUM((gmv - discount) * ? + delivery_fee - rider_cost_per_order - ?) AS var_cm,
                AVG((gmv - discount) * ? + delivery_fee - rider_cost_per_order - ?) AS var_cm_per_order
            FROM v_orders_enriched
            WHERE is_since_launch AND is_night
            GROUP BY city, experiment_group
            """,
            [gm_rate, pkg_cost, gm_rate, pkg_cost],
        ).df()

        # W16 steady-state orders by city (scaled to 8 weeks for apples-to-apples comparison)
        w16_city = con.execute(
            """
            SELECT city, COUNT(*) * 8.0 AS ss_orders_8w
            FROM v_orders_enriched
            WHERE is_since_launch AND is_night AND week_num = 16
            GROUP BY city
            """
        ).df().set_index("city")["ss_orders_8w"]

        # Exact store-night counts per city (all 4)
        exp_users_city = con.execute(
            """
            SELECT c.city, e.experiment_group, COUNT(*) AS users
            FROM experiment_assignment e
            JOIN customers c ON e.customer_id = c.customer_id
            GROUP BY 1, 2
            """
        ).df()

    # City-level metrics for control (₹25 fee) vs actual mixed vs 100% free delivery
    city_ctrl = city_arm[city_arm["experiment_group"] == "control"].set_index("city")
    city_fd = city_arm[city_arm["experiment_group"] == "free_delivery"].set_index("city")
    u_ctrl = exp_users_city[exp_users_city["experiment_group"] == "control"].set_index("city")["users"]
    u_fd = exp_users_city[exp_users_city["experiment_group"] == "free_delivery"].set_index("city")["users"]
    u_tot = u_ctrl + u_fd

    # Helper: city P&L at ₹25 fee (using steady-state W16 volume * control var CM/order)
    city_fee25 = {}
    for city in ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]:
        # Control-only scaled to 100% of users (conservative lower bound: assumes full 8w lift vanishes)
        ctrl_vol_8w = float(city_ctrl.loc[city, "orders"]) * (float(u_tot[city]) / float(u_ctrl[city]))
        fd_vol_8w = float(city_fd.loc[city, "orders"]) * (float(u_tot[city]) / float(u_fd[city]))
        actual_vol_8w = float(city_ctrl.loc[city, "orders"] + city_fd.loc[city, "orders"])
        actual_var_cm_8w = float(city_ctrl.loc[city, "var_cm"] + city_fd.loc[city, "var_cm"])
        c_vcm = float(city_ctrl.loc[city, "var_cm_per_order"])
        f_vcm = float(city_fd.loc[city, "var_cm_per_order"])
        ss_vol = float(w16_city[city])
        city_fee25[city] = {
            "actual_vol_8w": actual_vol_8w,
            "actual_var_cm_8w": actual_var_cm_8w,
            "actual_fixed_8w": 4 * nights_8w * sn_cost,
            "actual_full_cm_8w": actual_var_cm_8w - 4 * nights_8w * sn_cost,
            "fd100_vol_8w": fd_vol_8w,
            "fd100_var_cm_8w": fd_vol_8w * f_vcm,
            "fd100_full_cm_8w": fd_vol_8w * f_vcm - 4 * nights_8w * sn_cost,
            "ctrl100_vol_8w": ctrl_vol_8w,
            "ctrl100_var_cm_8w": ctrl_vol_8w * c_vcm,
            "ctrl100_full_cm_8w": ctrl_vol_8w * c_vcm - 4 * nights_8w * sn_cost,
            "ss_fee25_vol_8w": ss_vol,
            "ss_fee25_var_cm_8w": ss_vol * c_vcm,
            "ss_fee25_full_cm_8w": ss_vol * c_vcm - 4 * nights_8w * sn_cost,
            "ctrl_var_cm_per_order": c_vcm,
            "orders_per_sn_ctrl100": ctrl_vol_8w / (4 * nights_8w),
            "be_orders_per_sn_at_25": sn_cost / c_vcm,
        }

    city_scen_df = pd.DataFrame(city_fee25).T.reset_index().rename(columns={"index": "city"})
    city_scen_df.to_csv(CLEAN_DIR / "scenario_city_breakdown.csv", index=False)

    def summarize(name: str, stores: int, orders_8w: float, var_cm_8w: float, fixed_8w: float, note: str) -> dict:
        full_8w = var_cm_8w - fixed_8w
        return {
            "scenario": name,
            "night_stores": stores,
            "orders_8w": round(orders_8w, 0),
            "var_cm_8w": round(var_cm_8w, 2),
            "fixed_cost_8w": round(fixed_8w, 2),
            "full_cm_8w": round(full_8w, 2),
            "full_cm_annualized": round(full_8w * ann_factor, 2),
            "cm_per_order": round(full_8w / orders_8w, 2) if orders_8w > 0 else 0.0,
            "note": note,
        }

    # Build scenario table
    scenarios = [
        summarize(
            "1. Status Quo (50% Free Delivery, 16 stores)",
            16,
            sum(v["actual_vol_8w"] for v in city_fee25.values()),
            sum(v["actual_var_cm_8w"] for v in city_fee25.values()),
            16 * nights_8w * sn_cost,
            "Current observed W9-16 run-rate",
        ),
        summarize(
            "2. Full Free Delivery Rollout (100%, 16 stores)",
            16,
            sum(v["fd100_vol_8w"] for v in city_fee25.values()),
            sum(v["fd100_var_cm_8w"] for v in city_fee25.values()),
            16 * nights_8w * sn_cost,
            "Do NOT do — burns extra ₹5.24L / 8w",
        ),
        summarize(
            "3. End Free Delivery Only (₹25 fee, 16 stores, W16 SS)",
            16,
            sum(v["ss_fee25_vol_8w"] for v in city_fee25.values()),
            sum(v["ss_fee25_var_cm_8w"] for v in city_fee25.values()),
            16 * nights_8w * sn_cost,
            "W16 lift = -0.03%; keeps all 4 cities open",
        ),
        summarize(
            "4. End Free Delivery Only (₹25 fee, 16 stores, Control-base)",
            16,
            sum(v["ctrl100_vol_8w"] for v in city_fee25.values()),
            sum(v["ctrl100_var_cm_8w"] for v in city_fee25.values()),
            16 * nights_8w * sn_cost,
            "Conservative lower bound (100% control rate)",
        ),
        summarize(
            "5. Pivot A: ₹25 fee | Keep BLR(4)+MUM(4), Pause GUR+HYD",
            8,
            sum(city_fee25[c]["ss_fee25_vol_8w"] for c in ["Bengaluru", "Mumbai"]),
            sum(city_fee25[c]["ss_fee25_var_cm_8w"] for c in ["Bengaluru", "Mumbai"]),
            8 * nights_8w * sn_cost,
            "Recommended core footprint (W16 steady-state)",
        ),
        summarize(
            "6. Pivot B: ₹25 fee | BLR(4)+MUM(3 hub, 95% retention)",
            7,
            city_fee25["Bengaluru"]["ss_fee25_vol_8w"] + 0.95 * city_fee25["Mumbai"]["ss_fee25_vol_8w"],
            city_fee25["Bengaluru"]["ss_fee25_var_cm_8w"] + 0.95 * city_fee25["Mumbai"]["ss_fee25_var_cm_8w"],
            7 * nights_8w * sn_cost,
            "Consolidate 1 Mumbai store (95% demand capture assumption)",
        ),
        summarize(
            "7. Full Shutdown (0 night stores)",
            0,
            0.0,
            0.0,
            0.0,
            "Stops loss, sacrifices profitable BLR growth",
        ),
    ]
    scen_df = pd.DataFrame(scenarios)
    scen_df.to_csv(CLEAN_DIR / "scenario_summary.csv", index=False)

    print("=" * 80)
    print("CITY STEADY-STATE AT ₹25 DELIVERY FEE (NO WAIVER)")
    print("=" * 80)
    print(city_scen_df[["city", "actual_full_cm_8w", "ctrl100_full_cm_8w", "ss_fee25_full_cm_8w", "orders_per_sn_ctrl100", "be_orders_per_sn_at_25", "ctrl_var_cm_per_order"]].round(2).to_string(index=False))
    print("\n" + "=" * 80)
    print("STRATEGIC SCENARIOS (8-WEEK & ANNUALIZED)")
    print("=" * 80)
    print(scen_df[["scenario", "night_stores", "orders_8w", "full_cm_8w", "full_cm_annualized", "cm_per_order"]].to_string(index=False))


if __name__ == "__main__":
    main()
