"""Deep exploratory data quality profiler for Zippto Night Owl raw datasets."""

from pathlib import Path
import pandas as pd
import numpy as np

RAW_DIR = Path(__file__).resolve().parents[1] / "data" / "raw"

def main() -> None:
    orders = pd.read_csv(RAW_DIR / "orders.csv", dtype={"order_id": str, "customer_id": str, "store_id": str, "rider_id": str, "city": str, "created_at": str, "source_system": str, "status": str, "promo_code": str}, keep_default_na=True)
    customers = pd.read_csv(RAW_DIR / "customers.csv", dtype=str)
    stores = pd.read_csv(RAW_DIR / "stores.csv", dtype={"store_id": str, "city": str, "night_enabled": bool})
    riders = pd.read_csv(RAW_DIR / "riders.csv", dtype=str)
    exp = pd.read_csv(RAW_DIR / "experiment_assignment.csv", dtype=str)

    print("=== TABLE SHAPES ===")
    for name, df in [("orders", orders), ("customers", customers), ("stores", stores), ("riders", riders), ("experiment_assignment", exp)]:
        print(f"{name}: {df.shape} | cols={list(df.columns)}")

    print("\n=== DIMENSION TABLE CHECKS ===")
    print("customers dup customer_id:", customers["customer_id"].duplicated().sum(), "| nulls:", customers.isna().sum().to_dict())
    print("customers cities:", customers["city"].value_counts(dropna=False).to_dict())
    print("customers signup_date min/max:", customers["signup_date"].min(), customers["signup_date"].max())
    print("stores dup store_id:", stores["store_id"].duplicated().sum(), "| nulls:", stores.isna().sum().to_dict())
    print("stores by city & night_enabled:\n", stores.groupby(["city", "night_enabled"]).size())
    print("riders dup rider_id:", riders["rider_id"].duplicated().sum(), "| nulls:", riders.isna().sum().to_dict())
    print("riders cities:", riders["city"].value_counts(dropna=False).to_dict())
    print("exp dup customer_id:", exp["customer_id"].duplicated().sum(), "| nulls:", exp.isna().sum().to_dict())
    print("exp groups:", exp["experiment_group"].value_counts(dropna=False).to_dict())
    print("exp assigned_at:", exp["assigned_at"].value_counts(dropna=False).to_dict())
    print("customers vs exp ID diff:", len(set(customers["customer_id"]) - set(exp["customer_id"])), len(set(exp["customer_id"]) - set(customers["customer_id"])))

    print("\n=== ORDERS: BASIC & NULLS ===")
    print("orders shape:", orders.shape)
    print("orders dtypes:\n", orders.dtypes)
    print("orders nulls:\n", orders.isna().sum())
    print("orders status counts:\n", orders["status"].value_counts(dropna=False))
    print("orders source_system counts:\n", orders["source_system"].value_counts(dropna=False))
    print("orders is_test counts:\n", orders["is_test"].value_counts(dropna=False))
    print("orders promo_code counts:\n", orders["promo_code"].value_counts(dropna=False))
    print("orders promised_minutes counts:\n", orders["promised_minutes"].value_counts(dropna=False))

    print("\n=== ORDERS: CITY VARIANTS (raw, repr) ===")
    for val, cnt in orders["city"].value_counts(dropna=False).items():
        print(f"  {val!r}: {cnt}")

    print("\n=== ORDERS: SOURCE_SYSTEM vs TIMESTAMP FORMAT ===")
    has_z = orders["created_at"].str.endswith("Z", na=False)
    has_t = orders["created_at"].str.contains("T", na=False)
    has_plus = orders["created_at"].str.contains(r"\+", na=False, regex=True)
    print(pd.crosstab(orders["source_system"].fillna("NULL"), [has_z.rename("ends_Z"), has_t.rename("has_T"), has_plus.rename("has_plus")]))

    # Sample timestamps per pattern
    for src in orders["source_system"].dropna().unique():
        sub = orders[orders["source_system"] == src]["created_at"]
        print(f"  sample {src}: {sub.head(3).tolist()}")

    # Check if timestamps without Z could be UTC or IST
    print("\n=== CHECK HOUR DISTRIBUTION BY SOURCE_SYSTEM ===")
    orders["_raw_hour"] = pd.to_datetime(orders["created_at"].str.replace("Z", "", regex=False), format="mixed").dt.hour
    print("Raw hour crosstab (app vs legacy_pos) for non-refund delivered:")
    sub_d = orders[orders["status"] == "DELIVERED"]
    ct = pd.crosstab(sub_d["_raw_hour"], sub_d["source_system"])
    ct["legacy_pos_ist_hour"] = ""
    print(ct.to_string())

    print("\n=== CHECK CONVERTED IST HOUR DISTRIBUTION ===")
    is_utc = orders["source_system"].eq("legacy_pos") | orders["created_at"].str.endswith("Z", na=False)
    ts_utc = pd.to_datetime(orders.loc[is_utc, "created_at"], utc=True, format="mixed")
    ts_ist_from_utc = ts_utc.dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    ts_ist_native = pd.to_datetime(orders.loc[~is_utc, "created_at"], format="mixed")
    orders["_ist_ts"] = pd.Series(pd.NaT, index=orders.index, dtype="datetime64[us]")
    orders.loc[is_utc, "_ist_ts"] = ts_ist_from_utc.astype("datetime64[us]")
    orders.loc[~is_utc, "_ist_ts"] = ts_ist_native.astype("datetime64[us]")
    orders["_ist_hour"] = orders["_ist_ts"].dt.hour
    sub_d2 = orders[orders["status"] == "DELIVERED"]
    print(pd.crosstab(sub_d2["_ist_hour"], sub_d2["source_system"]).to_string())

    print("\n=== ORDERS: EXACT DUPLICATES & ORDER_ID DUPLICATES ===")
    exact_dup_all = orders.duplicated(keep="first").sum()
    exact_dup_cols = orders.drop(columns=["_raw_hour", "_ist_ts", "_ist_hour"]).duplicated(keep="first").sum()
    oid_dup_all = orders["order_id"].duplicated(keep="first").sum()
    print(f"Exact duplicate rows (keep=first): {exact_dup_cols}")
    print(f"Duplicate order_id rows (keep=first): {oid_dup_all}")
    print(f"Difference (same order_id, different attr rows): {oid_dup_all - exact_dup_cols}")
    print(f"Unique order_ids: {orders['order_id'].nunique()}")
    print(f"Total rows involved in exact dups (keep=False): {orders.drop(columns=['_raw_hour','_ist_ts','_ist_hour']).duplicated(keep=False).sum()}")
    print(f"Total rows involved in oid dups (keep=False): {orders['order_id'].duplicated(keep=False).sum()}")

    # Break down duplicate order_ids by status
    dup_mask = orders["order_id"].duplicated(keep="first")
    print("Duplicate order_id rows (extra) by status:", orders.loc[dup_mask, "status"].value_counts(dropna=False).to_dict())
    print("Exact duplicate rows (extra) by status:", orders.loc[orders.drop(columns=['_raw_hour','_ist_ts','_ist_hour']).duplicated(keep='first'), "status"].value_counts(dropna=False).to_dict())
    print("Duplicate order_id rows (extra) by is_test:", orders.loc[dup_mask, "is_test"].value_counts(dropna=False).to_dict())
    print("Duplicate order_id rows (extra) by source_system:", orders.loc[dup_mask, "source_system"].value_counts(dropna=False).to_dict())

    # Show examples of non-exact duplicate order_ids
    raw_cols = [c for c in orders.columns if not c.startswith("_")]
    dedup_exact = orders.drop_duplicates(subset=raw_cols, keep="first")
    diff_dups = dedup_exact[dedup_exact["order_id"].duplicated(keep=False)].sort_values("order_id")
    print(f"\nNon-exact duplicate order_id rows (after exact dedup): {len(diff_dups)} rows across {diff_dups['order_id'].nunique()} order_ids")
    if len(diff_dups) > 0:
        print(diff_dups[raw_cols].head(20).to_string())
        # Check which columns differ
        diff_col_counts = {}
        for oid, grp in diff_dups.groupby("order_id"):
            for c in raw_cols:
                if c != "order_id" and grp[c].nunique(dropna=False) > 1:
                    diff_col_counts[c] = diff_col_counts.get(c, 0) + 1
        print("Columns that differ in non-exact duplicate order_ids:", diff_col_counts)

    # Check if duplicate order_id extra rows have UTC timestamps
    print("Extra dup order_id rows that are UTC:", (dup_mask & is_utc).sum())
    print("Exact dup extra rows that are UTC:", (orders[raw_cols].duplicated(keep="first") & is_utc).sum())

    print("\n=== ORDERS: ORDER_ID FORMAT & SYNTHETIC/TEST CHECKS ===")
    oid_has_r = orders["order_id"].str.endswith("-R", na=False)
    print("status vs order_id ends with -R:\n", pd.crosstab(orders["status"].fillna("NULL"), oid_has_r.rename("ends_with_-R")))
    print("Non-standard order_ids (not ^O\\d{7}(-R)?$):")
    non_std = orders[~orders["order_id"].str.match(r"^O\d{7}(-R)?$", na=False)]
    print(f"  count: {len(non_std)}")
    if len(non_std) > 0:
        print(non_std[raw_cols].head(20).to_string())

    print("is_test == True breakdown by status:\n", orders[orders["is_test"] == True]["status"].value_counts(dropna=False))
    print("is_test == True sample:\n", orders[orders["is_test"] == True][raw_cols].head(10).to_string())

    # Check customer_id / store_id / rider_id patterns
    print("\n=== REFERENTIAL INTEGRITY & TEST PATTERNS ===")
    print("Non-matching customer_id in orders (not ^C\\d{6}$):", orders[~orders["customer_id"].str.match(r"^C\d{6}$", na=False)]["customer_id"].value_counts().head(20).to_dict())
    print("Orders with customer_id NOT in customers.csv:", (~orders["customer_id"].isin(customers["customer_id"])).sum())
    print("Orders with customer_id NOT in customers.csv breakdown by is_test:")
    print(orders[~orders["customer_id"].isin(customers["customer_id"])]["is_test"].value_counts(dropna=False))
    print("Orders with customer_id NOT in customers.csv sample:")
    print(orders[~orders["customer_id"].isin(customers["customer_id"])][raw_cols].head(10).to_string())
    print("Orders with store_id NOT in stores.csv:", (~orders["store_id"].isin(stores["store_id"])).sum())
    print("Orders with rider_id NOT in riders.csv:", (~orders["rider_id"].isin(riders["rider_id"])).sum())
    print("Orders with null rider_id by status:", orders[orders["rider_id"].isna()]["status"].value_counts(dropna=False).to_dict())

    # Check test customers
    test_custs = set(orders.loc[orders["is_test"] == True, "customer_id"].dropna())
    print(f"Unique customer_ids with is_test==True: {len(test_custs)} | sample: {sorted(list(test_custs))[:10]}")
    print("Orders from those customer_ids with is_test==False:", ((orders["customer_id"].isin(test_custs)) & (orders["is_test"] == False)).sum())
    # Check orders with city matching test or weird strings
    print("High-frequency customers (top 10):")
    print(orders[orders["status"] == "DELIVERED"]["customer_id"].value_counts().head(10))

    print("\n=== ORDERS: REFUND ANALYSIS ===")
    ref = orders[orders["status"] == "REFUNDED"].copy()
    print(f"Raw REFUNDED rows: {len(ref)}")
    print("REFUNDED dup exact:", ref[raw_cols].duplicated(keep="first").sum())
    print("REFUNDED dup order_id:", ref["order_id"].duplicated(keep="first").sum())
    print("REFUNDED is_test counts:", ref["is_test"].value_counts(dropna=False).to_dict())
    print("REFUNDED gmv min/max/mean:", ref["gmv"].min(), ref["gmv"].max(), ref["gmv"].mean())
    print("REFUNDED discount unique/stats:", ref["discount"].describe().to_dict())
    print("REFUNDED delivery_fee unique/stats:", ref["delivery_fee"].describe().to_dict())
    print("REFUNDED delivered_minutes nulls:", ref["delivered_minutes"].isna().sum())
    ref["base_order_id"] = ref["order_id"].str.replace(r"-R$", "", regex=True)
    print("REFUNDED rows matching -R pattern:", ref["order_id"].str.endswith("-R").sum())
    all_deliv_ids = set(orders.loc[orders["status"] == "DELIVERED", "order_id"])
    clean_deliv_ids = set(orders.loc[(orders["status"] == "DELIVERED") & (orders["is_test"] == False), "order_id"])
    all_other_ids = set(orders.loc[orders["status"] != "REFUNDED", "order_id"])
    print("REFUNDED base_order_id in DELIVERED (all):", ref["base_order_id"].isin(all_deliv_ids).sum())
    print("REFUNDED base_order_id in DELIVERED (non-test):", ref["base_order_id"].isin(clean_deliv_ids).sum())
    print("REFUNDED base_order_id in ANY non-refund:", ref["base_order_id"].isin(all_other_ids).sum())
    orphan_ref = ref[~ref["base_order_id"].isin(all_deliv_ids)]
    print(f"Orphan refunds (not in DELIVERED): {len(orphan_ref)}")
    if len(orphan_ref) > 0:
        print(orphan_ref[raw_cols].head(10).to_string())
    print("Dup base_order_id among REFUNDED (unique):", ref["base_order_id"].duplicated().sum())
    # Check partial vs full refunds
    deliv_map = orders.loc[orders["status"] == "DELIVERED"].drop_duplicates("order_id").set_index("order_id")["gmv"]
    ref["orig_gmv"] = ref["base_order_id"].map(deliv_map)
    ref["ratio"] = (-ref["gmv"]) / ref["orig_gmv"]
    print("Refund ratio (-refund_gmv / orig_gmv) stats:\n", ref["ratio"].describe())
    print("Exact full refunds (ratio ~ 1.0):", (np.isclose(ref["ratio"], 1.0, atol=1e-2)).sum())
    print("Partial refunds (ratio < 0.99):", (ref["ratio"] < 0.99).sum())
    print("Over-refunds (ratio > 1.01):", (ref["ratio"] > 1.01).sum())

    # Check if any DELIVERED rows have negative GMV
    print("DELIVERED rows with gmv <= 0:", (orders.loc[orders["status"] == "DELIVERED", "gmv"] <= 0).sum())
    print("Non-REFUNDED rows with gmv < 0:", (orders.loc[orders["status"] != "REFUNDED", "gmv"] < 0).sum())

    print("\n=== NUMERIC DISTRIBUTIONS & OUTLIERS (DELIVERED, non-test, deduped by order_id) ===")
    d = orders[(orders["status"] == "DELIVERED") & (orders["is_test"] == False)].drop_duplicates("order_id")
    for col in ["gmv", "discount", "delivery_fee", "promised_minutes", "delivered_minutes"]:
        print(f"--- {col} ---")
        print(d[col].describe(percentiles=[0.001, 0.01, 0.05, 0.5, 0.95, 0.99, 0.999]).to_dict())
    print("discount > gmv:", (d["discount"] > d["gmv"]).sum())
    print("discount < 0:", (d["discount"] < 0).sum())
    print("delivery_fee < 0:", (d["delivery_fee"] < 0).sum())
    print("delivered_minutes <= 0:", (d["delivered_minutes"] <= 0).sum())
    print("delivered_minutes isna:", d["delivered_minutes"].isna().sum())
    print("delivered_minutes > 60:", (d["delivered_minutes"] > 60).sum())
    print("gmv > 5000:", (d["gmv"] > 5000).sum())

    print("\n=== CHECK CANCELLED / NON-DELIVERED STATUSES ===")
    other = orders[~orders["status"].isin(["DELIVERED", "REFUNDED"])]
    print(other["status"].value_counts(dropna=False))
    if len(other) > 0:
        print(other[raw_cols].head(5).to_string())
        print("Non-delivered/non-refunded is_test:", other["is_test"].value_counts(dropna=False).to_dict())
        print("Non-delivered/non-refunded dup exact:", other[raw_cols].duplicated(keep="first").sum())
        print("Non-delivered/non-refunded dup order_id:", other["order_id"].duplicated(keep="first").sum())

    print("\n=== DATE RANGE CHECK (IST) ===")
    print("Min IST ts:", orders["_ist_ts"].min(), "| Max IST ts:", orders["_ist_ts"].max())
    d_ist = orders[(orders["status"] == "DELIVERED") & (orders["is_test"] == False)].drop_duplicates("order_id")
    print("Cleaned delivered min IST ts:", d_ist["_ist_ts"].min(), "| max IST ts:", d_ist["_ist_ts"].max())
    d_ist_night = d_ist[d_ist["_ist_hour"].isin([0, 1, 2, 3])]
    print("Night delivered orders before 2026-09-28:", (d_ist_night["_ist_ts"] < "2026-09-28").sum())
    print("Night delivered orders on/after 2026-09-28:", (d_ist_night["_ist_ts"] >= "2026-09-28").sum())
    if (d_ist_night["_ist_ts"] < "2026-09-28").sum() > 0:
        print("Sample pre-launch night orders:")
        print(d_ist_night[d_ist_night["_ist_ts"] < "2026-09-28"][raw_cols + ["_ist_ts"]].head(10).to_string())

    # Check store city mismatch vs order standardized city
    city_map = {
        "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
        "mumbai": "Mumbai", "bombay": "Mumbai", "mum": "Mumbai",
        "gurugram": "Gurugram", "gurgaon": "Gurugram", "ggn": "Gurugram",
        "hyderabad": "Hyderabad", "hyd": "Hyderabad",
    }
    norm_city = orders["city"].str.strip().str.lower().map(city_map)
    unmapped = orders.loc[norm_city.isna(), "city"].value_counts(dropna=False)
    print("\nUnmapped city values:", unmapped.to_dict())
    merged_s = orders.assign(_nc=norm_city).merge(stores, on="store_id", how="left", suffixes=("", "_store"))
    print("City vs store.city mismatches:", (merged_s["_nc"] != merged_s["city_store"]).sum())
    merged_c = orders.assign(_nc=norm_city).merge(customers, on="customer_id", how="left", suffixes=("", "_cust"))
    print("City vs customer.city mismatches:", ((merged_c["_nc"] != merged_c["city_cust"]) & merged_c["city_cust"].notna()).sum())
    # Check non-night-enabled stores with night orders
    ms_d = merged_s[(merged_s["status"] == "DELIVERED") & (merged_s["is_test"] == False)].drop_duplicates("order_id")
    print("Night orders (IST 0-3, >= 2026-09-28) at non-night-enabled stores:", ((ms_d["_ist_hour"].isin([0,1,2,3])) & (ms_d["_ist_ts"] >= "2026-09-28") & (~ms_d["night_enabled"])).sum())

if __name__ == "__main__":
    main()
