# Phase 1 — Data Quality Audit Report (M1)

Generated programmatically by `src/clean_data.py` into `data/cleaned/zippto.duckdb`.

## 1. Reconciliation Waterfall (Zero Double-Counting)

| Stage | Rows | Delta | Notes |
|---|---:|---:|---|
| Raw `orders.csv` | 340,249 | — | 16 weeks starting 3 Aug 2026 |
| `(-)` Duplicate `order_id` rows | 336,547 | -3,702 | 1,133 exact raw + 2,569 cross-format (0 canonical conflicts) |
| `(-)` Test orders (`is_test == True`) | 335,647 | -900 | `C_TEST_QA` / `T`-prefix / GMV ₹1.00 (17 raw test dups already dropped) |
| `(-)` Refund rows (`status == 'REFUNDED'`) | 325,642 | -10,005 | `-R` suffix, negative GMV; linked to delivered orders (0 orphans; 123 refund dups dropped) |
| `(-)` Cancelled orders (`status == 'CANCELLED'`) | 316,981 | -8,661 | All had NULL `delivered_minutes` (101 non-test dups + 31 test rows already dropped) |
| **Cleaned Delivered Base (all 16 wks)** | **316,981** | — | Pre-launch: 143,255 · Since launch: 173,726 (Night: 29,343, Day: 144,383) |

## 2. Data Quality Audit Table

| Issue | Detection Logic | Raw Rows Affected | Fix Applied | Before | After | Key Details |
|---|---|---:|---|---:|---:|---|
| 1a. Exact Duplicate Rows (all 15 raw cols) | `df.duplicated(subset=all_raw_cols, keep='first')` | 1,133 | Subset of canonical order_id deduplication (removed) | 340,249 | 339,116 | 1,087 of all 3,702 extra dup rows were stamped in UTC |
| 1b. Hidden Cross-Format Duplicate order_ids | `order_id duplicate after city standardization & UTC->IST conversion, not exact raw match` | 2,569 | Removed after verifying 0 canonical attribute conflicts across all 3,702 pairs | 339,116 | 336,547 | Total duplicate rows removed (Q10) = 3,702 (multiplicity=2 max; 3,477 DELIV, 123 REF, 102 CANC) |
| 2. Mixed UTC vs. IST Timestamps | `source_system == 'legacy_pos' (100% identical to created_at ending in 'Z')` | 102,224 | Converted UTC to IST (UTC+05:30); verified 0 orders in 04:00-05:59 IST post-conversion | 340,249 | 340,249 | In-place fix (no rows dropped). Q11 = 102,224 raw UTC rows. Cleaned deliv shifts: 8,835 Day->Night, 6,767 Night->Day; Post-launch: 8,835 Day->Night, 3,329 Night->Day; Launch date shift: 171 moved into >=2026-09-28 IST |
| 3. City Spelling / Casing / Whitespace Variants | `city not in {'Bengaluru','Mumbai','Gurugram','Hyderabad'} (9 non-canonical variants)` | 102,359 | strip().lower() + explicit CITY_MAP; 0 unmapped; 100% match vs stores/customers/riders | 340,249 | 340,249 | Variants: Bombay, mumbai, 'bengaluru ', Bangalore, BLR, Gurgaon, gurugram, 'hyderabad ', Hyd |
| 4. Synthetic Test Orders (is_test == True) | `is_test == True (100% identical to customer_id='C_TEST_QA' and order_id prefix 'T')` | 917 | Excluded 900 unique test order_ids (17 already removed as dups) | 336,547 | 335,647 | All have gmv=₹1.00; unique breakdown: {'DELIVERED': 870, 'CANCELLED': 30} |
| 5. Refund Rows (negative GMV, status='REFUNDED') | `status == 'REFUNDED' (100% have '-R' suffix, gmv<0, discount=0, delivery_fee=0)` | 10,128 | Separated 10,005 unique refunds (123 dups removed) into refunds_clean; linked by base_order_id | 335,647 | 325,642 | 0 orphan refunds; 0 over-refunds; 108 full (>=99%), 9,897 partial (<99%; min ~20%) |
| 6. Cancelled Orders (status='CANCELLED') | `status == 'CANCELLED' (all have NULL delivered_minutes)` | 8,793 | Excluded 8,661 unique non-test cancelled orders (132 dups/test already removed) | 325,642 | 316,981 | Retained separately in orders_cancelled table for cancellation-rate diagnostics |
| 7. Missing Values & Numeric/Promo Outliers | `Nulls, <=0 GMV/delivered_minutes, discount>GMV, promo_code vs discount mismatch` | 0 | None needed on cleaned delivered orders (all assertions passed) | 316,981 | 316,981 | promo_code NULL only on non-discounted orders (mismatch=0); promo_code set with discount=0 (0); GMV ₹53.51–₹4,088.40; delivered_minutes 4–27 min |

## 3. City Standardization Mapping (All 13 Raw Variants)

| Raw `city` Value | Canonical `city` | Raw Rows |
|---|---|---:|
| `'Bengaluru'` | Bengaluru | 80,300 |
| `'Mumbai'` | Mumbai | 72,839 |
| `'Gurugram'` | Gurugram | 42,640 |
| `'Hyderabad'` | Hyderabad | 42,111 |
| `'Bombay'` | Mumbai | 15,687 |
| `'mumbai'` | Mumbai | 15,577 |
| `'bengaluru '` | Bengaluru | 11,624 |
| `'Bangalore'` | Bengaluru | 11,578 |
| `'BLR'` | Bengaluru | 11,501 |
| `'Gurgaon'` | Gurugram | 9,228 |
| `'gurugram'` | Gurugram | 9,088 |
| `'hyderabad '` | Hyderabad | 9,041 |
| `'Hyd'` | Hyderabad | 9,035 |

## 4. UTC -> IST Conversion Impact

- **Raw rows in UTC (`source_system == 'legacy_pos'` & trailing `Z`, 100% match):** **102,224** (30.04%)
- **Window shifts on cleaned delivered orders (all 16 weeks):** 8,835 Day → Night, 6,767 Night → Day
- **Window shifts on cleaned delivered orders (since launch ≥ 2026-09-28 IST):** 8,835 Day → Night, 3,329 Night → Day (net **+5,506** night orders)
- **Launch boundary shift (`2026-09-28 00:00:00 IST`):** 171 orders moved from `2026-09-27` UTC into post-launch; 0 moved backward
- **Store-night spine (Weeks 9–16):** 16 night-enabled stores × 56 nights = **896** store-nights (**0** with zero orders: {})

## 5. Automated Reconciliation Checks Passed

- `raw_rows - dups - test - refunds - cancelled == cleaned_delivered` (exact)
- `order_id` uniqueness in `orders_delivered`, `refunds_clean`, `orders_cancelled`
- 0 conflicting attributes across all 3,702 duplicate `order_id` pairs post-standardization
- 0 orphan refunds, 0 over-refunds, 0 duplicate refunds in `refunds_clean`
- 0 unmapped city values, 0 city mismatches across `stores`, `customers`, `riders`
- 0 pre-launch night orders, 0 night orders at non-night-enabled stores
- 0 DuckDB vs. Pandas row-count mismatches; 0 row fan-out in `v_orders_enriched`
