# Zippto Night Owl — Complete Analytics Report

> **Question:** *Are late-night (00:00–04:00 IST) orders making or losing money, and should Zippto continue, pivot, or shut down the program?*
>
> **Verdict:** **PIVOT** — End `free_delivery` immediately (W16 lift = **-0.03%**, p = 0.994), keep **Bengaluru (4 stores)** and **Mumbai (4→3 stores)** at the ₹25 fee, and **pause Gurugram & Hyderabad (8 stores)**. Projected annualized P&L swing: **-₹41.05 L → ₹8.13 L to ₹14.71 L/yr**.

---

## M6. 1-Page CFO Executive Memo

- **TO:** Chief Financial Officer, Zippto | **FROM:** Principal Data Analyst | **DATE:** 26 Nov 2026
- **Current Reality:** Night Owl loses **-₹6.32 L** over 8 weeks (**-₹41.05 L/yr**), or **-₹21.52/order** (vs. **+₹97.17** day).
- **Evidence 1 (Fixed Cost Drag):** Variable CM is healthy (**+₹48.71/order**), but ₹20.61L fixed store cost (**₹70.23/order**) sinks 15 of 16 night stores. Only **SBEN01 (+₹0.25/ord)** is profitable today. **Gurugram + Hyderabad = 83.8% of total losses**.
- **Evidence 2 (Novelty Trap):** Free delivery delivers **+14.85%** pooled lift vs. **+66.4%** needed to break even. Weekly lift decayed at **-4.26 pp/wk (p=0.0022)** to **-0.03% in W16**. Variable CM burned: **-₹12.48/user** (−30.96%, p=5.5e-48).
- **Evidence 3 (No Habit Halo):** Causal ITT on day orders is null (**+0.95%, p=0.275**); matched DiD is **-0.0323 orders/user (p=0.256)**; combined Night+Day variable CM/user is **−₹7.47 (p=0.020)**.

| Strategic Scenario | Stores | 8-Wk Orders | 8-Wk Full CM | Annualized CM | CM / Order |
|---|---:|---:|---:|---:|---:|
| 1. Status Quo (50% Free Delivery, 16 stores) | 16 | 29,343 | -₹6.32 L | -₹41.05 L | -₹21.52 |
| 2. Full Free Delivery Rollout (100%, 16 stores) | 16 | 31,361 | -₹8.92 L | -₹58.01 L | -₹28.46 |
| 3. End Free Delivery Only (₹25 fee, 16 stores, W16 SS) | 16 | 28,304 | -₹3.07 L | -₹19.94 L | -₹10.84 |
| 4. End Free Delivery Only (₹25 fee, 16 stores, Control-base) | 16 | 27,309 | -₹3.68 L | -₹23.92 L | -₹13.48 |
| 5. Pivot A: ₹25 fee | Keep BLR(4)+MUM(4), Pause GUR+HYD | 8 | 18,672 | ₹1.25 L | ₹8.13 L | ₹6.69 |
| 6. Pivot B: ₹25 fee | BLR(4)+MUM(3 hub, 95% retention) | 7 | 18,228 | ₹2.26 L | ₹14.71 L | ₹12.41 |
| 7. Full Shutdown (0 night stores) | 0 | 0 | ₹0.00 | ₹0.00 | — |

---

## M1. Data Quality Audit

See full standalone log in [phase1_dq_audit.md](phase1_dq_audit.md). Waterfall: **340,249** raw → **-3,702** duplicate `order_id`s (1,133 exact + 2,569 hidden cross-format, 0 conflicts) → **-900** unique test orders → **-10,005** unique refunds (linked via `base_order_id`, 0 orphans, 123 refund dups dropped) → **-8,661** unique cancelled → **316,981** cleaned delivered orders.

| Issue | Raw Rows Affected | Before | After | Fix Applied |
|---|---:|---:|---:|---|
| 1a. Exact Duplicate Rows (all 15 raw cols) | 1,133 | 340,249 | 339,116 | Subset of canonical order_id deduplication (removed) |
| 1b. Hidden Cross-Format Duplicate order_ids | 2,569 | 339,116 | 336,547 | Removed after verifying 0 canonical attribute conflicts across all 3,702 pairs |
| 2. Mixed UTC vs. IST Timestamps | 102,224 | 340,249 | 340,249 | Converted UTC to IST (UTC+05:30); verified 0 orders in 04:00-05:59 IST post-conversion |
| 3. City Spelling / Casing / Whitespace Variants | 102,359 | 340,249 | 340,249 | strip().lower() + explicit CITY_MAP; 0 unmapped; 100% match vs stores/customers/riders |
| 4. Synthetic Test Orders (is_test == True) | 917 | 336,547 | 335,647 | Excluded 900 unique test order_ids (17 already removed as dups) |
| 5. Refund Rows (negative GMV, status='REFUNDED') | 10,128 | 335,647 | 325,642 | Separated 10,005 unique refunds (123 dups removed) into refunds_clean; linked by base_order_id |
| 6. Cancelled Orders (status='CANCELLED') | 8,793 | 325,642 | 316,981 | Excluded 8,661 unique non-test cancelled orders (132 dups/test already removed) |
| 7. Missing Values & Numeric/Promo Outliers | 0 | 316,981 | 316,981 | None needed on cleaned delivered orders (all assertions passed) |

## M2. Unit Economics Build-Up

![Night vs Day Waterfall](figures/fig1_ue_waterfall.png)

![City & Store Margin](figures/fig2_city_store_margin.png)

| City | Night Orders | Ord/SN | BE Ord/SN | AOV | BE AOV | Var CM/Ord | Fixed/Ord | Full CM/Ord | Total Full CM |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Hyderabad | 5,061 | 22.6 | 46.3 | ₹478.21 | ₹720.84 | ₹49.65 | ₹101.80 | -₹52.14 | -₹263,896.17 |
| Gurugram | 5,239 | 23.4 | 48.2 | ₹471.39 | ₹707.10 | ₹47.68 | ₹98.34 | -₹50.65 | -₹265,379.95 |
| Mumbai | 8,973 | 40.1 | 47.9 | ₹472.94 | ₹516.70 | ₹48.01 | ₹57.42 | -₹9.41 | -₹84,421.58 |
| Bengaluru | 10,070 | 45.0 | 46.6 | ₹477.32 | ₹485.55 | ₹49.39 | ₹51.16 | -₹1.77 | -₹17,815.72 |

**Refund-adjusted sensitivity (Night):** Standard = **-₹21.52/order** · 22% margin loss on refunds = **-₹24.36/order** · 100% cash loss on refunds = **-₹34.44/order**.

## M3. The 12 Business Questions (SQL ↔ Pandas Verified)

All queries live in [`sql/12_questions.sql`](../sql/12_questions.sql) and are verified by [`src/verify_12_questions.py`](../src/verify_12_questions.py).

| Q# | Question | Exact Answer |
|---|---|---|
| Q1 | Delivered orders after cleaning (all 16 weeks) | 316,981 orders |
| Q2 | Net GMV (GMV minus refunds) by city since launch, ranked | #1 Bengaluru: ₹32,123,771.74 | #2 Mumbai: ₹29,164,027.49 | #3 Gurugram: ₹17,017,372.66 | #4 Hyderabad: ₹16,815,852.52 |
| Q3 | Share of orders since launch that are night orders (%) | 16.89% (29,343 / 173,726) |
| Q4 | Average order value (GMV) of night and day orders since launch | Night: ₹475.08 | Day: ₹575.30 |
| Q5 | On-time % (delivered <= promised minutes) since launch | Night: 80.31% | Day: 66.58% |
| Q6 | Contribution margin per order since launch (incl. 0-order store-nights) | Night: ₹-21.52 (var: ₹48.71, fixed: -₹70.23) | Day: ₹97.17 |
| Q7 | City with the most negative contribution margin per night order | Hyderabad (₹-52.14/night order; total ₹-263,896.17) |
| Q8 | Night repeat rate (% of night customers with >=2 night orders) | 85.72% (7,687 / 8,968) |
| Q9 | Refund rate (refunded GMV as % of GMV) since launch | Night: 2.72% | Day: 1.81% |
| Q10 | Number of duplicate order rows removed | 3,702 (1,133 exact raw + 2,569 hidden cross-format) |
| Q11 | Number of raw rows with timestamps stamped in UTC | 102,224 (30.04% of raw rows) |
| Q12 | Experiment: night orders/assigned user (free_delivery vs control) & % lift | free_delivery: 0.7467 | control: 0.6501 | Lift: +14.85% |

## M4. Experiment Readout (`free_delivery` vs. `control`)

- **SRM Check:** `free_delivery` = 21,098 (50.23%), `control` = 20,902, χ² = 0.9147, p = 0.3389 (PASS).
- **Compliance:** 100% perfect (`free_delivery` = ₹0 on all 15,754 night orders; `control` = ₹25 on all 13,589 night orders; all day orders = ₹15).
- **City Balance:** χ² = 2.4062, p = 0.4925 (PASS).
- **SUTVA Diagnostic:** 100% of night riders serve both arms, though store-night volume shows zero correlation with delivery time (`r = 0.0046`, `p = 0.8909`) or on-time SLA (`r = 0.0036`, `p = 0.9144`).

![Novelty Decay](figures/fig3_novelty_decay.png)

![City Heterogeneity](figures/fig4_experiment_city_cm.png)

| Week | FD Orders | Ctrl Orders | FD / User | Ctrl / User | Rel. Lift % | 95% CI % | p-value | Var CM Lift / User |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| W9 | 2,287 | 1,659 | 0.1084 | 0.0794 | +36.57% | [+28.0%, +45.1%] | 0.0000 | -₹0.77 |
| W10 | 2,117 | 1,649 | 0.1003 | 0.0789 | +27.19% | [+18.9%, +35.5%] | 0.0000 | -₹1.18 |
| W11 | 2,012 | 1,779 | 0.0954 | 0.0851 | +12.05% | [+4.3%, +19.8%] | 0.0023 | -₹1.76 |
| W12 | 1,908 | 1,652 | 0.0904 | 0.0790 | +14.42% | [+6.5%, +22.4%] | 0.0004 | -₹1.50 |
| W13 | 1,863 | 1,675 | 0.0883 | 0.0801 | +10.19% | [+2.3%, +18.1%] | 0.0112 | -₹1.65 |
| W14 | 1,934 | 1,703 | 0.0917 | 0.0815 | +12.51% | [+4.7%, +20.3%] | 0.0017 | -₹1.63 |
| W15 | 1,856 | 1,711 | 0.0880 | 0.0819 | +7.47% | [-0.4%, +15.3%] | 0.0620 | -₹1.83 |
| W16 | 1,777 | 1,761 | 0.0842 | 0.0843 | -0.03% | [-7.5%, +7.4%] | 0.9940 | -₹2.17 |

## Bonus 1. Halo / Habit Effect

![Halo DiD](figures/fig5_halo_did.png)

- **Causal ITT (day orders/user):** `3.4539` vs `3.4213` (**+0.95%, p = 0.275** — null).
- **Unadjusted DiD:** `-0.0530` (`p = 0.089`).
- **Stratum-Matched DiD (city × pre-day orders):** `-0.0323` (95% CI `[-0.0879, +0.0234]`, `p = 0.256`).

## Bonus 2. 4-Week Night Demand Forecast (W17–W20)

![Forecast and Scenarios](figures/fig6_forecast_scenarios.png)

- **Selected Model:** `Holt-Winters (Damped + DOW)` (W15–W16 holdout weekly MAPE = **0.31%**, daily MAPE = **3.12%**).
- **4-Week Projection (Status Quo):** **14,158 orders** (95% PI: `13,673–14,641`), full night CM = **-₹3.41 L**.

## Bonus 3. 'Ask the Data' Natural Language SQL Chat

Integrated directly into [`dashboard/app.py`](../dashboard/app.py) via [`dashboard/ask_the_data.py`](../dashboard/ask_the_data.py). Uses strictly read-only DuckDB queries, supports an optional `OPENAI_API_KEY`, and includes a deterministic NL→SQL fallback so it works out-of-the-box with zero API key.

## M7. AI Judgment Log (Genuine Catches & Corrections)

1. **Refund ratio bucket overlap bug:** Initial `np.isclose(ratio, 1.0, atol=1e-2)` vs `ratio < 0.99` double-counted 52 refund rows near 99% (`160 + 9,897 = 10,057` vs `10,005`). Fixed to `>= 0.99` / `< 0.99` + exact sum assertion (`108 + 9,897 = 10,005`).
2. **Hidden cross-format duplicates (2,569 rows):** Caught by comparing `order_id` duplicates (3,702) against exact raw duplicates (1,133) and verifying 0 canonical attribute conflicts post-standardization.
3. **Max-date night-count trap (56 vs 57 nights):** Raw `orders.csv` max IST timestamp is `2026-11-23 05:03:47` (a refund row). Anchoring the store-night spine to `orders_delivered` (`2026-11-22 23:59:33`) avoided overstating fixed store cost by ₹36,800.
4. **City vs. total forecast model mismatch:** City forecasts initially used OLS linear trend (13,433 orders) while top-down used Holt-Winters Damped (14,158 orders) — creating a 725-order discrepancy and overstating Bengaluru's projected loss. Unified both onto Holt-Winters Damped (reconciling to 14,074 vs 14,158, within 0.6%).
5. **Minor runtime bugs fixed immediately:** pandas 3.0 mixed-timezone parse `ValueError`; missing `rider_cost_per_order` column in `v_ue_night_by_store`; DatetimeIndex vs RangeIndex misalignment on statsmodels OLS dummies.
