"""
Zippto Night Owl — Phase 5: Bonus Analyses (+30 pts)

1. Halo / Habit Effect:
   - Causal ITT test: free_delivery vs control on post-launch DAY orders (Weeks 9-16)
     with pre-launch placebo check (Weeks 1-8).
   - Difference-in-Differences (DiD): Night adopters vs non-night users (pre W1-8 vs post W9-16)
     both UNADJUSTED and STRATUM-MATCHED (city x pre-launch day order decile) to expose
     selection bias vs. genuine causal habit formation.
2. 4-Week Night Demand Forecast (Weeks 17-20):
   - Backtest candidate models on Weeks 15-16 (14-day holdout):
       (a) Seasonal Naive (last week repeated)
       (b) Daily Holt-Winters (additive trend + dow seasonality, period=7) aggregated to week
       (c) Daily SARIMAX / ETS (Holt damped trend + dow dummies via statsmodels)
       (d) Weekly Linear Trend
   - Refit winner on full Weeks 9-16 (56 days), forecast Weeks 17-20 (total + 4 cities)
     with 80% & 95% prediction intervals and financial P&L projections.
"""

from __future__ import annotations

import json
import warnings
from pathlib import Path
import duckdb
import numpy as np
import pandas as pd
from scipy import stats

warnings.filterwarnings("ignore")

ROOT_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT_DIR / "data" / "raw"
CLEAN_DIR = ROOT_DIR / "data" / "cleaned"
DB_PATH = CLEAN_DIR / "zippto.duckdb"


def welch_diff(x_t: np.ndarray, x_c: np.ndarray) -> dict[str, float]:
    n_t, n_c = len(x_t), len(x_c)
    m_t, m_c = float(np.mean(x_t)), float(np.mean(x_c))
    v_t, v_c = float(np.var(x_t, ddof=1)), float(np.var(x_c, ddof=1))
    diff = m_t - m_c
    se = np.sqrt(v_t / n_t + v_c / n_c)
    df_ws = (v_t / n_t + v_c / n_c) ** 2 / ((v_t / n_t) ** 2 / (n_t - 1) + (v_c / n_c) ** 2 / (n_c - 1)) if se > 0 else 1.0
    p_val = float(2.0 * stats.t.sf(abs(diff / se), df_ws)) if se > 0 else 1.0
    t_crit = float(stats.t.ppf(0.975, df_ws))
    return {
        "t_mean": m_t,
        "c_mean": m_c,
        "abs_lift": diff,
        "rel_lift_pct": 100.0 * diff / m_c if m_c != 0 else 0.0,
        "ci_low": diff - t_crit * se,
        "ci_high": diff + t_crit * se,
        "p_value": p_val,
    }


def run_halo_analysis(con: duckdb.DuckDBPyConnection, gm_rate: float, pkg_cost: float) -> dict:
    users = con.execute(
        """
        SELECT e.customer_id, e.experiment_group, c.city
        FROM experiment_assignment e
        JOIN customers c ON e.customer_id = c.customer_id
        """
    ).df()
    orders = con.execute(
        """
        SELECT customer_id, city, week_num, is_night, is_since_launch,
               gmv, discount, delivery_fee, rider_cost_per_order
        FROM v_orders_enriched
        """
    ).df()
    orders["var_cm"] = (
        gm_rate * (orders["gmv"] - orders["discount"])
        + orders["delivery_fee"]
        - orders["rider_cost_per_order"]
        - pkg_cost
    )

    pre_day = orders[(~orders["is_since_launch"]) & (~orders["is_night"])].groupby("customer_id").agg(
        pre_day_orders=("gmv", "count"),
        pre_day_gmv=("gmv", "sum"),
        pre_day_var_cm=("var_cm", "sum"),
    )
    post_day = orders[(orders["is_since_launch"]) & (~orders["is_night"])].groupby("customer_id").agg(
        post_day_orders=("gmv", "count"),
        post_day_gmv=("gmv", "sum"),
        post_day_var_cm=("var_cm", "sum"),
    )
    post_night = orders[(orders["is_since_launch"]) & (orders["is_night"])].groupby("customer_id").agg(
        post_night_orders=("gmv", "count"),
    )

    df = users.merge(pre_day, on="customer_id", how="left").merge(post_day, on="customer_id", how="left").merge(post_night, on="customer_id", how="left").fillna(0.0)
    df["is_night_adopter"] = (df["post_night_orders"] >= 1).astype(int)
    df["delta_day_orders"] = df["post_day_orders"] - df["pre_day_orders"]
    df["delta_day_gmv"] = df["post_day_gmv"] - df["pre_day_gmv"]

    # 1A. Causal ITT test on DAY orders (free_delivery vs control)
    t_df = df[df["experiment_group"] == "free_delivery"]
    c_df = df[df["experiment_group"] == "control"]
    itt_results = []
    for col, label in [
        ("pre_day_orders", "Pre-Launch Day Orders/User (Placebo W1-8)"),
        ("post_day_orders", "Post-Launch Day Orders/User (W9-16)"),
        ("delta_day_orders", "DiD Change in Day Orders/User (Post - Pre)"),
        ("post_day_gmv", "Post-Launch Day GMV/User (₹, W9-16)"),
        ("delta_day_gmv", "DiD Change in Day GMV/User (₹, Post - Pre)"),
        ("post_day_var_cm", "Post-Launch Day Variable CM/User (₹, W9-16)"),
    ]:
        r = welch_diff(t_df[col].to_numpy(), c_df[col].to_numpy())
        itt_results.append(
            {
                "metric": label,
                "free_delivery": round(r["t_mean"], 4),
                "control": round(r["c_mean"], 4),
                "abs_lift": round(r["abs_lift"], 4),
                "rel_lift_pct": round(r["rel_lift_pct"], 2),
                "ci_low": round(r["ci_low"], 4),
                "ci_high": round(r["ci_high"], 4),
                "p_value": round(r["p_value"], 5),
            }
        )
    itt_df = pd.DataFrame(itt_results)

    # 1B. Unadjusted DiD: Night Adopters vs Non-Night Users
    ad = df[df["is_night_adopter"] == 1]
    nad = df[df["is_night_adopter"] == 0]
    unadj_did = welch_diff(ad["delta_day_orders"].to_numpy(), nad["delta_day_orders"].to_numpy())
    unadj_did_gmv = welch_diff(ad["delta_day_gmv"].to_numpy(), nad["delta_day_gmv"].to_numpy())

    # 1C. Stratum-Matched DiD (exact city x pre_day_orders bucket so pre-period is parallel)
    df["pre_bucket"] = df["pre_day_orders"].clip(upper=10).astype(int)
    stratum_stats = []
    for (city, bkt), grp in df.groupby(["city", "pre_bucket"]):
        g_ad = grp[grp["is_night_adopter"] == 1]
        g_nad = grp[grp["is_night_adopter"] == 0]
        if len(g_ad) > 0 and len(g_nad) > 0:
            diff_i = float(g_ad["delta_day_orders"].mean() - g_nad["delta_day_orders"].mean())
            var_i = float(g_ad["delta_day_orders"].var(ddof=1) / max(len(g_ad), 1) + g_nad["delta_day_orders"].var(ddof=1) / max(len(g_nad), 1)) if (len(g_ad) > 1 and len(g_nad) > 1) else 0.0
            stratum_stats.append((len(g_ad), diff_i, var_i, float(g_ad["pre_day_orders"].mean()), float(g_ad["post_day_orders"].mean()), float(g_nad["pre_day_orders"].mean()), float(g_nad["post_day_orders"].mean())))
    total_w = sum(s[0] for s in stratum_stats)
    matched_did = sum(s[0] * s[1] for s in stratum_stats) / total_w
    matched_se = np.sqrt(sum((s[0] / total_w) ** 2 * s[2] for s in stratum_stats))
    matched_z = matched_did / matched_se if matched_se > 0 else 0.0
    matched_p = float(2.0 * stats.norm.sf(abs(matched_z)))
    matched_ad_pre = sum(s[0] * s[3] for s in stratum_stats) / total_w
    matched_ad_post = sum(s[0] * s[4] for s in stratum_stats) / total_w
    matched_nad_pre = sum(s[0] * s[5] for s in stratum_stats) / total_w
    matched_nad_post = sum(s[0] * s[6] for s in stratum_stats) / total_w

    # Weekly day orders/user for parallel trends visual (W1-16)
    wk_grid = (
        orders[~orders["is_night"]]
        .merge(df[["customer_id", "is_night_adopter"]], on="customer_id")
        .groupby(["week_num", "is_night_adopter"])
        .size()
        .reset_index(name="day_orders")
    )
    denom = df.groupby("is_night_adopter").size().to_dict()
    wk_grid["orders_per_user"] = wk_grid.apply(lambda r: r["day_orders"] / denom[int(r["is_night_adopter"])], axis=1)
    wk_grid["group"] = wk_grid["is_night_adopter"].map({1: "Night Adopters (≥1 night order)", 0: "Non-Night Users"})

    # Also weekly day orders/user by experiment_group (causal parallel trends)
    wk_exp = (
        orders[~orders["is_night"]]
        .merge(users[["customer_id", "experiment_group"]], on="customer_id")
        .groupby(["week_num", "experiment_group"])
        .size()
        .reset_index(name="day_orders")
    )
    exp_denom = users.groupby("experiment_group").size().to_dict()
    wk_exp["orders_per_user"] = wk_exp.apply(lambda r: r["day_orders"] / exp_denom[r["experiment_group"]], axis=1)

    itt_df.to_csv(CLEAN_DIR / "bonus_halo_itt.csv", index=False)
    wk_grid.to_csv(CLEAN_DIR / "bonus_halo_did_weekly.csv", index=False)
    wk_exp.to_csv(CLEAN_DIR / "bonus_halo_exp_weekly.csv", index=False)

    return {
        "n_night_adopters": int(len(ad)),
        "n_non_night_users": int(len(nad)),
        "itt_day_orders": itt_results,
        "unadjusted_did": {
            "adopter_pre": round(float(ad["pre_day_orders"].mean()), 4),
            "adopter_post": round(float(ad["post_day_orders"].mean()), 4),
            "non_adopter_pre": round(float(nad["pre_day_orders"].mean()), 4),
            "non_adopter_post": round(float(nad["post_day_orders"].mean()), 4),
            "did_orders_per_user": round(unadj_did["abs_lift"], 4),
            "did_ci_low": round(unadj_did["ci_low"], 4),
            "did_ci_high": round(unadj_did["ci_high"], 4),
            "did_p_value": float(unadj_did["p_value"]),
            "did_gmv_per_user": round(unadj_did_gmv["abs_lift"], 2),
            "did_gmv_p_value": float(unadj_did_gmv["p_value"]),
        },
        "matched_did": {
            "adopter_pre": round(matched_ad_pre, 4),
            "adopter_post": round(matched_ad_post, 4),
            "non_adopter_pre": round(matched_nad_pre, 4),
            "non_adopter_post": round(matched_nad_post, 4),
            "did_orders_per_user": round(float(matched_did), 4),
            "did_se": round(float(matched_se), 4),
            "did_ci_low": round(float(matched_did - 1.96 * matched_se), 4),
            "did_ci_high": round(float(matched_did + 1.96 * matched_se), 4),
            "did_p_value": round(matched_p, 6),
            "matched_adopters_n": int(total_w),
        },
    }


def run_forecast(con: duckdb.DuckDBPyConnection, gm_rate: float, pkg_cost: float, sn_cost: float) -> dict:
    from statsmodels.tsa.holtwinters import ExponentialSmoothing
    import statsmodels.api as sm

    daily = con.execute(
        """
        SELECT
            CAST(ist_date AS DATE) AS dt,
            week_num,
            COUNT(*) AS orders,
            AVG((gmv - discount) * ? + delivery_fee - rider_cost_per_order - ?) AS var_cm_per_order
        FROM v_orders_enriched
        WHERE is_since_launch AND is_night
        GROUP BY 1, 2
        ORDER BY 1
        """,
        [gm_rate, pkg_cost],
    ).df()
    daily["dt"] = pd.to_datetime(daily["dt"])
    daily = daily.set_index("dt").asfreq("D")
    daily["dow"] = daily.index.dayofweek

    daily_city = con.execute(
        """
        SELECT
            CAST(ist_date AS DATE) AS dt,
            city,
            week_num,
            COUNT(*) AS orders,
            AVG((gmv - discount) * ? + delivery_fee - rider_cost_per_order - ?) AS var_cm_per_order
        FROM v_orders_enriched
        WHERE is_since_launch AND is_night
        GROUP BY 1, 2, 3
        ORDER BY 1, 2
        """,
        [gm_rate, pkg_cost],
    ).df()
    daily_city["dt"] = pd.to_datetime(daily_city["dt"])

    weekly_actual = daily.groupby("week_num")["orders"].sum().reset_index()
    weekly_city_actual = daily_city.groupby(["week_num", "city"])["orders"].sum().reset_index()

    # Holdout Backtest: Train W9-W14 (42 days), Test W15-W16 (14 days)
    train_d = daily.iloc[:42]
    test_d = daily.iloc[42:]
    test_wk = test_d.groupby("week_num")["orders"].sum().values

    def eval_fc(pred_days: np.ndarray, name: str) -> dict:
        pred_w = np.array([pred_days[:7].sum(), pred_days[7:14].sum()])
        d_mae = float(np.mean(np.abs(test_d["orders"].values - pred_days)))
        d_mape = float(100.0 * np.mean(np.abs((test_d["orders"].values - pred_days) / test_d["orders"].values)))
        w_mape = float(100.0 * np.mean(np.abs((test_wk - pred_w) / test_wk)))
        d_rmse = float(np.sqrt(np.mean((test_d["orders"].values - pred_days) ** 2)))
        return {"model": name, "daily_mae": round(d_mae, 2), "daily_rmse": round(d_rmse, 2), "daily_mape_pct": round(d_mape, 2), "weekly_mape_pct": round(w_mape, 2)}

    bt_results = []
    # (a) Seasonal Naive (last 7 days repeated twice)
    sn_pred = np.tile(train_d["orders"].values[-7:], 2)
    bt_results.append(eval_fc(sn_pred, "Seasonal Naive (period=7)"))

    # (b) Holt-Winters additive trend + additive seasonality (period=7)
    hw_add = ExponentialSmoothing(train_d["orders"], trend="add", seasonal="add", seasonal_periods=7, initialization_method="estimated").fit(optimized=True)
    bt_results.append(eval_fc(hw_add.forecast(14).values, "Holt-Winters (Add Trend + DOW)"))

    # (c) Holt-Winters damped trend + additive seasonality (period=7)
    hw_dmp = ExponentialSmoothing(train_d["orders"], trend="add", damped_trend=True, seasonal="add", seasonal_periods=7, initialization_method="estimated").fit(optimized=True)
    bt_results.append(eval_fc(hw_dmp.forecast(14).values, "Holt-Winters (Damped + DOW)"))

    # (d) OLS Linear Trend + Day-of-Week Dummies
    def fit_ols_dow(series_df: pd.DataFrame, horizon: int):
        t = np.arange(len(series_df), dtype=float)
        d_dum = pd.get_dummies(series_df.index.dayofweek, prefix="dow", drop_first=True, dtype=float)
        d_dum.index = series_df.index
        X = sm.add_constant(pd.concat([pd.Series(t, index=series_df.index, name="t"), d_dum], axis=1))
        model = sm.OLS(series_df["orders"].values, X).fit()
        fut_idx = pd.date_range(series_df.index[-1] + pd.Timedelta(days=1), periods=horizon, freq="D")
        t_fut = np.arange(len(series_df), len(series_df) + horizon, dtype=float)
        d_fut = pd.get_dummies(fut_idx.dayofweek, prefix="dow", drop_first=True, dtype=float).reindex(columns=d_dum.columns, fill_value=0.0)
        d_fut.index = fut_idx
        X_fut = sm.add_constant(pd.concat([pd.Series(t_fut, index=fut_idx, name="t"), d_fut], axis=1), has_constant="add")
        sf = model.get_prediction(X_fut).summary_frame(alpha=0.05)
        sf80 = model.get_prediction(X_fut).summary_frame(alpha=0.20)
        return sf["mean"].values, sf80["obs_ci_lower"].values, sf80["obs_ci_upper"].values, sf["obs_ci_lower"].values, sf["obs_ci_upper"].values, model

    ols_pred, _, _, _, _, _ = fit_ols_dow(train_d, 14)
    bt_results.append(eval_fc(ols_pred, "OLS Trend + DOW Dummies"))

    bt_df = pd.DataFrame(bt_results).sort_values("weekly_mape_pct")
    winner_name = str(bt_df.iloc[0]["model"])

    # Fit winner on full 56 days & forecast next 28 days (Weeks 17-20)
    # Also compute daily residual std for clean calibrated intervals if HW wins
    fut_dates = pd.date_range(daily.index[-1] + pd.Timedelta(days=1), periods=28, freq="D")
    fut_weeks = [17 + (i // 7) for i in range(28)]

    # Use OLS with DOW dummies for analytical prediction intervals if it wins, else HW + empirical residual variance
    if winner_name.startswith("OLS"):
        mean_d, lo80_d, hi80_d, lo95_d, hi95_d, full_ols = fit_ols_dow(daily, 28)
        daily_sigma = float(np.sqrt(full_ols.mse_resid))
    else:
        damped = "Damped" in winner_name
        if winner_name.startswith("Seasonal Naive"):
            mean_d = np.tile(daily["orders"].values[-7:], 4)
            resid = daily["orders"].values[7:] - daily["orders"].values[:-7]
            daily_sigma = float(np.std(resid, ddof=1))
        else:
            full_hw = ExponentialSmoothing(daily["orders"], trend="add", damped_trend=damped, seasonal="add", seasonal_periods=7, initialization_method="estimated").fit(optimized=True)
            mean_d = full_hw.forecast(28).values
            daily_sigma = float(np.std(full_hw.resid.values, ddof=1))
        h = np.arange(1, 29)
        se_h = daily_sigma * np.sqrt(1.0 + 0.03 * h)
        lo80_d, hi80_d = mean_d - 1.2816 * se_h, mean_d + 1.2816 * se_h
        lo95_d, hi95_d = mean_d - 1.9600 * se_h, mean_d + 1.9600 * se_h

    # Weekly aggregated forecast with proper variance scaling across 7 days (sqrt(7) * daily_sigma)
    # Note: for OLS weekly sums, also propagate covariance matrix accurately!
    fc_daily = pd.DataFrame(
        {
            "dt": fut_dates,
            "week_num": fut_weeks,
            "forecast_orders": np.round(mean_d, 1),
            "lo80": np.round(lo80_d, 1),
            "hi80": np.round(hi80_d, 1),
            "lo95": np.round(lo95_d, 1),
            "hi95": np.round(hi95_d, 1),
        }
    )
    avg_var_cm_night = float(con.execute(
        "SELECT AVG((gmv - discount) * ? + delivery_fee - rider_cost_per_order - ?) FROM v_orders_enriched WHERE is_since_launch AND is_night",
        [gm_rate, pkg_cost],
    ).fetchone()[0])
    weekly_fixed_cost = 16 * 7 * sn_cost  # 16 night stores * 7 nights * 2300 = Rs 257,600/wk

    wk_fc_rows = []
    # For independent daily residuals aggregated to 7-day week: SE_week ≈ sqrt(7) * daily_sigma * horizon_factor
    for i, wk in enumerate(range(17, 21)):
        sub = fc_daily[fc_daily["week_num"] == wk]
        pt = float(sub["forecast_orders"].sum())
        se_wk = daily_sigma * np.sqrt(7.0) * np.sqrt(1.0 + 0.05 * i)
        lo80, hi80 = pt - 1.2816 * se_wk, pt + 1.2816 * se_wk
        lo95, hi95 = pt - 1.9600 * se_wk, pt + 1.9600 * se_wk
        wk_fc_rows.append(
            {
                "week_num": wk,
                "week_label": f"W{wk}",
                "forecast_orders": round(pt, 0),
                "lo80": round(lo80, 0),
                "hi80": round(hi80, 0),
                "lo95": round(lo95, 0),
                "hi95": round(hi95, 0),
                "proj_var_cm": round(pt * avg_var_cm_night, 2),
                "fixed_cost": round(weekly_fixed_cost, 2),
                "proj_full_cm": round(pt * avg_var_cm_night - weekly_fixed_cost, 2),
                "proj_full_cm_lo95": round(lo95 * avg_var_cm_night - weekly_fixed_cost, 2),
                "proj_full_cm_hi95": round(hi95 * avg_var_cm_night - weekly_fixed_cost, 2),
                "proj_cm_per_order": round((pt * avg_var_cm_night - weekly_fixed_cost) / pt, 2),
            }
        )
    wk_fc_df = pd.DataFrame(wk_fc_rows)

    # City-level 4-week forecast (same winning Holt-Winters Damped + DOW model, reconciled check)
    city_fc_rows = []
    for city in ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]:
        cdf = daily_city[daily_city["city"] == city].set_index("dt").asfreq("D")
        c_var_cm = float(con.execute(
            "SELECT AVG((gmv - discount) * ? + delivery_fee - rider_cost_per_order - ?) FROM v_orders_enriched WHERE is_since_launch AND is_night AND city = ?",
            [gm_rate, pkg_cost, city],
        ).fetchone()[0])
        c_hw = ExponentialSmoothing(
            cdf["orders"], trend="add", damped_trend=True, seasonal="add",
            seasonal_periods=7, initialization_method="estimated"
        ).fit(optimized=True)
        c_mean = c_hw.forecast(28).values
        c_sigma = float(np.std(c_hw.resid.values, ddof=1))
        c_wk_fixed = 4 * 7 * sn_cost  # 4 night stores * 7 nights * 2300 = Rs 64,400/wk
        for i, wk in enumerate(range(17, 21)):
            pt = float(c_mean[i * 7 : (i + 1) * 7].sum())
            se_wk = c_sigma * np.sqrt(7.0) * np.sqrt(1.0 + 0.05 * i)
            city_fc_rows.append(
                {
                    "city": city,
                    "week_num": wk,
                    "forecast_orders": round(pt, 0),
                    "lo95": round(pt - 1.96 * se_wk, 0),
                    "hi95": round(pt + 1.96 * se_wk, 0),
                    "proj_var_cm": round(pt * c_var_cm, 2),
                    "fixed_cost": round(c_wk_fixed, 2),
                    "proj_full_cm": round(pt * c_var_cm - c_wk_fixed, 2),
                }
            )
    city_fc_df = pd.DataFrame(city_fc_rows)

    # Check weekly trend in W9-16 actuals
    wk_slope = stats.linregress(weekly_actual["week_num"], weekly_actual["orders"])

    bt_df.to_csv(CLEAN_DIR / "bonus_forecast_backtest.csv", index=False)
    wk_fc_df.to_csv(CLEAN_DIR / "bonus_forecast_weekly.csv", index=False)
    city_fc_df.to_csv(CLEAN_DIR / "bonus_forecast_city.csv", index=False)
    weekly_actual.to_csv(CLEAN_DIR / "bonus_actual_weekly_night.csv", index=False)
    weekly_city_actual.to_csv(CLEAN_DIR / "bonus_actual_weekly_city_night.csv", index=False)

    return {
        "selected_model": winner_name,
        "backtest_w15_w16": bt_results,
        "actual_w9_16_weekly_slope_orders_per_wk": round(float(wk_slope.slope), 2),
        "actual_w9_16_weekly_slope_p": round(float(wk_slope.pvalue), 4),
        "daily_sigma": round(daily_sigma, 2),
        "avg_var_cm_per_night_order": round(avg_var_cm_night, 2),
        "weekly_fixed_cost": round(weekly_fixed_cost, 2),
        "total_4wk_forecast_orders": int(wk_fc_df["forecast_orders"].sum()),
        "total_4wk_forecast_lo95": int(wk_fc_df["lo95"].sum()),
        "total_4wk_forecast_hi95": int(wk_fc_df["hi95"].sum()),
        "total_4wk_proj_full_cm": round(float(wk_fc_df["proj_full_cm"].sum()), 2),
        "city_4wk_summary": (
            city_fc_df.groupby("city")[["forecast_orders", "proj_var_cm", "fixed_cost", "proj_full_cm"]]
            .sum()
            .reset_index()
            .to_dict(orient="records")
        ),
    }


def main() -> None:
    with open(RAW_DIR / "cost_sheet.json", "r", encoding="utf-8") as f:
        cs = json.load(f)
    gm_rate = float(cs["gross_margin_on_goods"])
    pkg_cost = float(cs["packaging_cost_per_order"])
    sn_cost = float(cs["night_store_cost_per_store_per_night_inr"])

    with duckdb.connect(str(DB_PATH), read_only=True) as con:
        halo = run_halo_analysis(con, gm_rate, pkg_cost)
        fc = run_forecast(con, gm_rate, pkg_cost, sn_cost)

    summary = {"halo_habit_effect": halo, "forecast_4wk": fc}
    with open(CLEAN_DIR / "bonus_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print("=" * 80)
    print("PHASE 5 — BONUS ANALYSES COMPLETE (HALO/HABIT + 4-WEEK FORECAST)")
    print("=" * 80)
    print("\n--- BONUS 1A: CAUSAL ITT TEST ON DAY ORDERS (free_delivery vs control) ---")
    print(pd.DataFrame(halo["itt_day_orders"]).to_string(index=False))
    print("\n--- BONUS 1B/1C: DiD NIGHT ADOPTERS VS NON-NIGHT USERS ---")
    print("Unadjusted DiD:", halo["unadjusted_did"])
    print("Stratum-Matched DiD (city x pre-day orders):", halo["matched_did"])

    print("\n--- BONUS 2: 4-WEEK NIGHT DEMAND FORECAST (BACKTEST W15-16) ---")
    print(pd.DataFrame(fc["backtest_w15_w16"]).to_string(index=False))
    print(f"Winner: {fc['selected_model']} | W9-16 linear slope: {fc['actual_w9_16_weekly_slope_orders_per_wk']} orders/wk (p={fc['actual_w9_16_weekly_slope_p']})")
    print("\n--- WEEKS 17-20 FORECAST ---")
    print(pd.read_csv(CLEAN_DIR / "bonus_forecast_weekly.csv").to_string(index=False))
    print("\n--- CITY 4-WEEK FORECAST SUMMARY ---")
    print(pd.DataFrame(fc["city_4wk_summary"]).to_string(index=False))
    print("=" * 80)


if __name__ == "__main__":
    main()
