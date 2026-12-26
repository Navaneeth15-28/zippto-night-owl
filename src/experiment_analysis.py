"""
Zippto Night Owl — Phase 4: A/B Experiment Readout (M4)

Evaluates the free_delivery vs. control night delivery fee waiver experiment:
  1. SRM chi-square test, covariate balance (city, tenure, pre-launch activity),
     and compliance sanity check (delivery fee charged on Night vs. Day orders)
  2. Primary & Secondary metrics (ITT across all 42,000 assigned users + per-order
     & per-converted-user metrics) with exact 95% CIs and two-sided p-values
  3. Weekly novelty-effect / decay analysis (Weeks 9-16) with slope test
  4. Heterogeneity by city (all 4 cities)
  5. SUTVA / network interference diagnostics (rider load & late-delivery spillover)
"""

from __future__ import annotations

import json
from pathlib import Path
import duckdb
import numpy as np
import pandas as pd
from scipy import stats

ROOT_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT_DIR / "data" / "raw"
CLEAN_DIR = ROOT_DIR / "data" / "cleaned"
DB_PATH = CLEAN_DIR / "zippto.duckdb"
LAUNCH_DATE = pd.Timestamp("2026-09-28")


def welch_diff(x_t: np.ndarray, x_c: np.ndarray) -> dict[str, float]:
    """Two-sided Welch's t-test for mean(T) - mean(C) with exact Welch-Satterthwaite 95% CI."""
    n_t, n_c = len(x_t), len(x_c)
    m_t, m_c = float(np.mean(x_t)), float(np.mean(x_c))
    v_t, v_c = float(np.var(x_t, ddof=1)), float(np.var(x_c, ddof=1))
    diff = m_t - m_c
    se = np.sqrt(v_t / n_t + v_c / n_c)
    if se == 0:
        return {"t_mean": m_t, "c_mean": m_c, "abs_lift": diff, "rel_lift_pct": 0.0, "se": 0.0, "ci_low": diff, "ci_high": diff, "p_value": 1.0}
    df_ws = (v_t / n_t + v_c / n_c) ** 2 / ((v_t / n_t) ** 2 / (n_t - 1) + (v_c / n_c) ** 2 / (n_c - 1))
    t_stat = diff / se
    p_val = float(2.0 * stats.t.sf(abs(t_stat), df_ws))
    t_crit = float(stats.t.ppf(0.975, df_ws))
    rel = (100.0 * diff / m_c) if m_c != 0 else np.nan
    return {
        "t_mean": m_t,
        "c_mean": m_c,
        "abs_lift": diff,
        "rel_lift_pct": float(rel) if np.isfinite(rel) else 0.0,
        "se": float(se),
        "ci_low": float(diff - t_crit * se),
        "ci_high": float(diff + t_crit * se),
        "p_value": p_val,
    }


def prop_z_test(k_t: int, n_t: int, k_c: int, n_c: int) -> dict[str, float]:
    """Two-sided two-proportion z-test with unpooled Wald 95% CI."""
    p_t, p_c = k_t / n_t, k_c / n_c
    diff = p_t - p_c
    p_pool = (k_t + k_c) / (n_t + n_c)
    se_pool = np.sqrt(p_pool * (1.0 - p_pool) * (1.0 / n_t + 1.0 / n_c))
    se_unpool = np.sqrt(p_t * (1.0 - p_t) / n_t + p_c * (1.0 - p_c) / n_c)
    z = diff / se_pool if se_pool > 0 else 0.0
    p_val = float(2.0 * stats.norm.sf(abs(z)))
    return {
        "t_mean": p_t,
        "c_mean": p_c,
        "abs_lift": diff,
        "rel_lift_pct": 100.0 * diff / p_c if p_c > 0 else 0.0,
        "se": float(se_unpool),
        "ci_low": float(diff - 1.959964 * se_unpool),
        "ci_high": float(diff + 1.959964 * se_unpool),
        "p_value": p_val,
    }


def smd(x_t: np.ndarray, x_c: np.ndarray) -> float:
    s_pool = np.sqrt(0.5 * (np.var(x_t, ddof=1) + np.var(x_c, ddof=1)))
    return float((np.mean(x_t) - np.mean(x_c)) / s_pool) if s_pool > 0 else 0.0


def main() -> None:
    with open(RAW_DIR / "cost_sheet.json", "r", encoding="utf-8") as f:
        cs = json.load(f)
    gm_rate = float(cs["gross_margin_on_goods"])
    pkg_cost = float(cs["packaging_cost_per_order"])

    with duckdb.connect(str(DB_PATH), read_only=True) as con:
        users = con.execute(
            """
            SELECT
                e.customer_id,
                e.experiment_group,
                c.city,
                CAST(c.signup_date AS DATE) AS signup_date
            FROM experiment_assignment e
            JOIN customers c ON e.customer_id = c.customer_id
            """
        ).df()
        orders = con.execute(
            """
            SELECT
                order_id, customer_id, store_id, rider_id, city,
                ist_date, ist_hour, week_num, is_night, is_since_launch, is_on_time,
                gmv, discount, delivery_fee, refunded_gmv, net_gmv,
                promised_minutes, delivered_minutes, rider_cost_per_order,
                experiment_group
            FROM v_orders_enriched
            """
        ).df()

    orders["var_cm"] = (
        gm_rate * (orders["gmv"] - orders["discount"])
        + orders["delivery_fee"]
        - orders["rider_cost_per_order"]
        - pkg_cost
    )
    users["tenure_days"] = (LAUNCH_DATE - pd.to_datetime(users["signup_date"])).dt.days

    # -----------------------------------------------------------------------
    # 1. SRM & Covariate Balance
    # -----------------------------------------------------------------------
    grp_counts = users["experiment_group"].value_counts()
    n_t = int(grp_counts["free_delivery"])
    n_c = int(grp_counts["control"])
    chi2_srm, p_srm = stats.chisquare([n_t, n_c], f_exp=[(n_t + n_c) / 2.0, (n_t + n_c) / 2.0])

    # Pre-launch user stats (Weeks 1-8)
    pre = orders[~orders["is_since_launch"]]
    pre_u = pre.groupby("customer_id").agg(
        pre_orders=("order_id", "count"),
        pre_gmv=("gmv", "sum"),
        pre_var_cm=("var_cm", "sum"),
    )
    users = users.merge(pre_u, on="customer_id", how="left").fillna(
        {"pre_orders": 0, "pre_gmv": 0.0, "pre_var_cm": 0.0}
    )
    users["pre_active"] = (users["pre_orders"] > 0).astype(int)

    # Post-launch user stats (Weeks 9-16)
    post = orders[orders["is_since_launch"]]
    post_n = post[post["is_night"]]
    post_d = post[~post["is_night"]]

    pn_u = post_n.groupby("customer_id").agg(
        night_orders=("order_id", "count"),
        night_gmv=("gmv", "sum"),
        night_net_gmv=("net_gmv", "sum"),
        night_discount=("discount", "sum"),
        night_delivery_fee=("delivery_fee", "sum"),
        night_var_cm=("var_cm", "sum"),
        night_refunded_gmv=("refunded_gmv", "sum"),
    )
    pd_u = post_d.groupby("customer_id").agg(
        day_orders=("order_id", "count"),
        day_gmv=("gmv", "sum"),
        day_var_cm=("var_cm", "sum"),
    )
    users = users.merge(pn_u, on="customer_id", how="left").merge(pd_u, on="customer_id", how="left")
    fill_cols = [c for c in list(pn_u.columns) + list(pd_u.columns)]
    users[fill_cols] = users[fill_cols].fillna(0.0)
    users["night_converted"] = (users["night_orders"] >= 1).astype(int)
    users["night_repeat"] = (users["night_orders"] >= 2).astype(int)
    users["total_post_orders"] = users["night_orders"] + users["day_orders"]
    users["total_post_var_cm"] = users["night_var_cm"] + users["day_var_cm"]

    ut = users[users["experiment_group"] == "free_delivery"]
    uc = users[users["experiment_group"] == "control"]

    # City balance chi-square
    ct_city = pd.crosstab(users["city"], users["experiment_group"])
    chi2_city, p_city, _, _ = stats.chi2_contingency(ct_city)

    balance_rows = []
    for col, label in [
        ("tenure_days", "Signup Tenure (days pre-launch)"),
        ("pre_active", "Pre-Launch Active Rate (W1-8)"),
        ("pre_orders", "Pre-Launch Orders / User (W1-8)"),
        ("pre_gmv", "Pre-Launch GMV / User (₹, W1-8)"),
    ]:
        res = welch_diff(ut[col].to_numpy(), uc[col].to_numpy())
        balance_rows.append(
            {
                "covariate": label,
                "free_delivery": round(res["t_mean"], 4),
                "control": round(res["c_mean"], 4),
                "diff": round(res["abs_lift"], 4),
                "smd": round(smd(ut[col].to_numpy(), uc[col].to_numpy()), 4),
                "p_value": round(res["p_value"], 4),
            }
        )
    balance_df = pd.DataFrame(balance_rows)

    # Compliance check: delivery fee distributions
    comp_rows = []
    for period_label, sub in [("Night (W9-16)", post_n), ("Day (W9-16)", post_d), ("Pre-Launch Day (W1-8)", pre)]:
        for grp in ["free_delivery", "control"]:
            s = sub.loc[sub["experiment_group"] == grp, "delivery_fee"]
            comp_rows.append(
                {
                    "period": period_label,
                    "group": grp,
                    "orders": int(len(s)),
                    "mean_fee": round(float(s.mean()), 4),
                    "pct_zero_fee": round(100.0 * float((s == 0).mean()), 2),
                    "fee_values": {str(float(k)): int(v) for k, v in s.value_counts().sort_index().items()},
                }
            )
    comp_df = pd.DataFrame(comp_rows)

    # -----------------------------------------------------------------------
    # 2. Primary & Secondary Metrics (ITT + Per-Order + Per-Converted-User)
    # -----------------------------------------------------------------------
    metric_rows = []

    def add_metric(name: str, level: str, unit: str, res: dict[str, float]) -> None:
        metric_rows.append(
            {
                "metric": name,
                "level": level,
                "unit": unit,
                "free_delivery": round(res["t_mean"], 6),
                "control": round(res["c_mean"], 6),
                "abs_lift": round(res["abs_lift"], 6),
                "rel_lift_pct": round(res["rel_lift_pct"], 2),
                "ci_low": round(res["ci_low"], 6),
                "ci_high": round(res["ci_high"], 6),
                "p_value": float(res["p_value"]),
                "significant_5pct": bool(res["p_value"] < 0.05),
            }
        )

    # ITT metrics across all 42,000 assigned users
    add_metric("Night Conversion Rate (≥1 order)", "ITT (all users)", "proportion", prop_z_test(int(ut["night_converted"].sum()), n_t, int(uc["night_converted"].sum()), n_c))
    add_metric("Night Repeat Rate (≥2 orders, ITT)", "ITT (all users)", "proportion", prop_z_test(int(ut["night_repeat"].sum()), n_t, int(uc["night_repeat"].sum()), n_c))
    add_metric("Night Orders per Assigned User", "ITT (all users)", "orders", welch_diff(ut["night_orders"].to_numpy(), uc["night_orders"].to_numpy()))
    add_metric("Night GMV per Assigned User", "ITT (all users)", "INR", welch_diff(ut["night_gmv"].to_numpy(), uc["night_gmv"].to_numpy()))
    add_metric("Night Net GMV per Assigned User", "ITT (all users)", "INR", welch_diff(ut["night_net_gmv"].to_numpy(), uc["night_net_gmv"].to_numpy()))
    add_metric("Night Variable CM per Assigned User", "ITT (all users)", "INR", welch_diff(ut["night_var_cm"].to_numpy(), uc["night_var_cm"].to_numpy()))
    add_metric("Total (Night+Day) Orders per Assigned User", "ITT (all users)", "orders", welch_diff(ut["total_post_orders"].to_numpy(), uc["total_post_orders"].to_numpy()))
    add_metric("Total (Night+Day) Variable CM per Assigned User", "ITT (all users)", "INR", welch_diff(ut["total_post_var_cm"].to_numpy(), uc["total_post_var_cm"].to_numpy()))

    # Non-parametric check on primary metric (Mann-Whitney U)
    mwu_stat, mwu_p = stats.mannwhitneyu(ut["night_orders"], uc["night_orders"], alternative="two-sided")

    # Per-converted-user metrics (conditional — flagged as secondary)
    ut_conv = ut[ut["night_converted"] == 1]
    uc_conv = uc[uc["night_converted"] == 1]
    add_metric("Night Orders per Converted User", "Converted users", "orders", welch_diff(ut_conv["night_orders"].to_numpy(), uc_conv["night_orders"].to_numpy()))
    add_metric("Night Repeat Rate (among converted)", "Converted users", "proportion", prop_z_test(int(ut_conv["night_repeat"].sum()), len(ut_conv), int(uc_conv["night_repeat"].sum()), len(uc_conv)))

    # Per-order night metrics
    pnt = post_n[post_n["experiment_group"] == "free_delivery"]
    pnc = post_n[post_n["experiment_group"] == "control"]
    add_metric("Night AOV (GMV / order)", "Per night order", "INR", welch_diff(pnt["gmv"].to_numpy(), pnc["gmv"].to_numpy()))
    add_metric("Night Discount / order", "Per night order", "INR", welch_diff(pnt["discount"].to_numpy(), pnc["discount"].to_numpy()))
    add_metric("Night Delivery Fee / order", "Per night order", "INR", welch_diff(pnt["delivery_fee"].to_numpy(), pnc["delivery_fee"].to_numpy()))
    add_metric("Night Variable CM / order", "Per night order", "INR", welch_diff(pnt["var_cm"].to_numpy(), pnc["var_cm"].to_numpy()))
    add_metric("Night On-Time Rate", "Per night order", "proportion", prop_z_test(int(pnt["is_on_time"].sum()), len(pnt), int(pnc["is_on_time"].sum()), len(pnc)))
    add_metric("Night Refunded GMV / order", "Per night order", "INR", welch_diff(pnt["refunded_gmv"].to_numpy(), pnc["refunded_gmv"].to_numpy()))

    metrics_df = pd.DataFrame(metric_rows)

    # Incremental P&L impact of free_delivery arm vs control baseline
    inc_orders_per_user = float(ut["night_orders"].mean() - uc["night_orders"].mean())
    inc_var_cm_per_user = float(ut["night_var_cm"].mean() - uc["night_var_cm"].mean())
    # If rolled out to 100% of 42k users vs 0% (pure control)
    rollout_42k_inc_orders_8w = inc_orders_per_user * (n_t + n_c)
    rollout_42k_inc_var_cm_8w = inc_var_cm_per_user * (n_t + n_c)
    total_fee_waived_fd = float(pnt["delivery_fee"].count() * pnc["delivery_fee"].mean() - pnt["delivery_fee"].sum())
    # Per incremental order CM (marginal ROI of waiver)
    marginal_cm_per_inc_order = inc_var_cm_per_user / inc_orders_per_user if inc_orders_per_user != 0 else np.nan
    # Breakeven lift required for free_delivery waiver to be CM-neutral
    c_var_cm_per_ord = float(pnc["var_cm"].mean())
    t_var_cm_per_ord = float(pnt["var_cm"].mean())
    be_rel_lift_pct = 100.0 * (c_var_cm_per_ord / t_var_cm_per_ord - 1.0) if t_var_cm_per_ord > 0 else float("inf")

    # -----------------------------------------------------------------------
    # 3. Weekly Novelty Effect & Time Dynamics (Weeks 9-16)
    # -----------------------------------------------------------------------
    wk_rows = []
    for wk in range(9, 17):
        w_n = post_n[post_n["week_num"] == wk]
        wt_cnt = w_n[w_n["experiment_group"] == "free_delivery"].groupby("customer_id").size().reindex(ut["customer_id"], fill_value=0).to_numpy()
        wc_cnt = w_n[w_n["experiment_group"] == "control"].groupby("customer_id").size().reindex(uc["customer_id"], fill_value=0).to_numpy()
        wt_cm = w_n[w_n["experiment_group"] == "free_delivery"].groupby("customer_id")["var_cm"].sum().reindex(ut["customer_id"], fill_value=0.0).to_numpy()
        wc_cm = w_n[w_n["experiment_group"] == "control"].groupby("customer_id")["var_cm"].sum().reindex(uc["customer_id"], fill_value=0.0).to_numpy()
        res = welch_diff(wt_cnt, wc_cnt)
        cm_res = welch_diff(wt_cm, wc_cm)
        wk_rows.append(
            {
                "week_num": wk,
                "week_label": f"W{wk}",
                "t_orders": int(wt_cnt.sum()),
                "c_orders": int(wc_cnt.sum()),
                "t_orders_per_user": round(res["t_mean"], 5),
                "c_orders_per_user": round(res["c_mean"], 5),
                "abs_lift": round(res["abs_lift"], 5),
                "rel_lift_pct": round(res["rel_lift_pct"], 2),
                "ci_low": round(res["ci_low"], 5),
                "ci_high": round(res["ci_high"], 5),
                "rel_ci_low_pct": round(100.0 * res["ci_low"] / res["c_mean"], 2) if res["c_mean"] > 0 else 0.0,
                "rel_ci_high_pct": round(100.0 * res["ci_high"] / res["c_mean"], 2) if res["c_mean"] > 0 else 0.0,
                "p_value": round(res["p_value"], 6),
                "var_cm_lift_per_user": round(cm_res["abs_lift"], 4),
                "var_cm_p_value": round(cm_res["p_value"], 6),
            }
        )
    weekly_df = pd.DataFrame(wk_rows)
    slope_res = stats.linregress(weekly_df["week_num"], weekly_df["rel_lift_pct"])
    w9_10_lift = float(weekly_df[weekly_df["week_num"].isin([9, 10])]["t_orders"].sum() / n_t / (weekly_df[weekly_df["week_num"].isin([9, 10])]["c_orders"].sum() / n_c) - 1.0) * 100.0
    w11_16_lift = float(weekly_df[weekly_df["week_num"] >= 11]["t_orders"].sum() / n_t / (weekly_df[weekly_df["week_num"] >= 11]["c_orders"].sum() / n_c) - 1.0) * 100.0
    w13_16_lift = float(weekly_df[weekly_df["week_num"] >= 13]["t_orders"].sum() / n_t / (weekly_df[weekly_df["week_num"] >= 13]["c_orders"].sum() / n_c) - 1.0) * 100.0

    # -----------------------------------------------------------------------
    # 4. City Heterogeneity
    # -----------------------------------------------------------------------
    city_rows = []
    for city in ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]:
        cu_t = ut[ut["city"] == city]
        cu_c = uc[uc["city"] == city]
        res_ord = welch_diff(cu_t["night_orders"].to_numpy(), cu_c["night_orders"].to_numpy())
        res_conv = prop_z_test(int(cu_t["night_converted"].sum()), len(cu_t), int(cu_c["night_converted"].sum()), len(cu_c))
        res_cm = welch_diff(cu_t["night_var_cm"].to_numpy(), cu_c["night_var_cm"].to_numpy())
        c_pnt = pnt[pnt["city"] == city]
        c_pnc = pnc[pnc["city"] == city]
        city_rows.append(
            {
                "city": city,
                "n_t": int(len(cu_t)),
                "n_c": int(len(cu_c)),
                "t_conv_pct": round(100.0 * res_conv["t_mean"], 2),
                "c_conv_pct": round(100.0 * res_conv["c_mean"], 2),
                "conv_rel_lift_pct": round(res_conv["rel_lift_pct"], 2),
                "t_orders_per_user": round(res_ord["t_mean"], 4),
                "c_orders_per_user": round(res_ord["c_mean"], 4),
                "orders_abs_lift": round(res_ord["abs_lift"], 4),
                "orders_rel_lift_pct": round(res_ord["rel_lift_pct"], 2),
                "orders_ci_low": round(res_ord["ci_low"], 4),
                "orders_ci_high": round(res_ord["ci_high"], 4),
                "orders_p_value": round(res_ord["p_value"], 6),
                "t_var_cm_per_order": round(float(c_pnt["var_cm"].mean()), 2),
                "c_var_cm_per_order": round(float(c_pnc["var_cm"].mean()), 2),
                "t_var_cm_per_user": round(res_cm["t_mean"], 2),
                "c_var_cm_per_user": round(res_cm["c_mean"], 2),
                "var_cm_lift_per_user": round(res_cm["abs_lift"], 2),
                "var_cm_p_value": round(res_cm["p_value"], 6),
            }
        )
    city_df = pd.DataFrame(city_rows)

    # -----------------------------------------------------------------------
    # 5. SUTVA / Rider-Load Spillover Check
    # -----------------------------------------------------------------------
    sn_load = post_n.groupby(["store_id", "ist_date"]).agg(
        sn_orders=("order_id", "count"),
        avg_deliv_min=("delivered_minutes", "mean"),
        on_time_rate=("is_on_time", "mean"),
    ).reset_index()
    r_load, p_load = stats.pearsonr(sn_load["sn_orders"], sn_load["avg_deliv_min"])
    r_ot, p_ot = stats.pearsonr(sn_load["sn_orders"], sn_load["on_time_rate"])
    # Check rider sharing between treatment & control
    rider_grps = post_n.groupby("rider_id")["experiment_group"].nunique()
    pct_riders_shared = float(100.0 * (rider_grps == 2).mean())

    # Save outputs
    balance_df.to_csv(CLEAN_DIR / "exp_balance.csv", index=False)
    comp_df.to_csv(CLEAN_DIR / "exp_compliance.csv", index=False)
    metrics_df.to_csv(CLEAN_DIR / "exp_metrics.csv", index=False)
    weekly_df.to_csv(CLEAN_DIR / "exp_weekly_lift.csv", index=False)
    city_df.to_csv(CLEAN_DIR / "exp_city_heterogeneity.csv", index=False)

    summary = {
        "srm": {
            "n_free_delivery": n_t,
            "n_control": n_c,
            "total_users": n_t + n_c,
            "share_free_delivery_pct": round(100.0 * n_t / (n_t + n_c), 3),
            "chi2": round(float(chi2_srm), 4),
            "p_value": round(float(p_srm), 4),
            "srm_detected": bool(p_srm < 0.01),
        },
        "city_balance": {"chi2": round(float(chi2_city), 4), "p_value": round(float(p_city), 4)},
        "mwu_night_orders": {"statistic": float(mwu_stat), "p_value": float(mwu_p)},
        "economics": {
            "inc_orders_per_user": round(inc_orders_per_user, 5),
            "inc_var_cm_per_user": round(inc_var_cm_per_user, 4),
            "marginal_cm_per_inc_order": round(float(marginal_cm_per_inc_order), 2),
            "breakeven_rel_lift_pct": round(float(be_rel_lift_pct), 2),
            "actual_rel_lift_pct": round(float(100.0 * inc_orders_per_user / uc["night_orders"].mean()), 2),
            "total_fee_waived_fd_arm": round(total_fee_waived_fd, 2),
            "rollout_42k_inc_orders_8w": round(rollout_42k_inc_orders_8w, 1),
            "rollout_42k_inc_var_cm_8w": round(rollout_42k_inc_var_cm_8w, 2),
        },
        "novelty": {
            "slope_pct_pts_per_week": round(float(slope_res.slope), 3),
            "intercept": round(float(slope_res.intercept), 3),
            "r_value": round(float(slope_res.rvalue), 4),
            "p_value": round(float(slope_res.pvalue), 4),
            "w9_10_pooled_rel_lift_pct": round(w9_10_lift, 2),
            "w11_16_pooled_rel_lift_pct": round(w11_16_lift, 2),
            "w13_16_pooled_rel_lift_pct": round(w13_16_lift, 2),
        },
        "sutva_check": {
            "pct_riders_serving_both_arms": round(pct_riders_shared, 2),
            "store_night_orders_vs_deliv_min_r": round(float(r_load), 4),
            "store_night_orders_vs_deliv_min_p": round(float(p_load), 4),
            "store_night_orders_vs_ontime_r": round(float(r_ot), 4),
            "store_night_orders_vs_ontime_p": round(float(p_ot), 4),
        },
    }
    with open(CLEAN_DIR / "exp_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print("=" * 80)
    print("PHASE 4 — EXPERIMENT READOUT COMPLETE (free_delivery vs control)")
    print("=" * 80)
    print(f"SRM Check: free_delivery={n_t:,} ({summary['srm']['share_free_delivery_pct']}%), control={n_c:,} | chi2={chi2_srm:.4f}, p={p_srm:.4f}")
    print(f"City Balance: chi2={chi2_city:.4f}, p={p_city:.4f}")
    print("\n--- COVARIATE BALANCE ---")
    print(balance_df.to_string(index=False))
    print("\n--- COMPLIANCE (DELIVERY FEES) ---")
    print(comp_df.to_string(index=False))
    print("\n--- PRIMARY & SECONDARY METRICS ---")
    print(metrics_df[["metric", "level", "free_delivery", "control", "abs_lift", "rel_lift_pct", "p_value"]].to_string(index=False))
    print(f"\nMWU night_orders p={mwu_p:.3e}")
    print("\n--- INCREMENTAL ECONOMICS ---")
    for k, v in summary["economics"].items():
        print(f"  {k:32s}: {v}")
    print("\n--- WEEKLY LIFT (NOVELTY EFFECT CHECK) ---")
    print(weekly_df[["week_label", "t_orders", "c_orders", "t_orders_per_user", "c_orders_per_user", "rel_lift_pct", "rel_ci_low_pct", "rel_ci_high_pct", "p_value", "var_cm_lift_per_user"]].to_string(index=False))
    print(f"Linear slope of weekly % lift: {slope_res.slope:.3f} pp/week (p={slope_res.pvalue:.4f}) | W9-10={w9_10_lift:.2f}% vs W11-16={w11_16_lift:.2f}% vs W13-16={w13_16_lift:.2f}%")
    print("\n--- CITY HETEROGENEITY ---")
    print(city_df[["city", "n_t", "n_c", "t_orders_per_user", "c_orders_per_user", "orders_rel_lift_pct", "orders_p_value", "t_var_cm_per_order", "c_var_cm_per_order", "var_cm_lift_per_user", "var_cm_p_value"]].to_string(index=False))
    print("\n--- SUTVA / SPILLOVER CHECK ---")
    print(summary["sutva_check"])
    print("=" * 80)


if __name__ == "__main__":
    main()
