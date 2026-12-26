-- Zippto Night Owl — Phase 2: Unit Economics SQL Views (M2)
-- Executable against data/cleaned/zippto.duckdb
-- Uses exact parameters from cost_sheet (0.22 margin, Rs 7 packaging, Rs 2,300/store-night)
-- and includes ALL store-nights from the store_nights spine (including 0-order nights).

CREATE OR REPLACE VIEW v_ue_night_vs_day AS
WITH params AS (
    SELECT
        gross_margin_on_goods AS gm_rate,
        packaging_cost_per_order AS pkg_cost,
        night_store_cost_per_store_per_night_inr AS store_night_cost
    FROM cost_sheet
),
ord AS (
    SELECT
        CASE WHEN is_night THEN 'Night (00-04 IST)' ELSE 'Day (04-24 IST)' END AS period,
        is_night,
        COUNT(*) AS orders,
        COUNT(DISTINCT store_id) AS active_stores,
        SUM(gmv) AS total_gmv,
        SUM(discount) AS total_discount,
        SUM(gmv - discount) AS total_discounted_gmv,
        SUM(refunded_gmv) AS total_refunded_gmv,
        SUM(net_gmv) AS total_net_gmv,
        SUM((gmv - discount) * (SELECT gm_rate FROM params)) AS total_gp_goods,
        SUM(delivery_fee) AS total_delivery_fee,
        SUM((gmv - discount) * (SELECT gm_rate FROM params) + delivery_fee) AS total_net_revenue,
        SUM(rider_cost_per_order) AS total_rider_cost,
        SUM((SELECT pkg_cost FROM params)) AS total_packaging_cost
    FROM v_orders_enriched
    WHERE is_since_launch
    GROUP BY 1, 2
),
fixed AS (
    SELECT
        TRUE AS is_night,
        COUNT(*) AS store_nights,
        SUM(CASE WHEN night_orders = 0 THEN 1 ELSE 0 END) AS zero_order_store_nights,
        SUM(fixed_cost_inr) AS total_fixed_store_cost
    FROM store_nights
)
SELECT
    o.period,
    o.orders,
    COALESCE(f.store_nights, 0) AS store_nights,
    COALESCE(f.zero_order_store_nights, 0) AS zero_order_store_nights,
    o.total_gmv / o.orders AS gmv_per_order,
    o.total_discount / o.orders AS discount_per_order,
    o.total_discounted_gmv / o.orders AS discounted_gmv_per_order,
    o.total_gp_goods / o.orders AS gp_goods_per_order,
    o.total_delivery_fee / o.orders AS delivery_fee_per_order,
    o.total_net_revenue / o.orders AS net_revenue_per_order,
    o.total_rider_cost / o.orders AS rider_cost_per_order,
    o.total_packaging_cost / o.orders AS packaging_cost_per_order,
    (o.total_net_revenue - o.total_rider_cost - o.total_packaging_cost) / o.orders AS var_cm_per_order,
    COALESCE(f.total_fixed_store_cost, 0.0) / o.orders AS fixed_store_cost_per_order,
    (o.total_net_revenue - o.total_rider_cost - o.total_packaging_cost - COALESCE(f.total_fixed_store_cost, 0.0)) / o.orders AS full_cm_per_order,
    o.total_net_revenue - o.total_rider_cost - o.total_packaging_cost AS total_var_cm,
    COALESCE(f.total_fixed_store_cost, 0.0) AS total_fixed_store_cost,
    o.total_net_revenue - o.total_rider_cost - o.total_packaging_cost - COALESCE(f.total_fixed_store_cost, 0.0) AS total_full_cm,
    -- Refund-adjusted sensitivity
    o.total_refunded_gmv / o.orders AS refunded_gmv_per_order,
    o.total_refunded_gmv / o.total_gmv AS refund_rate,
    ((o.total_net_revenue - 0.22 * o.total_refunded_gmv) - o.total_rider_cost - o.total_packaging_cost - COALESCE(f.total_fixed_store_cost, 0.0)) / o.orders AS full_cm_refund_margin_adj,
    ((o.total_net_revenue - o.total_refunded_gmv) - o.total_rider_cost - o.total_packaging_cost - COALESCE(f.total_fixed_store_cost, 0.0)) / o.orders AS full_cm_refund_cash_adj,
    o.total_gmv,
    o.total_net_gmv,
    o.total_net_revenue,
    o.total_discount,
    o.total_delivery_fee,
    o.total_rider_cost,
    o.total_packaging_cost
FROM ord o
LEFT JOIN fixed f ON o.is_night = f.is_night
ORDER BY o.is_night DESC;

CREATE OR REPLACE VIEW v_ue_hour_band AS
WITH bands AS (
    SELECT '00-04 Night' AS hour_band, 1 AS sort_ord, TRUE AS is_night
    UNION ALL SELECT '04-06 Early Morning', 2, FALSE
    UNION ALL SELECT '06-22 Core Day', 3, FALSE
    UNION ALL SELECT '22-24 Late Evening', 4, FALSE
),
ord AS (
    SELECT
        hour_band,
        COUNT(*) AS orders,
        SUM(gmv) AS total_gmv,
        SUM(discount) AS total_discount,
        SUM(gmv - discount) AS total_discounted_gmv,
        SUM(refunded_gmv) AS total_refunded_gmv,
        SUM((gmv - discount) * (SELECT gross_margin_on_goods FROM cost_sheet)) AS total_gp_goods,
        SUM(delivery_fee) AS total_delivery_fee,
        SUM((gmv - discount) * (SELECT gross_margin_on_goods FROM cost_sheet) + delivery_fee) AS total_net_revenue,
        SUM(rider_cost_per_order) AS total_rider_cost,
        SUM((SELECT packaging_cost_per_order FROM cost_sheet)) AS total_packaging_cost
    FROM v_orders_enriched
    WHERE is_since_launch
    GROUP BY hour_band
),
fixed AS (
    SELECT '00-04 Night' AS hour_band, SUM(fixed_cost_inr) AS total_fixed_store_cost
    FROM store_nights
)
SELECT
    b.hour_band,
    b.sort_ord,
    COALESCE(o.orders, 0) AS orders,
    CASE WHEN o.orders > 0 THEN o.total_gmv / o.orders ELSE NULL END AS gmv_per_order,
    CASE WHEN o.orders > 0 THEN o.total_discount / o.orders ELSE NULL END AS discount_per_order,
    CASE WHEN o.orders > 0 THEN o.total_gp_goods / o.orders ELSE NULL END AS gp_goods_per_order,
    CASE WHEN o.orders > 0 THEN o.total_delivery_fee / o.orders ELSE NULL END AS delivery_fee_per_order,
    CASE WHEN o.orders > 0 THEN o.total_net_revenue / o.orders ELSE NULL END AS net_revenue_per_order,
    CASE WHEN o.orders > 0 THEN o.total_rider_cost / o.orders ELSE NULL END AS rider_cost_per_order,
    CASE WHEN o.orders > 0 THEN o.total_packaging_cost / o.orders ELSE NULL END AS packaging_cost_per_order,
    CASE WHEN o.orders > 0 THEN (o.total_net_revenue - o.total_rider_cost - o.total_packaging_cost) / o.orders ELSE NULL END AS var_cm_per_order,
    CASE WHEN o.orders > 0 THEN COALESCE(f.total_fixed_store_cost, 0.0) / o.orders ELSE NULL END AS fixed_store_cost_per_order,
    CASE WHEN o.orders > 0 THEN (o.total_net_revenue - o.total_rider_cost - o.total_packaging_cost - COALESCE(f.total_fixed_store_cost, 0.0)) / o.orders ELSE NULL END AS full_cm_per_order,
    CASE WHEN o.orders > 0 THEN o.total_net_revenue - o.total_rider_cost - o.total_packaging_cost - COALESCE(f.total_fixed_store_cost, 0.0) ELSE 0.0 END AS total_full_cm
FROM bands b
LEFT JOIN ord o ON b.hour_band = o.hour_band
LEFT JOIN fixed f ON b.hour_band = f.hour_band
ORDER BY b.sort_ord;

CREATE OR REPLACE VIEW v_ue_city_day_night AS
WITH ord AS (
    SELECT
        city,
        is_night,
        CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS period,
        COUNT(*) AS orders,
        SUM(gmv) AS total_gmv,
        SUM(discount) AS total_discount,
        SUM((gmv - discount) * (SELECT gross_margin_on_goods FROM cost_sheet)) AS total_gp_goods,
        SUM(delivery_fee) AS total_delivery_fee,
        SUM((gmv - discount) * (SELECT gross_margin_on_goods FROM cost_sheet) + delivery_fee) AS total_net_revenue,
        SUM(rider_cost_per_order) AS total_rider_cost,
        SUM((SELECT packaging_cost_per_order FROM cost_sheet)) AS total_packaging_cost,
        SUM(refunded_gmv) AS total_refunded_gmv,
        AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END) AS on_time_rate
    FROM v_orders_enriched
    WHERE is_since_launch
    GROUP BY city, is_night
),
fixed AS (
    SELECT
        city,
        TRUE AS is_night,
        COUNT(*) AS store_nights,
        SUM(fixed_cost_inr) AS total_fixed_store_cost
    FROM store_nights
    GROUP BY city
)
SELECT
    o.city,
    o.period,
    o.is_night,
    o.orders,
    COALESCE(f.store_nights, 0) AS store_nights,
    o.total_gmv / o.orders AS gmv_per_order,
    o.total_discount / o.orders AS discount_per_order,
    o.total_gp_goods / o.orders AS gp_goods_per_order,
    o.total_delivery_fee / o.orders AS delivery_fee_per_order,
    o.total_net_revenue / o.orders AS net_revenue_per_order,
    o.total_rider_cost / o.orders AS rider_cost_per_order,
    o.total_packaging_cost / o.orders AS packaging_cost_per_order,
    (o.total_net_revenue - o.total_rider_cost - o.total_packaging_cost) / o.orders AS var_cm_per_order,
    COALESCE(f.total_fixed_store_cost, 0.0) / o.orders AS fixed_store_cost_per_order,
    (o.total_net_revenue - o.total_rider_cost - o.total_packaging_cost - COALESCE(f.total_fixed_store_cost, 0.0)) / o.orders AS full_cm_per_order,
    o.total_net_revenue - o.total_rider_cost - o.total_packaging_cost AS total_var_cm,
    COALESCE(f.total_fixed_store_cost, 0.0) AS total_fixed_store_cost,
    o.total_net_revenue - o.total_rider_cost - o.total_packaging_cost - COALESCE(f.total_fixed_store_cost, 0.0) AS total_full_cm,
    o.total_refunded_gmv / o.total_gmv AS refund_rate,
    o.on_time_rate
FROM ord o
LEFT JOIN fixed f ON o.city = f.city AND o.is_night = f.is_night
ORDER BY o.city, o.is_night DESC;

CREATE OR REPLACE VIEW v_ue_night_by_store AS
WITH sn AS (
    SELECT
        store_id,
        city,
        COUNT(*) AS store_nights,
        SUM(fixed_cost_inr) AS total_fixed_store_cost,
        SUM(CASE WHEN night_orders = 0 THEN 1 ELSE 0 END) AS zero_order_nights
    FROM store_nights
    GROUP BY store_id, city
),
ord AS (
    SELECT
        store_id,
        COUNT(*) AS orders,
        SUM(gmv) AS total_gmv,
        SUM(discount) AS total_discount,
        SUM((gmv - discount) * (SELECT gross_margin_on_goods FROM cost_sheet)) AS total_gp_goods,
        SUM(delivery_fee) AS total_delivery_fee,
        SUM((gmv - discount) * (SELECT gross_margin_on_goods FROM cost_sheet) + delivery_fee) AS total_net_revenue,
        SUM(rider_cost_per_order) AS total_rider_cost,
        SUM((SELECT packaging_cost_per_order FROM cost_sheet)) AS total_packaging_cost,
        SUM(refunded_gmv) AS total_refunded_gmv
    FROM v_orders_enriched
    WHERE is_since_launch AND is_night
    GROUP BY store_id
)
SELECT
    sn.store_id,
    sn.city,
    sn.store_nights,
    sn.zero_order_nights,
    COALESCE(o.orders, 0) AS orders,
    COALESCE(o.orders, 0) * 1.0 / sn.store_nights AS orders_per_store_night,
    o.total_gmv / o.orders AS aov,
    o.total_discount / o.orders AS discount_per_order,
    o.total_gp_goods / o.orders AS gp_goods_per_order,
    o.total_delivery_fee / o.orders AS delivery_fee_per_order,
    o.total_net_revenue / o.orders AS net_revenue_per_order,
    o.total_rider_cost / o.orders AS rider_cost_per_order,
    o.total_packaging_cost / o.orders AS packaging_cost_per_order,
    (o.total_net_revenue - o.total_rider_cost - o.total_packaging_cost) / o.orders AS var_cm_per_order,
    sn.total_fixed_store_cost / o.orders AS fixed_store_cost_per_order,
    (o.total_net_revenue - o.total_rider_cost - o.total_packaging_cost - sn.total_fixed_store_cost) / o.orders AS full_cm_per_order,
    o.total_net_revenue - o.total_rider_cost - o.total_packaging_cost AS total_var_cm,
    sn.total_fixed_store_cost,
    o.total_net_revenue - o.total_rider_cost - o.total_packaging_cost - sn.total_fixed_store_cost AS total_full_cm
FROM sn
LEFT JOIN ord o ON sn.store_id = o.store_id
ORDER BY full_cm_per_order ASC;
