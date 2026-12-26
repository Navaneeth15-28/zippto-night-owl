"""
Zippto Night Owl — Live Interactive Executive Dashboard (M5 + Bonus 3)

Run locally:
    streamlit run dashboard/app.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

# Ensure local imports work on Streamlit Community Cloud
APP_DIR = Path(__file__).resolve().parent
ROOT_DIR = APP_DIR.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from ask_the_data import answer_question

CLEAN_DIR = ROOT_DIR / "data" / "cleaned"
DB_PATH = CLEAN_DIR / "zippto.duckdb"

# Sync optional Streamlit secret OPENAI_API_KEY into env for ask_the_data
try:
    if "OPENAI_API_KEY" in st.secrets and not os.getenv("OPENAI_API_KEY"):
        os.environ["OPENAI_API_KEY"] = st.secrets["OPENAI_API_KEY"]
except Exception:
    pass

# Palette (executive light theme)
INDIGO = "#4F46E5"
EMERALD = "#059669"
ROSE = "#E11D48"
AMBER = "#D97706"
SLATE = "#475569"
SLATE_LIGHT = "#CBD5E1"
CITY_COLORS = {
    "Bengaluru": "#4F46E5",
    "Mumbai": "#0EA5E9",
    "Gurugram": "#F59E0B",
    "Hyderabad": "#E11D48",
}

st.set_page_config(
    page_title="Zippto Night Owl — Executive Analytics",
    page_icon=":material/dark_mode:",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ---------------------------------------------------------------------------
# Cached Data Loading
# ---------------------------------------------------------------------------
@st.cache_data(ttl=3600, max_entries=4)
def load_precomputed() -> dict:
    """Load pre-verified Phase 1-5 CSV & JSON outputs for instant dashboard load."""
    data = {
        "dq_table": pd.read_csv(CLEAN_DIR / "dq_audit_table.csv"),
        "dq_summary": json.loads((CLEAN_DIR / "dq_audit_summary.json").read_text(encoding="utf-8")),
        "ue_nd": pd.read_csv(CLEAN_DIR / "ue_night_vs_day.csv"),
        "ue_hb": pd.read_csv(CLEAN_DIR / "ue_hour_band.csv"),
        "ue_city": pd.read_csv(CLEAN_DIR / "ue_city_day_night.csv"),
        "ue_store": pd.read_csv(CLEAN_DIR / "ue_breakeven_store.csv"),
        "ue_be_city": pd.read_csv(CLEAN_DIR / "ue_breakeven_city.csv"),
        "ue_weekly": pd.read_csv(CLEAN_DIR / "ue_weekly.csv"),
        "ue_summary": json.loads((CLEAN_DIR / "ue_summary.json").read_text(encoding="utf-8")),
        "q12": pd.read_csv(CLEAN_DIR / "q12_answers.csv"),
        "exp_balance": pd.read_csv(CLEAN_DIR / "exp_balance.csv"),
        "exp_comp": pd.read_csv(CLEAN_DIR / "exp_compliance.csv"),
        "exp_metrics": pd.read_csv(CLEAN_DIR / "exp_metrics.csv"),
        "exp_weekly": pd.read_csv(CLEAN_DIR / "exp_weekly_lift.csv"),
        "exp_city": pd.read_csv(CLEAN_DIR / "exp_city_heterogeneity.csv"),
        "exp_summary": json.loads((CLEAN_DIR / "exp_summary.json").read_text(encoding="utf-8")),
        "halo_itt": pd.read_csv(CLEAN_DIR / "bonus_halo_itt.csv"),
        "halo_did_wk": pd.read_csv(CLEAN_DIR / "bonus_halo_did_weekly.csv"),
        "halo_exp_wk": pd.read_csv(CLEAN_DIR / "bonus_halo_exp_weekly.csv"),
        "fc_bt": pd.read_csv(CLEAN_DIR / "bonus_forecast_backtest.csv"),
        "fc_wk": pd.read_csv(CLEAN_DIR / "bonus_forecast_weekly.csv"),
        "fc_city": pd.read_csv(CLEAN_DIR / "bonus_forecast_city.csv"),
        "fc_act_wk": pd.read_csv(CLEAN_DIR / "bonus_actual_weekly_night.csv"),
        "fc_act_city": pd.read_csv(CLEAN_DIR / "bonus_actual_weekly_city_night.csv"),
        "bonus_summary": json.loads((CLEAN_DIR / "bonus_summary.json").read_text(encoding="utf-8")),
        "scen_city": pd.read_csv(CLEAN_DIR / "scenario_city_breakdown.csv"),
        "scen_sum": pd.read_csv(CLEAN_DIR / "scenario_summary.csv"),
    }
    return data


@st.cache_data(ttl=3600, max_entries=16)
def query_filtered_kpis(
    cities: tuple[str, ...],
    hour_bands: tuple[str, ...],
    wk_min: int,
    wk_max: int,
    exp_group: str,
) -> tuple[dict, pd.DataFrame, pd.DataFrame]:
    """Run parameterized DuckDB aggregation respecting all global sidebar filters."""
    if not cities or not hour_bands:
        return {}, pd.DataFrame(), pd.DataFrame()

    c_placeholders = ",".join(["?"] * len(cities))
    h_placeholders = ",".join(["?"] * len(hour_bands))
    params: list = list(cities) + list(hour_bands) + [wk_min, wk_max]
    exp_sql = ""
    if exp_group != "All":
        exp_sql = " AND experiment_group = ?"
        params.append(exp_group)

    with duckdb.connect(str(DB_PATH), read_only=True) as con:
        base_where = f"""
            city IN ({c_placeholders})
            AND hour_band IN ({h_placeholders})
            AND week_num BETWEEN ? AND ?
            {exp_sql}
        """
        kpi_df = con.execute(
            f"""
            SELECT
                COUNT(*) AS orders,
                SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
                SUM(gmv) AS gross_gmv,
                SUM(net_gmv) AS net_gmv,
                SUM(refunded_gmv) AS refunded_gmv,
                AVG(gmv) AS aov,
                AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END) AS on_time_rate,
                SUM((gmv - discount) * 0.22 + delivery_fee - rider_cost_per_order - 7.0) AS var_cm,
                COUNT(DISTINCT customer_id) AS customers
            FROM v_orders_enriched
            WHERE {base_where}
            """,
            params,
        ).df()

        # Repeat rate on filtered orders
        rep_df = con.execute(
            f"""
            WITH c_ord AS (
                SELECT customer_id, COUNT(*) AS n
                FROM v_orders_enriched
                WHERE {base_where}
                GROUP BY customer_id
            )
            SELECT AVG(CASE WHEN n >= 2 THEN 1.0 ELSE 0.0 END) AS repeat_rate
            FROM c_ord
            """,
            params,
        ).df()

        # Fixed night store cost matching selected cities, weeks (>=9), and if night band selected
        include_night = "00-04 Night" in hour_bands
        if include_night and wk_max >= 9:
            sn_cost = con.execute(
                f"""
                SELECT COALESCE(SUM(fixed_cost_inr), 0.0) AS fixed_cost
                FROM store_nights
                WHERE city IN ({c_placeholders})
                  AND CAST(FLOOR(DATE_DIFF('day', DATE '2026-08-03', night_date) / 7) + 1 AS INT) BETWEEN ? AND ?
                """,
                list(cities) + [max(wk_min, 9), wk_max],
            ).fetchone()[0]
            # Scale fixed cost strictly if viewing a single experiment arm (~50% share) only as note;
            # keep unscaled actual store fixed cost for "All"
        else:
            sn_cost = 0.0

        wk_trend = con.execute(
            f"""
            SELECT
                week_num,
                CASE WHEN is_night THEN 'Night (00-04 IST)' ELSE 'Day (04-24 IST)' END AS period,
                COUNT(*) AS orders,
                SUM(net_gmv) AS net_gmv,
                SUM((gmv - discount) * 0.22 + delivery_fee - rider_cost_per_order - 7.0) AS var_cm,
                AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END) AS on_time_rate
            FROM v_orders_enriched
            WHERE {base_where}
            GROUP BY week_num, 2
            ORDER BY week_num, 2
            """,
            params,
        ).df()

        city_snap = con.execute(
            f"""
            SELECT
                city,
                CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS period,
                COUNT(*) AS orders,
                SUM(net_gmv) AS net_gmv,
                AVG(gmv) AS aov,
                SUM((gmv - discount) * 0.22 + delivery_fee - rider_cost_per_order - 7.0) AS var_cm
            FROM v_orders_enriched
            WHERE {base_where}
            GROUP BY city, 2
            ORDER BY city, 2
            """,
            params,
        ).df()

    row = kpi_df.iloc[0].to_dict()
    row["repeat_rate"] = float(rep_df.iloc[0]["repeat_rate"] or 0.0)
    row["fixed_cost"] = float(sn_cost) if exp_group == "All" else 0.0
    row["full_cm"] = float((row["var_cm"] or 0.0) - row["fixed_cost"])
    orders_n = int(row["orders"] or 0)
    row["cm_per_order"] = row["full_cm"] / orders_n if orders_n > 0 else 0.0
    row["var_cm_per_order"] = float(row["var_cm"] or 0.0) / orders_n if orders_n > 0 else 0.0
    row["refund_rate"] = (
        100.0 * float(row["refunded_gmv"] or 0.0) / float(row["gross_gmv"])
        if (row["gross_gmv"] or 0) > 0
        else 0.0
    )
    return row, wk_trend, city_snap


@st.cache_data(ttl=3600, max_entries=4)
def load_store_night_heatmap() -> pd.DataFrame:
    with duckdb.connect(str(DB_PATH), read_only=True) as con:
        return con.execute(
            """
            SELECT
                sn.store_id,
                sn.city,
                CAST(FLOOR(DATE_DIFF('day', DATE '2026-08-03', sn.night_date) / 7) + 1 AS INT) AS week_num,
                SUM(sn.night_orders) AS orders,
                SUM(sn.fixed_cost_inr) AS fixed_cost,
                COALESCE(SUM(o.var_cm), 0.0) AS var_cm,
                (COALESCE(SUM(o.var_cm), 0.0) - SUM(sn.fixed_cost_inr)) / NULLIF(SUM(sn.night_orders), 0) AS full_cm_per_order
            FROM store_nights sn
            LEFT JOIN (
                SELECT
                    store_id,
                    CAST(ist_date AS DATE) AS night_date,
                    SUM((gmv - discount) * 0.22 + delivery_fee - rider_cost_per_order - 7.0) AS var_cm
                FROM v_orders_enriched
                WHERE is_since_launch AND is_night
                GROUP BY 1, 2
            ) o ON sn.store_id = o.store_id AND CAST(sn.night_date AS DATE) = o.night_date
            GROUP BY 1, 2, 3
            ORDER BY 2, 1, 3
            """
        ).df()


def fmt_inr(val: float, compact: bool = False) -> str:
    sign = "-" if val < 0 else ""
    av = abs(val)
    if compact:
        if av >= 1e7:
            return f"{sign}₹{av/1e7:.2f} Cr"
        if av >= 1e5:
            return f"{sign}₹{av/1e5:.2f} L"
        if av >= 1e3:
            return f"{sign}₹{av/1e3:.1f}K"
    return f"{sign}₹{av:,.2f}"


# ---------------------------------------------------------------------------
# Load Data & Sidebar Filters
# ---------------------------------------------------------------------------
D = load_precomputed()

with st.sidebar:
    st.markdown("### :material/dark_mode: Zippto Night Owl")
    st.caption("Late-night (00:00–04:00 IST) profitability & experiment decision studio")
    st.divider()

    st.markdown("#### Global filters")
    sel_cities = st.multiselect(
        "Cities",
        options=["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"],
        default=["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"],
        key="flt_cities",
    )
    period_preset = st.segmented_control(
        "Time window",
        options=["Since launch (W9–16)", "Pre-launch (W1–8)", "All 16 weeks"],
        default="Since launch (W9–16)",
        key="flt_preset",
    )
    if period_preset == "Since launch (W9–16)":
        default_range = (9, 16)
    elif period_preset == "Pre-launch (W1–8)":
        default_range = (1, 8)
    else:
        default_range = (1, 16)

    wk_range = st.slider(
        "Week range",
        min_value=1,
        max_value=16,
        value=default_range,
        key="flt_weeks",
    )
    sel_bands = st.multiselect(
        "Hour bands (IST)",
        options=["00-04 Night", "06-22 Core Day", "22-24 Late Evening"],
        default=["00-04 Night", "06-22 Core Day", "22-24 Late Evening"],
        key="flt_bands",
    )
    sel_exp = st.segmented_control(
        "Experiment group",
        options=["All", "free_delivery", "control"],
        default="All",
        key="flt_exp",
    )

    st.divider()
    st.info(
        "Pivot: End free delivery immediately; keep Bengaluru (4 stores) and Mumbai (3–4 stores) at ₹25 fee; pause Gurugram & Hyderabad.",
        title="Executive verdict",
        icon=":material/verified:",
    )
    st.caption("Data: 316,981 cleaned delivered orders (3 Aug – 22 Nov 2026 IST). All metrics cross-verified in DuckDB SQL & Pandas.")

# ---------------------------------------------------------------------------
# Header & Navigation
# ---------------------------------------------------------------------------
st.title("Zippto Night Owl analytics")
st.caption("Principal Analyst decision dashboard: profitability, A/B experiment readout, habit/halo test, 4-week forecast, and safe SQL chat.")

tabs = [
    "Executive overview",
    "Unit economics & cities",
    "Experiment readout",
    "Habit effect & forecast",
    "Data quality & 12 Qs",
    "Ask the data",
]
active_tab = st.segmented_control(
    "Section",
    options=tabs,
    default=tabs[0],
    label_visibility="collapsed",
    key="nav_tab",
)

# ---------------------------------------------------------------------------
# TAB 1: EXECUTIVE OVERVIEW
# ---------------------------------------------------------------------------
if active_tab == "Executive overview":
    kpi, wk_trend, city_snap = query_filtered_kpis(
        tuple(sel_cities), tuple(sel_bands), wk_range[0], wk_range[1], sel_exp or "All"
    )
    if not kpi or (kpi.get("orders") or 0) == 0:
        st.warning("No orders match the current filter selection. Widen cities, weeks, or hour bands.")
    else:
        c1, c2, c3, c4, c5, c6 = st.columns(6)
        with c1:
            with st.container(border=True):
                st.metric("Delivered orders", f"{int(kpi['orders']):,}")
        with c2:
            with st.container(border=True):
                st.metric("Net GMV", fmt_inr(float(kpi["net_gmv"]), compact=True))
        with c3:
            with st.container(border=True):
                st.metric("Avg order value", fmt_inr(float(kpi["aov"])))
        with c4:
            with st.container(border=True):
                label = "Full CM / order" if sel_exp == "All" else "Var CM / order"
                val = kpi["cm_per_order"] if sel_exp == "All" else kpi["var_cm_per_order"]
                st.metric(label, fmt_inr(float(val)))
        with c5:
            with st.container(border=True):
                st.metric("Repeat rate", f"{100.0 * kpi['repeat_rate']:.1f}%")
        with c6:
            with st.container(border=True):
                st.metric("On-time SLA", f"{100.0 * kpi['on_time_rate']:.1f}%")

        if sel_exp != "All":
            st.caption("Note: Fixed night store cost (₹2,300/store-night) is excluded from single-arm KPIs because stores serve both arms simultaneously.")

        col_l, col_r = st.columns([3, 2])
        with col_l:
            st.subheader("Weekly order volume (Night vs. Day)")
            fig_wk = px.bar(
                wk_trend,
                x="week_num",
                y="orders",
                color="period",
                color_discrete_map={"Night (00-04 IST)": INDIGO, "Day (04-24 IST)": "#94A3B8"},
                labels={"week_num": "Week", "orders": "Delivered orders", "period": "Period"},
                barmode="stack",
            )
            fig_wk.add_vline(x=8.5, line_dash="dash", line_color=ROSE, annotation_text="Night Owl launch (W9)")
            fig_wk.update_layout(height=360, margin=dict(l=10, r=10, t=20, b=10), legend=dict(orientation="h", y=1.12))
            st.plotly_chart(fig_wk, width="stretch", alt="Stacked bar chart of weekly delivered orders split by day and night")

        with col_r:
            st.subheader("Strategic P&L scenarios (annualized)")
            sc = D["scen_sum"].copy()
            sc["short"] = [
                "Status quo (50% FD)",
                "100% Free delivery",
                "End FD (16 stores, W16)",
                "End FD (16 stores, Ctrl)",
                "Pivot A: BLR(4)+MUM(4)",
                "Pivot B: BLR(4)+MUM(3)",
                "Full shutdown (0)",
            ]
            sc["color"] = np.where(sc["full_cm_annualized"] >= 0, EMERALD, ROSE)
            fig_sc = go.Figure(
                go.Bar(
                    x=sc["full_cm_annualized"] / 1e5,
                    y=sc["short"],
                    orientation="h",
                    marker_color=sc["color"],
                    text=[f"{v/1e5:+.1f}L" for v in sc["full_cm_annualized"]],
                    textposition="outside",
                )
            )
            fig_sc.add_vline(x=0, line_color=SLATE)
            fig_sc.update_layout(
                height=360,
                margin=dict(l=10, r=40, t=20, b=10),
                xaxis_title="Annualized full night CM (₹ Lakhs)",
                yaxis=dict(autorange="reversed"),
            )
            st.plotly_chart(fig_sc, width="stretch", alt="Horizontal bar chart comparing annualized night contribution margin across seven strategic scenarios")

        st.subheader("Filtered summary by city and period")
        cs_disp = city_snap.copy()
        cs_disp["Net GMV"] = cs_disp["net_gmv"].map(lambda v: fmt_inr(v))
        cs_disp["AOV"] = cs_disp["aov"].map(lambda v: fmt_inr(v))
        cs_disp["Var CM"] = cs_disp["var_cm"].map(lambda v: fmt_inr(v))
        st.dataframe(
            cs_disp[["city", "period", "orders", "Net GMV", "AOV", "Var CM"]].rename(
                columns={"city": "City", "period": "Period", "orders": "Orders"}
            ),
            width="stretch",
            hide_index=True,
            alt="City and period summary table for the active filter selection",
        )

        with st.container(border=True):
            st.markdown("#### Why Pivot (not full continue, not full shutdown)?")
            k1, k2, k3 = st.columns(3)
            k1.markdown("**1. Loss is driven by fixed store drag**\n\nNight orders earn **+₹48.71** variable CM/order, but **₹70.23/order** fixed night store cost pushes Night Owl to **-₹21.52/order** (**-₹6.32L** over 8 weeks). Gurugram + Hyderabad cause **83.8%** of losses.")
            k2.markdown("**2. Free delivery destroys margin**\n\nOverall ITT lift is **+14.85%** vs. **+66.37%** required to break even on the ₹25 fee waiver. By **Week 16**, lift decayed to **-0.03%** (`p = 0.994`), confirming a pure novelty trap.")
            k3.markdown("**3. No day-order habit halo**\n\nCausal ITT on post-launch day orders is null (**+0.95%, p = 0.275**) and matched DiD is **-0.032 orders/user (p = 0.256)**. Ending free delivery + pausing GUR/HYD swings P&L from **-₹41.0L/yr** to **+₹8.1L to +₹14.7L/yr**.")

# ---------------------------------------------------------------------------
# TAB 2: UNIT ECONOMICS & CITY DRILL-DOWN
# ---------------------------------------------------------------------------
elif active_tab == "Unit economics & cities":
    st.subheader("Per-order contribution margin waterfall (since launch, W9–16)")
    ue_nd = D["ue_nd"]
    night_r = ue_nd[ue_nd["period"].str.startswith("Night")].iloc[0]
    day_r = ue_nd[ue_nd["period"].str.startswith("Day")].iloc[0]

    c1, c2 = st.columns(2)
    with c1:
        wf_n = go.Figure(
            go.Waterfall(
                orientation="v",
                measure=["relative", "relative", "relative", "relative", "relative", "relative", "total"],
                x=["Goods GP (22%)", "Delivery fee", "Rider cost", "Packaging", "Var CM", "Fixed store", "Full CM"],
                y=[
                    night_r["gp_goods_per_order"],
                    night_r["delivery_fee_per_order"],
                    -night_r["rider_cost_per_order"],
                    -night_r["packaging_cost_per_order"],
                    0,
                    -night_r["fixed_store_cost_per_order"],
                    0,
                ],
                text=[
                    f"₹{night_r['gp_goods_per_order']:.1f}",
                    f"+₹{night_r['delivery_fee_per_order']:.1f}",
                    f"-₹{night_r['rider_cost_per_order']:.1f}",
                    f"-₹{night_r['packaging_cost_per_order']:.1f}",
                    f"₹{night_r['var_cm_per_order']:.1f}",
                    f"-₹{night_r['fixed_store_cost_per_order']:.1f}",
                    f"₹{night_r['full_cm_per_order']:.2f}",
                ],
                textposition="outside",
                increasing=dict(marker=dict(color=EMERALD)),
                decreasing=dict(marker=dict(color=ROSE)),
                totals=dict(marker=dict(color=INDIGO)),
            )
        )
        # Re-use clean bar-style subtotal by switching measure at Var CM to total
        wf_n.data[0].measure = ["relative", "relative", "relative", "relative", "total", "relative", "total"]
        wf_n.update_layout(title="Night orders (00:00–03:59 IST) — ₹/order", height=370, margin=dict(l=10, r=10, t=40, b=10))
        st.plotly_chart(wf_n, width="stretch", alt="Contribution margin waterfall chart for night orders per order")

    with c2:
        wf_d = go.Figure(
            go.Waterfall(
                orientation="v",
                measure=["relative", "relative", "relative", "relative", "total"],
                x=["Goods GP (22%)", "Delivery fee", "Rider cost", "Packaging", "Full CM"],
                y=[
                    day_r["gp_goods_per_order"],
                    day_r["delivery_fee_per_order"],
                    -day_r["rider_cost_per_order"],
                    -day_r["packaging_cost_per_order"],
                    0,
                ],
                text=[
                    f"₹{day_r['gp_goods_per_order']:.1f}",
                    f"+₹{day_r['delivery_fee_per_order']:.1f}",
                    f"-₹{day_r['rider_cost_per_order']:.1f}",
                    f"-₹{day_r['packaging_cost_per_order']:.1f}",
                    f"₹{day_r['full_cm_per_order']:.2f}",
                ],
                textposition="outside",
                increasing=dict(marker=dict(color=EMERALD)),
                decreasing=dict(marker=dict(color=ROSE)),
                totals=dict(marker=dict(color=EMERALD)),
            )
        )
        wf_d.update_layout(title="Day orders (04:00–23:59 IST) — ₹/order", height=370, margin=dict(l=10, r=10, t=40, b=10))
        st.plotly_chart(wf_d, width="stretch", alt="Contribution margin waterfall chart for day orders per order")

    st.caption(
        f"Refund sensitivity (Night): standard cost_sheet formula = **₹{night_r['full_cm_per_order']:.2f}/order** · "
        f"22% margin loss on refunds = **₹{night_r['full_cm_refund_margin_adj']:.2f}/order** · "
        f"100% cash refund loss = **₹{night_r['full_cm_refund_cash_adj']:.2f}/order**."
    )

    col_a, col_b = st.columns([3, 2])
    with col_a:
        st.subheader("Store × week night contribution margin heatmap (₹/order)")
        hm = load_store_night_heatmap()
        if sel_cities:
            hm = hm[hm["city"].isin(sel_cities)]
        piv = hm.pivot(index="store_id", columns="week_num", values="full_cm_per_order")
        fig_hm = px.imshow(
            piv,
            color_continuous_scale="RdYlGn",
            color_continuous_midpoint=0,
            labels=dict(x="Week", y="Store ID", color="Full CM (₹/ord)"),
            text_auto=".0f",
            aspect="auto",
        )
        fig_hm.update_layout(height=420, margin=dict(l=10, r=10, t=20, b=10))
        st.plotly_chart(fig_hm, width="stretch", alt="Heatmap showing night contribution margin per order across stores and weeks")

    with col_b:
        st.subheader("Night break-even by city")
        be_c = D["ue_be_city"].copy()
        fig_be = go.Figure()
        fig_be.add_trace(go.Bar(name="Actual orders / store-night", x=be_c["city"], y=be_c["orders_per_store_night"], marker_color=INDIGO))
        fig_be.add_trace(go.Bar(name="Break-even (current mix)", x=be_c["city"], y=be_c["be_orders_per_store_night"], marker_color=ROSE))
        fig_be.update_layout(barmode="group", height=420, margin=dict(l=10, r=10, t=20, b=10), legend=dict(orientation="h", y=1.12), yaxis_title="Orders / store-night")
        st.plotly_chart(fig_be, width="stretch", alt="Grouped bar chart comparing actual vs break-even orders per store-night by city")

    st.divider()
    st.subheader("Interactive break-even simulator")
    with st.container(border=True):
        s1, s2, s3, s4, s5 = st.columns(5)
        sim_aov = s1.slider("Night AOV (₹)", 300, 800, 475, 5, key="sim_aov")
        sim_fee = s2.slider("Delivery fee (₹)", 0, 50, 25, 1, key="sim_fee")
        sim_disc = s3.slider("Avg discount (%)", 0.0, 15.0, 2.3, 0.1, key="sim_disc")
        sim_sn_cost = s4.slider("Store cost / night (₹)", 1000, 4000, 2300, 100, key="sim_sn")
        sim_vol = s5.slider("Orders / store-night", 10, 70, 42, 1, key="sim_vol")

        sim_var_cm = 0.22 * sim_aov * (1.0 - sim_disc / 100.0) + sim_fee - 58.0 - 7.0
        sim_be_vol = sim_sn_cost / sim_var_cm if sim_var_cm > 0 else float("inf")
        sim_full_cm_ord = sim_var_cm - sim_sn_cost / sim_vol
        sim_store_night_pnl = sim_full_cm_ord * sim_vol
        sim_ann_per_store = sim_store_night_pnl * 365

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Simulated var CM / order", fmt_inr(sim_var_cm))
        m2.metric("Break-even orders / store-night", f"{sim_be_vol:.1f}" if np.isfinite(sim_be_vol) else "Unreachable")
        m3.metric("Simulated full CM / order", fmt_inr(sim_full_cm_ord))
        m4.metric("Annual P&L / store", fmt_inr(sim_ann_per_store, compact=True))

    st.subheader("All 16 night-enabled stores (ranked)")
    st_df = D["ue_store"].copy()
    if sel_cities:
        st_df = st_df[st_df["city"].isin(sel_cities)]
    st.dataframe(
        st_df[[
            "store_id", "city", "orders", "orders_per_store_night", "aov",
            "var_cm_per_order", "fixed_cost_per_order", "full_cm_per_order",
            "be_orders_per_store_night", "total_full_cm",
        ]],
        width="stretch",
        hide_index=True,
        alt="Store-level night profitability and break-even table",
    )

# ---------------------------------------------------------------------------
# TAB 3: EXPERIMENT READOUT
# ---------------------------------------------------------------------------
elif active_tab == "Experiment readout":
    es = D["exp_summary"]
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        with st.container(border=True):
            st.metric("SRM check (50/50)", f"p = {es['srm']['p_value']:.3f}", delta="PASS" if not es["srm"]["srm_detected"] else "FAIL")
    with c2:
        with st.container(border=True):
            st.metric("8-wk night orders lift", f"+{es['economics']['actual_rel_lift_pct']:.2f}%", delta=f"Need +{es['economics']['breakeven_rel_lift_pct']:.1f}% to BE", delta_color="inverse")
    with c3:
        with st.container(border=True):
            st.metric("Var CM lift / user (ITT)", fmt_inr(es["economics"]["inc_var_cm_per_user"]), delta="-30.96%", delta_color="inverse")
    with c4:
        with st.container(border=True):
            st.metric("Novelty decay slope", f"{es['novelty']['slope_pct_pts_per_week']:.2f} pp/wk", delta=f"p = {es['novelty']['p_value']:.4f}", delta_color="inverse")

    col_l, col_r = st.columns([3, 2])
    with col_l:
        st.subheader("Weekly novelty effect: free-delivery % lift (W9–W16, 95% CI)")
        wk_l = D["exp_weekly"]
        fig_nov = go.Figure()
        fig_nov.add_trace(
            go.Scatter(
                x=list(wk_l["week_label"]) + list(wk_l["week_label"])[::-1],
                y=list(wk_l["rel_ci_high_pct"]) + list(wk_l["rel_ci_low_pct"])[::-1],
                fill="toself",
                fillcolor="rgba(79,70,229,0.14)",
                line=dict(color="rgba(0,0,0,0)"),
                name="95% CI",
            )
        )
        fig_nov.add_trace(
            go.Scatter(
                x=wk_l["week_label"],
                y=wk_l["rel_lift_pct"],
                mode="lines+markers+text",
                text=[f"{v:+.1f}%" for v in wk_l["rel_lift_pct"]],
                textposition="top center",
                line=dict(color=INDIGO, width=3),
                marker=dict(size=8),
                name="Weekly % lift",
            )
        )
        fig_nov.add_hline(y=0, line_color=SLATE, line_dash="solid")
        fig_nov.add_hline(
            y=es["economics"]["breakeven_rel_lift_pct"],
            line_color=ROSE,
            line_dash="dash",
            annotation_text=f"Break-even lift (+{es['economics']['breakeven_rel_lift_pct']:.1f}%)",
        )
        fig_nov.update_layout(height=380, margin=dict(l=10, r=10, t=20, b=10), yaxis_title="Relative lift vs. control (%)", yaxis_range=[-15, 76])
        st.plotly_chart(fig_nov, width="stretch", alt="Line chart with 95 percent confidence band showing weekly free-delivery lift decaying from 36.6 percent in week 9 to minus 0.03 percent in week 16")

    with col_r:
        st.subheader("Heterogeneity by city (8-wk orders % lift)")
        ec = D["exp_city"].copy()
        fig_ec = go.Figure()
        fig_ec.add_trace(
            go.Bar(
                x=ec["city"],
                y=ec["orders_rel_lift_pct"],
                marker_color=[CITY_COLORS[c] for c in ec["city"]],
                text=[f"{v:+.1f}%" for v in ec["orders_rel_lift_pct"]],
                textposition="outside",
            )
        )
        fig_ec.add_hline(y=es["economics"]["breakeven_rel_lift_pct"], line_color=ROSE, line_dash="dash", annotation_text="BE (+66.4%)")
        fig_ec.update_layout(height=380, margin=dict(l=10, r=10, t=20, b=10), yaxis_title="Relative orders/user lift (%)", yaxis_range=[0, 76])
        st.plotly_chart(fig_ec, width="stretch", alt="Bar chart of free-delivery relative lift by city compared to break-even threshold")

    st.subheader("Primary & secondary metrics (ITT + per-order)")
    st.dataframe(D["exp_metrics"], width="stretch", hide_index=True, alt="Full table of experiment metrics with lifts, confidence intervals, and p-values")

    c_bal, c_comp = st.columns(2)
    with c_bal:
        st.subheader("Covariate balance checks")
        st.dataframe(D["exp_balance"], width="stretch", hide_index=True, alt="Experiment covariate balance check table")
    with c_comp:
        st.subheader("Compliance check (delivery fee charged)")
        st.dataframe(D["exp_comp"][["period", "group", "orders", "mean_fee", "pct_zero_fee"]], width="stretch", hide_index=True, alt="Experiment delivery fee compliance check table")

# ---------------------------------------------------------------------------
# TAB 4: HABIT EFFECT & 4-WEEK FORECAST
# ---------------------------------------------------------------------------
elif active_tab == "Habit effect & forecast":
    bs = D["bonus_summary"]
    halo = bs["halo_habit_effect"]
    fc = bs["forecast_4wk"]

    st.subheader("Bonus 1: Does night ordering create a daytime habit (halo effect)?")
    h1, h2 = st.columns(2)
    with h1:
        did_wk = D["halo_did_wk"]
        fig_did = px.line(
            did_wk,
            x="week_num",
            y="orders_per_user",
            color="group",
            color_discrete_map={"Night Adopters (≥1 night order)": INDIGO, "Non-Night Users": SLATE},
            markers=True,
            labels={"week_num": "Week", "orders_per_user": "Day orders / user", "group": "Cohort"},
        )
        fig_did.add_vline(x=8.5, line_dash="dash", line_color=ROSE, annotation_text="Night launch")
        fig_did.update_layout(title="Day orders/user: Night adopters vs. non-night users", height=350, margin=dict(l=10, r=10, t=40, b=10), legend=dict(orientation="h", y=1.12))
        st.plotly_chart(fig_did, width="stretch", alt="Parallel trends line chart of weekly day orders per user for night adopters versus non-night users")

    with h2:
        exp_wk = D["halo_exp_wk"]
        fig_expd = px.line(
            exp_wk,
            x="week_num",
            y="orders_per_user",
            color="experiment_group",
            color_discrete_map={"free_delivery": EMERALD, "control": SLATE},
            markers=True,
            labels={"week_num": "Week", "orders_per_user": "Day orders / user", "experiment_group": "Arm"},
        )
        fig_expd.add_vline(x=8.5, line_dash="dash", line_color=ROSE, annotation_text="Night launch")
        fig_expd.update_layout(title="Causal ITT test: Day orders/user (free_delivery vs. control)", height=350, margin=dict(l=10, r=10, t=40, b=10), legend=dict(orientation="h", y=1.12))
        st.plotly_chart(fig_expd, width="stretch", alt="Line chart comparing weekly day orders per user between free_delivery and control groups")

    c_itt, c_did = st.columns([3, 2])
    with c_itt:
        st.dataframe(D["halo_itt"], width="stretch", hide_index=True, alt="Causal intent-to-treat test table for day orders")
    with c_did:
        st.info(
            f"**Unadjusted DiD:** {halo['unadjusted_did']['did_orders_per_user']:+.4f} day orders/user (`p = {halo['unadjusted_did']['did_p_value']:.3f}`)\n\n"
            f"**Stratum-Matched DiD (city × pre-day orders):** {halo['matched_did']['did_orders_per_user']:+.4f} (`p = {halo['matched_did']['did_p_value']:.3f}`, 95% CI `[{halo['matched_did']['did_ci_low']:+.4f}, {halo['matched_did']['did_ci_high']:+.4f}]`)\n\n"
            "Neither design supports the Growth team's habit hypothesis.",
            title="Habit hypothesis verdict: refuted",
            icon=":material/cancel:",
        )

    st.divider()
    st.subheader(f"Bonus 2: 4-week night demand forecast (W17–W20) — {fc['selected_model']}")
    act_wk = D["fc_act_wk"]
    fc_wk = D["fc_wk"]
    fig_fc = go.Figure()
    fig_fc.add_trace(go.Scatter(x=[f"W{int(w)}" for w in act_wk["week_num"]], y=act_wk["orders"], mode="lines+markers", name="Actual (W9–16)", line=dict(color=SLATE, width=3)))
    x_fc = list(fc_wk["week_label"])
    # 95% PI
    fig_fc.add_trace(go.Scatter(x=x_fc + x_fc[::-1], y=list(fc_wk["hi95"]) + list(fc_wk["lo95"])[::-1], fill="toself", fillcolor="rgba(79,70,229,0.12)", line=dict(color="rgba(0,0,0,0)"), name="95% PI"))
    # 80% PI
    fig_fc.add_trace(go.Scatter(x=x_fc + x_fc[::-1], y=list(fc_wk["hi80"]) + list(fc_wk["lo80"])[::-1], fill="toself", fillcolor="rgba(79,70,229,0.24)", line=dict(color="rgba(0,0,0,0)"), name="80% PI"))
    fig_fc.add_trace(go.Scatter(x=x_fc, y=fc_wk["forecast_orders"], mode="lines+markers", name="Forecast (W17–20)", line=dict(color=INDIGO, width=3, dash="dash")))
    fig_fc.update_layout(height=360, margin=dict(l=10, r=10, t=20, b=10), yaxis_title="Weekly night orders", legend=dict(orientation="h", y=1.12))
    st.plotly_chart(fig_fc, width="stretch", alt="Time-series forecast chart of weekly night orders for weeks 17 to 20 with 80 and 95 percent prediction intervals")

    f1, f2 = st.columns([2, 3])
    with f1:
        st.markdown("**Holdout backtest (W15–W16)**")
        st.dataframe(D["fc_bt"], width="stretch", hide_index=True, alt="Backtest error metrics comparing forecast models on weeks 15 and 16")
    with f2:
        st.markdown("**Status-quo W17–W20 projection (₹)**")
        st.dataframe(fc_wk[["week_label", "forecast_orders", "lo95", "hi95", "proj_var_cm", "fixed_cost", "proj_full_cm"]], width="stretch", hide_index=True, alt="Four-week forecast orders and projected financial impact")

# ---------------------------------------------------------------------------
# TAB 5: DATA QUALITY & 12 QUESTIONS
# ---------------------------------------------------------------------------
elif active_tab == "Data quality & 12 Qs":
    dq = D["dq_summary"]
    rc = dq["row_counts"]
    d1, d2, d3, d4 = st.columns(4)
    d1.metric("Raw `orders.csv`", f"{rc['raw_orders']:,}")
    d2.metric("Duplicates removed (Q10)", f"{rc['duplicates_removed_total']:,}", delta="2,569 hidden cross-format", delta_color="off")
    d3.metric("Raw UTC rows (Q11)", f"{dq['utc_and_shifts']['raw_utc_rows']:,}", delta=f"{dq['utc_and_shifts']['raw_utc_pct']}% of raw", delta_color="off")
    d4.metric("Cleaned delivered (Q1)", f"{rc['cleaned_delivered_all_16_weeks']:,}")

    st.subheader("Data quality audit table (M1)")
    st.dataframe(D["dq_table"], width="stretch", hide_index=True, alt="Data quality audit table detailing every detected issue, fix, and row counts")

    st.divider()
    st.subheader("The 12 business questions (M3 — SQL ↔ Pandas verified)")
    search = st.text_input("Search questions or answers", placeholder="e.g., refund, UTC, repeat, Hyderabad...", key="q12_search")
    q12 = D["q12"].copy()
    if search:
        mask = (
            q12["Question"].str.contains(search, case=False, na=False)
            | q12["Exact_Answer"].str.contains(search, case=False, na=False)
            | q12["Q#"].str.contains(search, case=False, na=False)
        )
        q12 = q12[mask]
    st.dataframe(q12[["Q#", "Question", "Exact_Answer"]], width="stretch", hide_index=True, alt="Searchable table of all 12 business question answers")

    selected_q = st.selectbox("Inspect reproducible SQL query", options=list(D["q12"]["Q#"]), key="q_sql_pick")
    q_row = D["q12"][D["q12"]["Q#"] == selected_q].iloc[0]
    st.code(q_row["SQL_Query"], language="sql")

# ---------------------------------------------------------------------------
# TAB 6: ASK THE DATA (BONUS 3)
# ---------------------------------------------------------------------------
elif active_tab == "Ask the data":
    st.subheader("Ask the data — natural-language SQL explorer")
    mode_lbl = "LLM + read-only DuckDB" if os.getenv("OPENAI_API_KEY") else "Deterministic NL→SQL + DuckDB (zero API key required)"
    st.caption(f"Active engine: **{mode_lbl}**. All queries execute strictly read-only against `zippto.duckdb`.")

    if "chat_history" not in st.session_state:
        st.session_state["chat_history"] = []

    st.markdown("**Quick prompts:**")
    quick_qs = [
        "Which city has the worst night margin?",
        "Show weekly experiment novelty lift",
        "Rank all 16 night stores by profitability",
        "Compare night vs day refund rates by city",
        "Show duplicate and UTC data quality counts",
        "What is night repeat rate by city?",
    ]
    chip_cols = st.columns(3)
    queued_prompt = None
    for idx, qq in enumerate(quick_qs):
        if chip_cols[idx % 3].button(qq, key=f"chip_{idx}", width="stretch"):
            queued_prompt = qq

    for msg in st.session_state["chat_history"]:
        with st.chat_message(msg["role"]):
            st.markdown(msg["text"])
            if msg.get("df") is not None and len(msg["df"]) > 0:
                st.dataframe(msg["df"], width="stretch", hide_index=True, alt="Query result table")
            if msg.get("sql"):
                with st.expander(f"View SQL ({msg.get('engine', 'DuckDB')})"):
                    st.code(msg["sql"], language="sql")

    user_prompt = st.chat_input("Ask a question about Zippto Night Owl (e.g., 'on-time % in Bengaluru')")
    prompt = queued_prompt or user_prompt

    if prompt:
        st.session_state["chat_history"].append({"role": "user", "text": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)
        with st.chat_message("assistant"):
            res = answer_question(prompt, DB_PATH)
            if res["error"]:
                st.error(res["error"])
            else:
                st.markdown(res["explanation"])
                if len(res["df"]) > 0:
                    st.dataframe(res["df"], width="stretch", hide_index=True, alt="Query result table")
            with st.expander(f"View SQL ({res['engine']})"):
                st.code(res["sql"], language="sql")
        st.session_state["chat_history"].append(
            {
                "role": "assistant",
                "text": res["error"] if res["error"] else res["explanation"],
                "df": res["df"],
                "sql": res["sql"],
                "engine": res["engine"],
            }
        )
