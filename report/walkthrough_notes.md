# Zippto Night Owl — Live Walkthrough Defense Notes

Concise, number-exact talking points for the 3 expected live Q&A questions.

---

## 1. "Defend a tricky data cleaning decision."

**Lead with TWO high-signal catches (cross-format duplicates + UTC→IST empirical proof):**
- **Hidden cross-format duplicates (2,569 of 3,702 removed):**
  - If you run `df.drop_duplicates()` on raw `orders.csv`, you remove only **1,133** exact row duplicates and silently keep **2,569** duplicate `order_id`s!
  - Why? Because one copy came from `app` (IST) and the other from `legacy_pos` (UTC), and/or had different raw city spellings (`Bombay` vs `Mumbai`, `BLR` vs `Bengaluru`).
  - **How I proved it was safe to deduplicate:** After standardizing city names and converting UTC → IST, I ran an exact canonical-column check and asserted **0 attribute conflicts** across all 3,702 duplicate pairs (multiplicity strictly = 2).
- **Empirical timezone proof (`legacy_pos` = UTC, `102,224` raw rows = 30.04%):**
  - `source_system == 'legacy_pos'` matches trailing `'Z'` **100%** (0 mismatches).
  - *Before* conversion: `app` has 0 orders in hours `04–05`, while `legacy_pos` has huge spikes at `04–05` and 0 orders at hour `23`.
  - *After* converting `legacy_pos` by `+05:30`: **both systems have exact 0 orders in 04:00–05:59 IST**, and align at the same ~70/30 ratio across every single hour.
  - Impact: skipping conversion misclassifies **8,835** post-launch night orders as day and **3,329** day orders as night (net **+5,506** night orders — undercounting night demand by 18.8%) and misses **171** orders shifting across `2026-09-28 00:00 IST`.
- **Bonus detail if pushed on refunds:** Refunds are separate negative rows with `-R` suffix (`10,128` raw). Deduplicating the **123** duplicate refund rows prevented overstating refunded GMV by **₹40,235.69**, and keeping `REFUNDED` rows out of `orders_delivered` avoided double-counting order volume.

---

## 2. "Explain your exact contribution margin computation (including zero-order store-nights)."

**Walk down the waterfall line by line (per night order, since launch, `n = 29,343`):**
1. **GMV (AOV):** `₹475.08`
2. **(-) Discount:** `-₹10.84` → Discounted GMV `₹464.24`
3. **Gross Profit on Goods (`22% × (GMV - Discount)`):** `₹102.13`
4. **(+) Delivery Fee:** `+₹11.58` (blended: 50% ₹0 in `free_delivery`, 50% ₹25 in `control`)
5. **(=) Net Revenue:** `₹113.71`
6. **(-) Rider Cost (IST hour-mapped):** `-₹58.00` (exact ₹58 for 00:00–03:59 IST vs blended ₹34.81 day)
7. **(-) Packaging Cost:** `-₹7.00`
8. **(=) Variable CM per night order:** **`+₹48.71`** *(positive!)*
9. **(-) Fixed Night Store Cost:** **`-₹70.23`**
   - Computed from a dedicated **`store_nights` calendar spine** (`16 night_enabled stores × 56 exact nights [2026-09-28 to 2026-11-22] = 896 store-nights × ₹2,300 = ₹20,60,800`).
   - Why a spine with `LEFT JOIN`? So **zero-order store-nights would STILL be charged ₹2,300** rather than silently disappearing under an `INNER JOIN` on orders. Here we empirically verified **0 zero-order store-nights** (min = 10, max = 66 orders/store-night).
   - Also note the trap I caught: raw `orders.csv` max IST timestamp is `2026-11-23 05:03:47` (a refund row). Anchoring to `orders_delivered` (`2026-11-22 23:59:33`) gives **56 nights**, not 57 (which would wrongly add ₹36,800!).
10. **(=) Fully Loaded Night CM per order:** **`−₹21.52`** (total **`−₹631,513.43`** over 8 weeks).
11. **Refund sensitivity check:** Standard `cost_sheet.json` formula doesn't deduct refunds; under 22% margin loss on refunds it's **`−₹24.36/ord`**, and under 100% cash loss it's **`−₹34.44/ord`**. Even more reason not to subsidize low-density cities!

---

## 3. "Could the A/B experiment result be wrong? Critique your own test."

**Show sharp causal-inference maturity — cover 5 angles:**
1. **Novelty effect actually *strengthens* the negative verdict:** Pooled 8-week lift is **+14.85%**, but it **decayed at -4.26 pp/week (p = 0.0022)** — from **+36.6% in W9** to **-0.03% in W16 (p = 0.994)**. So +14.85% *overstates* steady-state demand lift!
2. **SUTVA / network interference:** **100% of night riders serve both `free_delivery` and `control` users** in the same dark-store zones. If free-delivery surges delayed control riders, the test could *overstate* lift or *understate* delivery quality. *My empirical check:* store-night order volume shows **zero correlation** with delivery time (`r = 0.0046`, `p = 0.8909`) or on-time SLA (`r = 0.0036`, `p = 0.9144`), so rider congestion bias appears negligible at current utilization.
3. **Subtle covariate imbalance at large N:** SRM (`p = 0.339`) and city balance (`p = 0.492`) pass, and pre-launch orders/user (`p = 0.826`) & GMV/user (`p = 0.534`) match closely. However, `signup_tenure` (`p = 0.0088`, SMD = `-0.026`) and `pre_active_rate` (`p = 0.0017`, SMD = `+0.031`) differ slightly at 5%. Because SMDs are ~0.03 and W16 lift is 0%, CUPED/regression adjustment wouldn't rescue the −₹12.48/user loss — still worth flagging honestly.
4. **8-week horizon & long-term LTV:** Could free delivery drive 6-month retention or daytime habit? Both our randomized ITT on day orders (`p = 0.275`) and matched DiD (`p = 0.256`) show **no halo within 8 weeks**, though a 6-month holdout would be needed to completely rule out very slow habit formation.
5. **City heterogeneity & external validity:** Relative order lift varies from **+10.5% (Hyderabad)** and **+10.7% (Bengaluru)** to **+18.1% (Mumbai)** and **+21.9% (Gurugram)** — yet **ALL four cities remain far below the +66.4% break-even lift** and burn −₹10.43 to −₹14.23 variable CM/user (`p < 1e-6`). Even under the *conservative* 100%-control lower bound, **Bengaluru still earns +₹75.4K/8w** and **Pivot A swings P&L by +₹49.17 L/yr**.
