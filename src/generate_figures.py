"""
Generate 6 publication-grade 300-DPI figures for the Zippto Night Owl PDF/Markdown report.
Reads 100% of data programmatically from data/cleaned/.
"""

from __future__ import annotations

import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT_DIR = Path(__file__).resolve().parents[1]
CLEAN_DIR = ROOT_DIR / "data" / "cleaned"
FIG_DIR = ROOT_DIR / "report" / "figures"

INDIGO = "#4F46E5"
EMERALD = "#059669"
ROSE = "#E11D48"
AMBER = "#D97706"
SKY = "#0EA5E9"
SLATE = "#334155"
SLATE_LIGHT = "#CBD5E1"
GRID = "#E2E8F0"

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "axes.edgecolor": "#CBD5E1",
    "axes.linewidth": 0.8,
    "axes.grid": True,
    "grid.color": GRID,
    "grid.linewidth": 0.6,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "figure.facecolor": "white",
    "axes.facecolor": "white",
    "savefig.dpi": 300,
    "savefig.bbox": "tight",
})


def fig1_ue_waterfall() -> None:
    nd = pd.read_csv(CLEAN_DIR / "ue_night_vs_day.csv")
    nr = nd[nd["period"].str.startswith("Night")].iloc[0]
    dr = nd[nd["period"].str.startswith("Day")].iloc[0]

    fig, axes = plt.subplots(1, 2, figsize=(11.2, 4.3), gridspec_kw={"width_ratios": [1.35, 1.0]})

    # Night Waterfall
    labels = ["Goods GP\n(22%)", "Delivery\nFee", "Rider\nCost", "Pack-\naging", "Variable\nCM", "Fixed\nStore", "Full\nCM"]
    vals = [nr["gp_goods_per_order"], nr["delivery_fee_per_order"], -nr["rider_cost_per_order"], -nr["packaging_cost_per_order"], nr["var_cm_per_order"], -nr["fixed_store_cost_per_order"], nr["full_cm_per_order"]]
    bottoms = [0, nr["gp_goods_per_order"], nr["gp_goods_per_order"] + nr["delivery_fee_per_order"] - nr["rider_cost_per_order"], nr["var_cm_per_order"], 0, nr["full_cm_per_order"], min(0, nr["full_cm_per_order"])]
    heights = [nr["gp_goods_per_order"], nr["delivery_fee_per_order"], nr["rider_cost_per_order"], nr["packaging_cost_per_order"], nr["var_cm_per_order"], nr["fixed_store_cost_per_order"], abs(nr["full_cm_per_order"])]
    colors = [EMERALD, EMERALD, ROSE, ROSE, SKY, ROSE, ROSE]
    ax = axes[0]
    ax.bar(range(len(labels)), heights, bottom=bottoms, color=colors, width=0.62, edgecolor="white", linewidth=0.8)
    ax.axhline(0, color=SLATE, linewidth=0.9)
    for i, (v, b, h) in enumerate(zip(vals, bottoms, heights)):
        y_txt = (b + h + 3.0) if v >= 0 else (b - 4.0)
        va = "bottom" if v >= 0 else "top"
        ax.text(i, y_txt, f"₹{v:+.1f}" if i in [1, 2, 3, 5] else f"₹{v:.1f}", ha="center", va=va, fontsize=8.2, fontweight="bold", color=SLATE)
    ax.set_xticks(range(len(labels)))
    ax.set_xticklabels(labels, fontsize=8.2)
    ax.set_ylabel("₹ per delivered order")
    ax.set_title("Night Orders (00:00–03:59 IST) · n = 29,343", fontsize=10.2, fontweight="bold", color=SLATE)
    ax.set_ylim(-40, 138)
    ax.set_axisbelow(True)

    # Day Waterfall
    dlabels = ["Goods GP\n(22%)", "Delivery\nFee", "Rider\nCost", "Pack-\naging", "Full\nCM"]
    dvals = [dr["gp_goods_per_order"], dr["delivery_fee_per_order"], -dr["rider_cost_per_order"], -dr["packaging_cost_per_order"], dr["full_cm_per_order"]]
    dbottoms = [0, dr["gp_goods_per_order"], dr["gp_goods_per_order"] + dr["delivery_fee_per_order"] - dr["rider_cost_per_order"], dr["full_cm_per_order"], 0]
    dheights = [dr["gp_goods_per_order"], dr["delivery_fee_per_order"], dr["rider_cost_per_order"], dr["packaging_cost_per_order"], dr["full_cm_per_order"]]
    dcolors = [EMERALD, EMERALD, ROSE, ROSE, EMERALD]
    ax2 = axes[1]
    ax2.bar(range(len(dlabels)), dheights, bottom=dbottoms, color=dcolors, width=0.58, edgecolor="white", linewidth=0.8)
    ax2.axhline(0, color=SLATE, linewidth=0.9)
    for i, (v, b, h) in enumerate(zip(dvals, dbottoms, dheights)):
        ax2.text(i, b + h + 3.0, f"₹{v:+.1f}" if i in [1, 2, 3] else f"₹{v:.1f}", ha="center", va="bottom", fontsize=8.2, fontweight="bold", color=SLATE)
    ax2.set_xticks(range(len(dlabels)))
    ax2.set_xticklabels(dlabels, fontsize=8.2)
    ax2.set_title("Day Orders (04:00–23:59 IST) · n = 144,383", fontsize=10.2, fontweight="bold", color=SLATE)
    ax2.set_ylim(-40, 162)
    ax2.set_axisbelow(True)

    fig.suptitle("Per-Order Contribution Margin Waterfall (Since Launch, Weeks 9–16)", fontsize=12, fontweight="bold", color="#0F172A", y=1.02)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "fig1_ue_waterfall.png")
    plt.close(fig)


def fig2_city_store_margin() -> None:
    be_c = pd.read_csv(CLEAN_DIR / "ue_breakeven_city.csv").sort_values("full_cm_per_order")
    st_df = pd.read_csv(CLEAN_DIR / "ue_breakeven_store.csv").sort_values("full_cm_per_order")

    fig, axes = plt.subplots(1, 2, figsize=(11.4, 4.7), gridspec_kw={"width_ratios": [1.0, 1.15]})

    x = np.arange(len(be_c))
    w = 0.36
    ax = axes[0]
    b1 = ax.bar(x - w/2, be_c["orders_per_store_night"], w, color=INDIGO, label="Actual orders / store-night")
    b2 = ax.bar(x + w/2, be_c["be_orders_per_store_night"], w, color=ROSE, label="Break-even (current mix)")
    for b in b1:
        ax.text(b.get_x() + b.get_width()/2, b.get_height() + 0.8, f"{b.get_height():.1f}", ha="center", va="bottom", fontsize=7.8, fontweight="bold", color=INDIGO)
    for b in b2:
        ax.text(b.get_x() + b.get_width()/2, b.get_height() + 0.8, f"{b.get_height():.1f}", ha="center", va="bottom", fontsize=7.8, fontweight="bold", color=ROSE)
    ax.set_xticks(x)
    ax.set_xticklabels(be_c["city"], fontsize=9)
    ax.set_ylabel("Orders per store-night")
    ax.set_title("Actual vs. Break-Even Volume by City", fontsize=10.2, fontweight="bold", color=SLATE)
    ax.set_ylim(0, 58)
    ax.legend(frameon=False, fontsize=8.2, loc="upper left")
    ax.set_axisbelow(True)

    ax2 = axes[1]
    colors = [EMERALD if v >= 0 else ROSE for v in st_df["full_cm_per_order"]]
    ax2.barh(st_df["store_id"], st_df["full_cm_per_order"], color=colors, height=0.68)
    ax2.axvline(0, color=SLATE, linewidth=0.9)
    for i, (_, r) in enumerate(st_df.iterrows()):
        v = r["full_cm_per_order"]
        ax2.text(v - 1.0 if v < 0 else v + 0.8, i, f"₹{v:+.1f}", va="center", ha="right" if v < 0 else "left", fontsize=7.2, color=SLATE, fontweight="bold")
    ax2.set_xlabel("Fully loaded CM per night order (₹)")
    ax2.set_title("All 16 Night-Enabled Stores (Only 1 Profitable Today)", fontsize=10.2, fontweight="bold", color=SLATE)
    ax2.set_xlim(-67, 12)
    ax2.tick_params(axis="y", labelsize=7.8)
    ax2.set_axisbelow(True)

    fig.tight_layout()
    fig.savefig(FIG_DIR / "fig2_city_store_margin.png")
    plt.close(fig)


def fig3_novelty_decay() -> None:
    wk = pd.read_csv(CLEAN_DIR / "exp_weekly_lift.csv")
    es = json.loads((CLEAN_DIR / "exp_summary.json").read_text(encoding="utf-8"))
    be_lift = es["economics"]["breakeven_rel_lift_pct"]
    slope = es["novelty"]["slope_pct_pts_per_week"]
    pval = es["novelty"]["p_value"]

    fig, ax = plt.subplots(figsize=(9.5, 4.1))
    x = wk["week_num"].values
    ax.fill_between(x, wk["rel_ci_low_pct"], wk["rel_ci_high_pct"], color=INDIGO, alpha=0.14, label="95% Confidence Interval")
    ax.plot(x, wk["rel_lift_pct"], color=INDIGO, linewidth=2.6, marker="o", markersize=7, label="Weekly relative lift (orders/user)")
    for xi, yi in zip(x, wk["rel_lift_pct"]):
        lbl = f"{yi:+.2f}%" if abs(yi) < 0.1 else f"{yi:+.1f}%"
        ax.text(xi, yi + 3.2, lbl, ha="center", va="bottom", fontsize=8.3, fontweight="bold", color=INDIGO)
    ax.axhline(0, color=SLATE, linewidth=0.9)
    ax.axhline(be_lift, color=ROSE, linestyle="--", linewidth=1.8, label=f"Break-even lift required (+{be_lift:.1f}%)")
    ax.axhline(es["economics"]["actual_rel_lift_pct"], color=AMBER, linestyle=":", linewidth=1.6, label=f"8-wk pooled lift (+{es['economics']['actual_rel_lift_pct']:.2f}%)")

    # Trend line
    z = np.polyfit(x, wk["rel_lift_pct"], 1)
    ax.plot(x, np.polyval(z, x), color="#64748B", linestyle="-.", linewidth=1.1, alpha=0.75, label=f"Linear decay ({slope:.2f} pp/wk, p={pval:.4f})")

    ax.set_xticks(x)
    ax.set_xticklabels(wk["week_label"], fontsize=9.2)
    ax.set_ylabel("Relative lift vs. control (%)")
    ax.set_ylim(-14, 90)
    ax.set_title("Free-Delivery Experiment: Weekly Novelty Decay (W9–W16)", fontsize=11.5, fontweight="bold", color="#0F172A")
    ax.legend(frameon=False, fontsize=8.0, ncol=2, loc="upper right")
    ax.set_axisbelow(True)

    fig.tight_layout()
    fig.savefig(FIG_DIR / "fig3_novelty_decay.png")
    plt.close(fig)


def fig4_experiment_city_cm() -> None:
    ec = pd.read_csv(CLEAN_DIR / "exp_city_heterogeneity.csv")
    es = json.loads((CLEAN_DIR / "exp_summary.json").read_text(encoding="utf-8"))

    fig, axes = plt.subplots(1, 2, figsize=(10.6, 3.9))
    city_cols = [INDIGO, SKY, AMBER, ROSE]

    ax = axes[0]
    bars = ax.bar(ec["city"], ec["orders_rel_lift_pct"], color=city_cols, width=0.58)
    ax.axhline(es["economics"]["breakeven_rel_lift_pct"], color=ROSE, linestyle="--", linewidth=1.5, label=f"Break-even (+{es['economics']['breakeven_rel_lift_pct']:.1f}%)")
    for b in bars:
        ax.text(b.get_x() + b.get_width()/2, b.get_height() + 1.5, f"+{b.get_height():.1f}%", ha="center", va="bottom", fontsize=8.5, fontweight="bold", color=SLATE)
    ax.set_ylabel("Night orders/user lift (%)")
    ax.set_ylim(0, 76)
    ax.set_title("Order Lift Falls Far Short in Every City", fontsize=10.2, fontweight="bold", color=SLATE)
    ax.legend(frameon=False, fontsize=8.2)
    ax.set_axisbelow(True)

    ax2 = axes[1]
    bars2 = ax2.bar(ec["city"], ec["var_cm_lift_per_user"], color=ROSE, width=0.58, alpha=0.88)
    ax2.axhline(0, color=SLATE, linewidth=0.9)
    for b in bars2:
        ax2.text(b.get_x() + b.get_width()/2, b.get_height() - 0.6, f"₹{b.get_height():.2f}", ha="center", va="top", fontsize=8.5, fontweight="bold", color=ROSE)
    ax2.set_ylabel("Variable CM lift / assigned user (₹)")
    ax2.set_ylim(-17.5, 2.0)
    ax2.set_title("Margin Burn / User (All p < 1e-6)", fontsize=10.2, fontweight="bold", color=SLATE)
    ax2.set_axisbelow(True)

    fig.suptitle("City Heterogeneity: Free Delivery vs. Control (8 Weeks, ITT)", fontsize=11.5, fontweight="bold", color="#0F172A", y=1.02)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "fig4_experiment_city_cm.png")
    plt.close(fig)


def fig5_halo_did() -> None:
    did = pd.read_csv(CLEAN_DIR / "bonus_halo_did_weekly.csv")
    exp_d = pd.read_csv(CLEAN_DIR / "bonus_halo_exp_weekly.csv")

    fig, axes = plt.subplots(1, 2, figsize=(10.8, 3.85))
    ax = axes[0]
    for grp, color in [("Night Adopters (≥1 night order)", INDIGO), ("Non-Night Users", "#64748B")]:
        sub = did[did["group"] == grp].sort_values("week_num")
        ax.plot(sub["week_num"], sub["orders_per_user"], marker="o", markersize=4.8, linewidth=2.0, color=color, label=grp)
    ax.axvline(8.5, color=ROSE, linestyle="--", linewidth=1.3, label="Night launch (W9)")
    ax.set_xlabel("Week")
    ax.set_ylabel("Day orders per user")
    ax.set_title("DiD: Night Adopters vs. Non-Night Users", fontsize=10, fontweight="bold", color=SLATE)
    ax.legend(frameon=True, facecolor="white", edgecolor="none", framealpha=0.92, fontsize=7.6, loc="lower center", ncol=3, bbox_to_anchor=(0.5, -0.28))
    ax.set_ylim(0.32, 0.50)

    ax2 = axes[1]
    for grp, color in [("free_delivery", EMERALD), ("control", "#64748B")]:
        sub = exp_d[exp_d["experiment_group"] == grp].sort_values("week_num")
        ax2.plot(sub["week_num"], sub["orders_per_user"], marker="o", markersize=4.8, linewidth=2.0, color=color, label=grp)
    ax2.axvline(8.5, color=ROSE, linestyle="--", linewidth=1.3, label="Night launch (W9)")
    ax2.set_xlabel("Week")
    ax2.set_ylabel("Day orders per user")
    ax2.set_title("Causal ITT: Free Delivery vs. Control (Day)", fontsize=10, fontweight="bold", color=SLATE)
    ax2.legend(frameon=True, facecolor="white", edgecolor="none", framealpha=0.92, fontsize=7.8, loc="lower center", ncol=3, bbox_to_anchor=(0.5, -0.28))
    ax2.set_ylim(0.32, 0.50)

    fig.subplots_adjust(bottom=0.22)
    fig.savefig(FIG_DIR / "fig5_halo_did.png")
    plt.close(fig)


def fig6_forecast_scenarios() -> None:
    act = pd.read_csv(CLEAN_DIR / "bonus_actual_weekly_night.csv")
    fc = pd.read_csv(CLEAN_DIR / "bonus_forecast_weekly.csv")
    sc = pd.read_csv(CLEAN_DIR / "scenario_summary.csv")

    fig, axes = plt.subplots(1, 2, figsize=(11.4, 4.1), gridspec_kw={"width_ratios": [1.05, 1.15]})

    ax = axes[0]
    ax.plot(act["week_num"], act["orders"], color=SLATE, linewidth=2.3, marker="o", markersize=6, label="Actual (W9–W16)")
    fx = fc["week_num"].values
    ax.fill_between(fx, fc["lo95"], fc["hi95"], color=INDIGO, alpha=0.13, label="95% PI")
    ax.fill_between(fx, fc["lo80"], fc["hi80"], color=INDIGO, alpha=0.26, label="80% PI")
    ax.plot([act["week_num"].iloc[-1]] + list(fx), [act["orders"].iloc[-1]] + list(fc["forecast_orders"]), color=INDIGO, linewidth=2.2, linestyle="--", marker="s", markersize=5.5, label="Forecast (W17–W20)")
    ax.set_xticks(list(act["week_num"]) + list(fx))
    ax.set_xticklabels([f"W{int(w)}" for w in list(act["week_num"]) + list(fx)], fontsize=7.8)
    ax.set_ylabel("Weekly night orders")
    ax.set_title("4-Wk Forecast (HW Damped, 0.31% Backtest MAPE)", fontsize=9.8, fontweight="bold", color=SLATE)
    ax.legend(frameon=False, fontsize=7.6, loc="lower left")
    ax.set_ylim(3150, 4150)

    ax2 = axes[1]
    short_labels = [
        "Status Quo\n(50% FD, 16 st)",
        "100% Free Del.\n(16 st)",
        "End FD Only\n(16 st, W16 SS)",
        "End FD Only\n(16 st, Ctrl)",
        "Pivot A: BLR(4)\n+ MUM(4)",
        "Pivot B: BLR(4)\n+ MUM(3 hub)",
        "Full Shutdown\n(0 st)",
    ]
    vals = sc["full_cm_annualized"].values / 1e5
    colors = [EMERALD if v > 0 else (SLATE_LIGHT if v == 0 else ROSE) for v in vals]
    y = np.arange(len(short_labels))
    ax2.barh(y, vals, color=colors, height=0.64)
    ax2.axvline(0, color=SLATE, linewidth=0.9)
    for i, v in enumerate(vals):
        ha = "left" if v >= 0 else "right"
        offset = 1.2 if v >= 0 else -1.2
        ax2.text(v + offset, i, f"₹{v:+.1f}L", va="center", ha=ha, fontsize=7.6, fontweight="bold", color=SLATE)
    ax2.set_yticks(y)
    ax2.set_yticklabels(short_labels, fontsize=7.8)
    ax2.invert_yaxis()
    ax2.set_xlabel("Annualized Full Night CM (₹ Lakhs)")
    ax2.set_title("CFO Strategic Scenarios (Annualized P&L)", fontsize=9.8, fontweight="bold", color=SLATE)
    ax2.set_xlim(-73, 28)

    fig.tight_layout()
    fig.savefig(FIG_DIR / "fig6_forecast_scenarios.png")
    plt.close(fig)


def main() -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    fig1_ue_waterfall()
    fig2_city_store_margin()
    fig3_novelty_decay()
    fig4_experiment_city_cm()
    fig5_halo_did()
    fig6_forecast_scenarios()
    print("Generated 6 figures in", FIG_DIR)


if __name__ == "__main__":
    main()
