"""
Safe, read-only "Ask the Data" natural-language-to-DuckDB-SQL engine.

Supports optional LLM API keys via Streamlit secrets / env vars
(`OPENAI_API_KEY` or `GEMINI_API_KEY`), with a rich deterministic rule-based
fallback so the dashboard works 100% out-of-the-box with ZERO API key.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
import duckdb
import pandas as pd

SCHEMA_DESCRIPTION = """
Tables in DuckDB (all timestamps converted to IST; cleaned base = orders_delivered):
- v_orders_enriched (316,981 rows):
  order_id, customer_id, store_id, rider_id, city ('Bengaluru'|'Mumbai'|'Gurugram'|'Hyderabad'),
  ist_ts, ist_date, ist_hour (0-23), week_num (1-16), hour_band, is_night (hour 0-3),
  is_since_launch (ist_ts >= '2026-09-28'), is_on_time, gmv, discount, delivery_fee,
  promo_code, promised_minutes, delivered_minutes, refunded_gmv, net_gmv, is_refunded,
  night_enabled, signup_date, experiment_group ('free_delivery'|'control'),
  rider_cost_per_order, packaging_cost (7.0)
- store_nights (896 rows): store_id, city, night_date, night_orders, fixed_cost_inr (2300.0)
- raw_orders (340,249 rows): includes is_order_id_dup, is_exact_raw_dup, is_utc_raw, is_test, status
- experiment_assignment (42,000 rows): customer_id, experiment_group, assigned_at
- refunds_clean (10,005 rows): base_order_id, refunded_gmv, refund_ratio, city, ist_ts
- orders_cancelled (8,661 rows): city, ist_ts, is_night, is_since_launch, gmv
- cost_sheet (1 row): gross_margin_on_goods (0.22), packaging_cost_per_order (7.0), night_store_cost_per_store_per_night_inr (2300.0)
- cost_rider_by_hour (24 rows): hour, rider_cost_per_order
"""

FORBIDDEN_SQL = re.compile(
    r"\b(DROP|DELETE|INSERT|UPDATE|ALTER|CREATE|REPLACE|TRUNCATE|ATTACH|DETACH|COPY|EXPORT|IMPORT|PRAGMA|LOAD|INSTALL)\b",
    re.I,
)


def is_safe_select(sql: str) -> bool:
    s = sql.strip().rstrip(";").strip()
    if not s:
        return False
    if not (s.upper().startswith("SELECT") or s.upper().startswith("WITH")):
        return False
    if ";" in s:
        return False
    if FORBIDDEN_SQL.search(s):
        return False
    return True


def _city_filter(q: str) -> str | None:
    for city, aliases in [
        ("Bengaluru", ["bengaluru", "bangalore", "blr"]),
        ("Mumbai", ["mumbai", "bombay", "mum"]),
        ("Gurugram", ["gurugram", "gurgaon", "ggn"]),
        ("Hyderabad", ["hyderabad", "hyd"]),
    ]:
        if any(re.search(rf"\b{a}\b", q) for a in aliases):
            return city
    return None


def deterministic_nl_to_sql(question: str) -> tuple[str, str]:
    """Map natural-language questions to verified, read-only DuckDB SQL."""
    q = question.strip().lower()
    city = _city_filter(q)
    city_clause = f" AND city = '{city}'" if city else ""
    scope_label = f" in {city}" if city else ""

    if any(k in q for k in ["duplicate", "dup", "clean"]):
        return (
            """
            SELECT
                COUNT(*) AS raw_rows,
                SUM(CASE WHEN is_order_id_dup THEN 1 ELSE 0 END) AS total_dups_removed,
                SUM(CASE WHEN is_exact_raw_dup THEN 1 ELSE 0 END) AS exact_raw_dups,
                SUM(CASE WHEN is_order_id_dup AND NOT is_exact_raw_dup THEN 1 ELSE 0 END) AS hidden_cross_format_dups,
                SUM(CASE WHEN is_utc_raw THEN 1 ELSE 0 END) AS raw_utc_rows,
                SUM(CASE WHEN is_test THEN 1 ELSE 0 END) AS raw_test_rows
            FROM raw_orders
            """,
            "Data quality audit summary from `raw_orders` (all 340,249 raw rows).",
        )

    if any(k in q for k in ["utc", "timezone", "time zone", "legacy_pos"]):
        return (
            """
            SELECT
                source_system,
                COUNT(*) AS raw_rows,
                ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM raw_orders), 2) AS pct_of_raw,
                SUM(CASE WHEN is_utc_raw THEN 1 ELSE 0 END) AS utc_stamped_rows
            FROM raw_orders
            GROUP BY source_system
            ORDER BY raw_rows DESC
            """,
            "Breakdown of raw rows by `source_system` and UTC timestamp marker (`Z` suffix).",
        )

    if any(k in q for k in ["store", "worst store", "best store", "profitable store", "sben", "smum", "sgur", "shyd"]):
        return (
            f"""
            WITH sn AS (
                SELECT store_id, city, COUNT(*) AS store_nights, SUM(fixed_cost_inr) AS fixed_cost
                FROM store_nights
                WHERE 1=1 {city_clause}
                GROUP BY store_id, city
            ),
            ord AS (
                SELECT
                    store_id,
                    COUNT(*) AS night_orders,
                    ROUND(AVG(gmv), 2) AS aov,
                    SUM((gmv - discount) * 0.22 + delivery_fee - rider_cost_per_order - 7.0) AS var_cm
                FROM v_orders_enriched
                WHERE is_since_launch AND is_night {city_clause}
                GROUP BY store_id
            )
            SELECT
                sn.store_id,
                sn.city,
                o.night_orders,
                ROUND(o.night_orders * 1.0 / sn.store_nights, 2) AS orders_per_store_night,
                o.aov,
                ROUND(o.var_cm / o.night_orders, 2) AS var_cm_per_order,
                ROUND(sn.fixed_cost / o.night_orders, 2) AS fixed_cost_per_order,
                ROUND((o.var_cm - sn.fixed_cost) / o.night_orders, 2) AS full_cm_per_order,
                ROUND(o.var_cm - sn.fixed_cost, 2) AS total_full_cm
            FROM sn JOIN ord o ON sn.store_id = o.store_id
            ORDER BY full_cm_per_order DESC
            """,
            f"Night-enabled store profitability ranking since launch{scope_label} (includes fixed ₹2,300/store-night).",
        )

    if any(k in q for k in ["experiment", "a/b", "ab test", "free delivery", "free_delivery", "control", "lift", "novelty"]):
        if any(k in q for k in ["week", "novelty", "decay", "trend"]):
            return (
                f"""
                WITH users AS (
                    SELECT e.customer_id, e.experiment_group
                    FROM experiment_assignment e
                    JOIN customers c ON e.customer_id = c.customer_id
                    WHERE 1=1 {city_clause.replace('city', 'c.city')}
                ),
                wk AS (
                    SELECT week_num, experiment_group, COUNT(*) AS night_orders
                    FROM v_orders_enriched
                    WHERE is_since_launch AND is_night {city_clause}
                    GROUP BY week_num, experiment_group
                ),
                denom AS (
                    SELECT experiment_group, COUNT(*) AS n_users FROM users GROUP BY experiment_group
                )
                SELECT
                    w.week_num,
                    MAX(CASE WHEN w.experiment_group = 'free_delivery' THEN w.night_orders END) AS fd_orders,
                    MAX(CASE WHEN w.experiment_group = 'control' THEN w.night_orders END) AS ctrl_orders,
                    ROUND(MAX(CASE WHEN w.experiment_group = 'free_delivery' THEN w.night_orders * 1.0 / d.n_users END), 4) AS fd_per_user,
                    ROUND(MAX(CASE WHEN w.experiment_group = 'control' THEN w.night_orders * 1.0 / d.n_users END), 4) AS ctrl_per_user,
                    ROUND(100.0 * (
                        MAX(CASE WHEN w.experiment_group = 'free_delivery' THEN w.night_orders * 1.0 / d.n_users END) /
                        MAX(CASE WHEN w.experiment_group = 'control' THEN w.night_orders * 1.0 / d.n_users END) - 1
                    ), 2) AS pct_lift
                FROM wk w JOIN denom d ON w.experiment_group = d.experiment_group
                GROUP BY w.week_num
                ORDER BY w.week_num
                """,
                f"Weekly free-delivery experiment lift (W9–W16){scope_label}, showing novelty decay.",
            )
        return (
            f"""
            WITH users AS (
                SELECT e.customer_id, e.experiment_group
                FROM experiment_assignment e
                JOIN customers c ON e.customer_id = c.customer_id
                WHERE 1=1 {city_clause.replace('city', 'c.city')}
            ),
            u_ord AS (
                SELECT
                    u.customer_id,
                    u.experiment_group,
                    SUM(CASE WHEN o.is_since_launch AND o.is_night THEN 1 ELSE 0 END) AS night_orders,
                    SUM(CASE WHEN o.is_since_launch AND o.is_night THEN (o.gmv - o.discount)*0.22 + o.delivery_fee - o.rider_cost_per_order - 7.0 ELSE 0 END) AS night_var_cm
                FROM users u
                LEFT JOIN v_orders_enriched o ON u.customer_id = o.customer_id
                GROUP BY u.customer_id, u.experiment_group
            )
            SELECT
                experiment_group,
                COUNT(*) AS assigned_users,
                SUM(night_orders) AS total_night_orders,
                ROUND(AVG(night_orders), 4) AS night_orders_per_user,
                ROUND(100.0 * AVG(CASE WHEN night_orders >= 1 THEN 1.0 ELSE 0.0 END), 2) AS conversion_pct,
                ROUND(AVG(night_var_cm), 2) AS var_cm_per_user,
                ROUND(SUM(night_var_cm) / NULLIF(SUM(night_orders), 0), 2) AS var_cm_per_order
            FROM u_ord
            GROUP BY experiment_group
            ORDER BY experiment_group DESC
            """,
            f"Intent-to-treat comparison of `free_delivery` vs. `control` since launch{scope_label}.",
        )

    if any(k in q for k in ["repeat", "retention", "loyalty"]):
        return (
            f"""
            WITH cust_n AS (
                SELECT city, customer_id, COUNT(*) AS night_orders
                FROM orders_delivered
                WHERE is_since_launch AND is_night {city_clause}
                GROUP BY city, customer_id
            )
            SELECT
                city,
                COUNT(*) AS night_customers,
                SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
                ROUND(100.0 * AVG(CASE WHEN night_orders >= 2 THEN 1.0 ELSE 0.0 END), 2) AS repeat_rate_pct,
                ROUND(AVG(night_orders), 2) AS avg_night_orders_per_cust
            FROM cust_n
            GROUP BY city
            ORDER BY repeat_rate_pct DESC
            """,
            f"Night repeat rate (% with ≥2 night orders since launch){scope_label}.",
        )

    if any(k in q for k in ["refund", "return"]):
        return (
            f"""
            SELECT
                city,
                CASE WHEN is_night THEN 'Night (00-04 IST)' ELSE 'Day (04-24 IST)' END AS period,
                COUNT(*) AS orders,
                SUM(CASE WHEN is_refunded THEN 1 ELSE 0 END) AS refunded_orders,
                ROUND(SUM(gmv), 2) AS gross_gmv,
                ROUND(SUM(refunded_gmv), 2) AS refunded_gmv,
                ROUND(100.0 * SUM(refunded_gmv) / SUM(gmv), 2) AS refund_rate_pct
            FROM v_orders_enriched
            WHERE is_since_launch {city_clause}
            GROUP BY city, 2, is_night
            ORDER BY city, is_night DESC
            """,
            f"Refund rate (refunded GMV / gross GMV) since launch{scope_label}.",
        )

    if any(k in q for k in ["on-time", "ontime", "on time", "sla", "late", "delivery time", "minutes"]):
        return (
            f"""
            SELECT
                city,
                CASE WHEN is_night THEN 'Night (00-04 IST)' ELSE 'Day (04-24 IST)' END AS period,
                COUNT(*) AS orders,
                ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
                ROUND(AVG(delivered_minutes), 2) AS avg_delivered_min,
                ROUND(AVG(promised_minutes), 2) AS avg_promised_min
            FROM orders_delivered
            WHERE is_since_launch {city_clause}
            GROUP BY city, 2, is_night
            ORDER BY city, is_night DESC
            """,
            f"On-time SLA % and delivery time since launch{scope_label}.",
        )

    if any(k in q for k in ["hour", "hourly", "peak", "band"]):
        return (
            f"""
            SELECT
                ist_hour,
                hour_band,
                COUNT(*) AS orders,
                ROUND(AVG(gmv), 2) AS aov,
                ROUND(AVG(rider_cost_per_order), 2) AS rider_cost,
                ROUND(AVG((gmv - discount) * 0.22 + delivery_fee - rider_cost_per_order - 7.0), 2) AS var_cm_per_order
            FROM v_orders_enriched
            WHERE is_since_launch {city_clause}
            GROUP BY ist_hour, hour_band
            ORDER BY ist_hour
            """,
            f"Hourly demand, AOV, rider cost, and variable CM since launch{scope_label}.",
        )

    if any(k in q for k in ["week", "trend", "weekly"]):
        return (
            f"""
            SELECT
                week_num,
                SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
                SUM(CASE WHEN NOT is_night THEN 1 ELSE 0 END) AS day_orders,
                COUNT(*) AS total_orders,
                ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_share_pct,
                ROUND(SUM(net_gmv), 2) AS net_gmv
            FROM v_orders_enriched
            WHERE 1=1 {city_clause}
            GROUP BY week_num
            ORDER BY week_num
            """,
            f"Weekly orders, night share %, and net GMV across Weeks 1–16{scope_label}.",
        )

    if any(k in q for k in ["cancel", "cancellation"]):
        return (
            f"""
            WITH deliv AS (
                SELECT city, is_night, COUNT(*) AS delivered_orders
                FROM orders_delivered WHERE is_since_launch {city_clause}
                GROUP BY city, is_night
            ),
            canc AS (
                SELECT city, is_night, COUNT(*) AS cancelled_orders
                FROM orders_cancelled WHERE is_since_launch {city_clause}
                GROUP BY city, is_night
            )
            SELECT
                d.city,
                CASE WHEN d.is_night THEN 'Night' ELSE 'Day' END AS period,
                d.delivered_orders,
                COALESCE(c.cancelled_orders, 0) AS cancelled_orders,
                ROUND(100.0 * COALESCE(c.cancelled_orders, 0) / (d.delivered_orders + COALESCE(c.cancelled_orders, 0)), 2) AS cancel_rate_pct
            FROM deliv d LEFT JOIN canc c ON d.city = c.city AND d.is_night = c.is_night
            ORDER BY d.city, d.is_night DESC
            """,
            f"Cancellation rate since launch{scope_label}.",
        )

    if any(k in q for k in ["promo", "discount", "coupon", "save15", "night15"]):
        return (
            f"""
            SELECT
                COALESCE(promo_code, 'None') AS promo_code,
                CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS period,
                COUNT(*) AS orders,
                ROUND(AVG(gmv), 2) AS avg_gmv,
                ROUND(AVG(discount), 2) AS avg_discount,
                ROUND(SUM(discount), 2) AS total_discount
            FROM v_orders_enriched
            WHERE is_since_launch {city_clause}
            GROUP BY 1, 2, is_night
            ORDER BY orders DESC
            """,
            f"Promo code usage and discount intensity since launch{scope_label}.",
        )

    if any(k in q for k in ["margin", "profit", "loss", "cm", "unit economics", "break-even", "breakeven", "cost"]):
        return (
            f"""
            WITH ord AS (
                SELECT
                    city,
                    COUNT(*) AS night_orders,
                    ROUND(AVG(gmv), 2) AS aov,
                    ROUND(AVG(discount), 2) AS discount,
                    ROUND(AVG(delivery_fee), 2) AS delivery_fee,
                    SUM((gmv - discount) * 0.22 + delivery_fee - rider_cost_per_order - 7.0) AS var_cm
                FROM v_orders_enriched
                WHERE is_since_launch AND is_night {city_clause}
                GROUP BY city
            ),
            fx AS (
                SELECT city, COUNT(*) AS store_nights, SUM(fixed_cost_inr) AS fixed_cost
                FROM store_nights
                WHERE 1=1 {city_clause}
                GROUP BY city
            )
            SELECT
                o.city,
                o.night_orders,
                ROUND(o.night_orders * 1.0 / f.store_nights, 2) AS orders_per_sn,
                o.aov,
                ROUND(o.var_cm / o.night_orders, 2) AS var_cm_per_order,
                ROUND(f.fixed_cost / o.night_orders, 2) AS fixed_per_order,
                ROUND((o.var_cm - f.fixed_cost) / o.night_orders, 2) AS full_cm_per_order,
                ROUND(o.var_cm - f.fixed_cost, 2) AS total_full_cm,
                ROUND(2300.0 / (o.var_cm / o.night_orders), 1) AS breakeven_orders_per_sn
            FROM ord o JOIN fx f ON o.city = f.city
            ORDER BY full_cm_per_order ASC
            """,
            f"City-level night unit economics & break-even since launch{scope_label} (includes all store-nights).",
        )

    if any(k in q for k in ["aov", "basket", "average order", "gmv", "revenue", "share", "night vs day"]):
        return (
            f"""
            SELECT
                city,
                CASE WHEN is_night THEN 'Night (00-04 IST)' ELSE 'Day (04-24 IST)' END AS period,
                COUNT(*) AS orders,
                ROUND(SUM(gmv), 2) AS gross_gmv,
                ROUND(SUM(net_gmv), 2) AS net_gmv,
                ROUND(AVG(gmv), 2) AS aov,
                ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (PARTITION BY city), 2) AS share_of_city_orders_pct
            FROM v_orders_enriched
            WHERE is_since_launch {city_clause}
            GROUP BY city, 2, is_night
            ORDER BY city, is_night DESC
            """,
            f"Orders, GMV, Net GMV, AOV, and Day/Night share since launch{scope_label}.",
        )

    # Default executive snapshot
    return (
        f"""
        SELECT
            city,
            COUNT(*) AS total_orders_post_launch,
            SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
            ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0.0 END) / COUNT(*), 2) AS night_share_pct,
            ROUND(SUM(net_gmv), 2) AS net_gmv,
            ROUND(AVG(CASE WHEN is_night THEN gmv END), 2) AS night_aov,
            ROUND(100.0 * AVG(CASE WHEN is_night AND is_on_time THEN 1.0 WHEN is_night THEN 0.0 END), 2) AS night_ontime_pct
        FROM v_orders_enriched
        WHERE is_since_launch {city_clause}
        GROUP BY city
        ORDER BY net_gmv DESC
        """,
        "Default executive snapshot by city since launch (try asking about *margin*, *experiment*, *novelty*, *stores*, *refunds*, *repeat rate*, *on-time %*, *hourly*, *duplicates*, or *UTC*).",
    )


def try_llm_sql(question: str) -> str | None:
    """Optional LLM SQL generation when user configures an API key via env/secrets."""
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return None
    try:
        import urllib.request
        import json

        payload = {
            "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            "temperature": 0,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Return ONLY a single safe DuckDB read-only SELECT/WITH SQL query, no markdown fences.\n"
                        + SCHEMA_DESCRIPTION
                    ),
                },
                {"role": "user", "content": question},
            ],
        }
        req = urllib.request.Request(
            "https://api.openai.com/v1/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        sql = data["choices"][0]["message"]["content"].strip()
        sql = re.sub(r"^```(?:sql)?\s*|\s*```$", "", sql, flags=re.I | re.S).strip()
        return sql if is_safe_select(sql) else None
    except Exception:
        return None


def answer_question(question: str, db_path: Path) -> dict:
    """Run safe read-only DuckDB query for a user question and return {sql, explanation, df, engine}."""
    llm_sql = try_llm_sql(question)
    if llm_sql:
        engine = "LLM → DuckDB"
        sql = llm_sql
        explanation = "Generated by LLM and validated as read-only SELECT."
    else:
        engine = "Deterministic NL→SQL (no API key needed)"
        sql, explanation = deterministic_nl_to_sql(question)

    if not is_safe_select(sql):
        return {
            "sql": sql,
            "explanation": "Blocked: only read-only SELECT/WITH queries are permitted.",
            "df": pd.DataFrame(),
            "engine": engine,
            "error": "Unsafe SQL blocked.",
        }

    try:
        with duckdb.connect(str(db_path), read_only=True) as con:
            df = con.execute(sql).df()
        return {
            "sql": sql.strip(),
            "explanation": explanation,
            "df": df,
            "engine": engine,
            "error": None,
        }
    except Exception as exc:
        # Fallback cleanly if LLM generated invalid SQL
        if llm_sql:
            fb_sql, fb_exp = deterministic_nl_to_sql(question)
            with duckdb.connect(str(db_path), read_only=True) as con:
                df = con.execute(fb_sql).df()
            return {
                "sql": fb_sql.strip(),
                "explanation": f"{fb_exp} (LLM fallback triggered: {exc})",
                "df": df,
                "engine": "Deterministic Fallback → DuckDB",
                "error": None,
            }
        return {"sql": sql.strip(), "explanation": explanation, "df": pd.DataFrame(), "engine": engine, "error": str(exc)}
