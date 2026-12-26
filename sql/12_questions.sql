-- Zippto Night Owl — Phase 3: The 12 Business Questions (M3)
-- Executable directly against data/cleaned/zippto.duckdb
-- Each query block is labeled with -- [Q1] ... -- [Q12] for programmatic extraction.

-- [Q1] Delivered orders after cleaning (all 16 weeks)
SELECT COUNT(*) AS delivered_orders_all_16w
FROM orders_delivered;

-- [Q2] Net GMV (GMV minus refunds) by city since launch, ranked
SELECT
    city,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(refunded_gmv), 2) AS refunded_gmv,
    ROUND(SUM(net_gmv), 2) AS net_gmv,
    RANK() OVER (ORDER BY SUM(net_gmv) DESC) AS city_rank
FROM v_orders_enriched
WHERE is_since_launch
GROUP BY city
ORDER BY net_gmv DESC;

-- [Q3] Share of orders since launch that are night orders (%)
SELECT
    COUNT(*) AS total_orders_post_launch,
    SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders_post_launch,
    ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0 END) / COUNT(*), 4) AS night_share_pct
FROM orders_delivered
WHERE is_since_launch;

-- [Q4] Average order value (GMV) of night and day orders since launch
SELECT
    CASE WHEN is_night THEN 'Night (00-04 IST)' ELSE 'Day (04-24 IST)' END AS period,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS avg_order_value_gmv
FROM orders_delivered
WHERE is_since_launch
GROUP BY 1, is_night
ORDER BY is_night DESC;

-- [Q5] On-time % (delivered_minutes <= promised_minutes) for night and day orders since launch
SELECT
    CASE WHEN is_night THEN 'Night (00-04 IST)' ELSE 'Day (04-24 IST)' END AS period,
    COUNT(*) AS orders,
    SUM(CASE WHEN delivered_minutes <= promised_minutes THEN 1 ELSE 0 END) AS on_time_orders,
    ROUND(100.0 * AVG(CASE WHEN delivered_minutes <= promised_minutes THEN 1.0 ELSE 0.0 END), 4) AS on_time_pct
FROM orders_delivered
WHERE is_since_launch
GROUP BY 1, is_night
ORDER BY is_night DESC;

-- [Q6] Contribution margin per order for night and day orders since launch (incl. 0-order store-nights)
WITH ord AS (
    SELECT
        is_night,
        COUNT(*) AS orders,
        SUM((gmv - discount) * (SELECT gross_margin_on_goods FROM cost_sheet) + delivery_fee) AS net_revenue,
        SUM(rider_cost_per_order) AS rider_cost,
        SUM((SELECT packaging_cost_per_order FROM cost_sheet)) AS packaging_cost
    FROM v_orders_enriched
    WHERE is_since_launch
    GROUP BY is_night
),
fixed AS (
    SELECT
        TRUE AS is_night,
        COUNT(*) AS total_store_nights,
        SUM(fixed_cost_inr) AS fixed_night_store_cost
    FROM store_nights
)
SELECT
    CASE WHEN o.is_night THEN 'Night (00-04 IST)' ELSE 'Day (04-24 IST)' END AS period,
    o.orders,
    COALESCE(f.total_store_nights, 0) AS store_nights,
    ROUND((o.net_revenue - o.rider_cost - o.packaging_cost) / o.orders, 4) AS var_cm_per_order,
    ROUND(COALESCE(f.fixed_night_store_cost, 0.0) / o.orders, 4) AS fixed_cost_per_order,
    ROUND((o.net_revenue - o.rider_cost - o.packaging_cost - COALESCE(f.fixed_night_store_cost, 0.0)) / o.orders, 4) AS contribution_margin_per_order
FROM ord o
LEFT JOIN fixed f ON o.is_night = f.is_night
ORDER BY o.is_night DESC;

-- [Q7] City with the most negative contribution margin per night order
WITH ord AS (
    SELECT
        city,
        COUNT(*) AS night_orders,
        SUM((gmv - discount) * (SELECT gross_margin_on_goods FROM cost_sheet) + delivery_fee - rider_cost_per_order - (SELECT packaging_cost_per_order FROM cost_sheet)) AS var_cm
    FROM v_orders_enriched
    WHERE is_since_launch AND is_night
    GROUP BY city
),
fixed AS (
    SELECT
        city,
        SUM(fixed_cost_inr) AS fixed_cost
    FROM store_nights
    GROUP BY city
)
SELECT
    o.city,
    o.night_orders,
    ROUND((o.var_cm - f.fixed_cost) / o.night_orders, 4) AS cm_per_night_order,
    ROUND(o.var_cm - f.fixed_cost, 2) AS total_night_cm
FROM ord o
JOIN fixed f ON o.city = f.city
ORDER BY cm_per_night_order ASC;

-- [Q8] Night repeat rate: % of customers with >=1 night order since launch who placed >=2
WITH cust_night AS (
    SELECT
        customer_id,
        COUNT(*) AS night_orders
    FROM orders_delivered
    WHERE is_since_launch AND is_night
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS night_customers,
    SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_night_customers,
    ROUND(100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 4) AS night_repeat_rate_pct
FROM cust_night;

-- [Q9] Refund rate (refunded GMV as % of GMV) for night and day orders since launch
SELECT
    CASE WHEN is_night THEN 'Night (00-04 IST)' ELSE 'Day (04-24 IST)' END AS period,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(refunded_gmv), 2) AS refunded_gmv,
    ROUND(100.0 * SUM(refunded_gmv) / SUM(gmv), 4) AS refund_rate_pct
FROM v_orders_enriched
WHERE is_since_launch
GROUP BY 1, is_night
ORDER BY is_night DESC;

-- [Q10] Number of duplicate order rows removed
SELECT
    COUNT(*) AS duplicate_rows_removed,
    SUM(CASE WHEN is_exact_raw_dup THEN 1 ELSE 0 END) AS exact_raw_dups,
    SUM(CASE WHEN NOT is_exact_raw_dup THEN 1 ELSE 0 END) AS hidden_cross_format_dups
FROM raw_orders
WHERE is_order_id_dup;

-- [Q11] Number of raw rows with timestamps stamped in UTC
SELECT
    COUNT(*) AS raw_utc_rows,
    ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM raw_orders), 4) AS pct_of_raw_rows
FROM raw_orders
WHERE is_utc_raw;

-- [Q12] Experiment: night orders per assigned user (free_delivery vs control) since launch & % lift
WITH user_orders AS (
    SELECT
        e.customer_id,
        e.experiment_group,
        COALESCE(SUM(CASE WHEN o.is_since_launch AND o.is_night THEN 1 ELSE 0 END), 0) AS night_orders
    FROM experiment_assignment e
    LEFT JOIN orders_delivered o ON e.customer_id = o.customer_id
    GROUP BY e.customer_id, e.experiment_group
),
grp AS (
    SELECT
        experiment_group,
        COUNT(*) AS assigned_users,
        SUM(night_orders) AS total_night_orders,
        AVG(night_orders) AS night_orders_per_user
    FROM user_orders
    GROUP BY experiment_group
)
SELECT
    experiment_group,
    assigned_users,
    total_night_orders,
    ROUND(night_orders_per_user, 6) AS night_orders_per_user,
    ROUND(100.0 * (
        night_orders_per_user / NULLIF((SELECT night_orders_per_user FROM grp WHERE experiment_group = 'control'), 0) - 1.0
    ), 4) AS pct_lift_vs_control
FROM grp
ORDER BY experiment_group DESC;
