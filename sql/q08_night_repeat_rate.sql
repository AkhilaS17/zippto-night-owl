WITH clean_orders AS (
    SELECT customer_id
    FROM read_parquet('data/processed/orders_clean.parquet')
    WHERE created_at_ist >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30'
      AND EXTRACT(HOUR FROM timezone('Asia/Kolkata', created_at_ist)) < 4
),
customer_night_orders AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM clean_orders
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS customers_with_night_orders,
    COUNT(*) FILTER (WHERE night_orders >= 2) AS repeat_night_customers,
    100.0 * COUNT(*) FILTER (WHERE night_orders >= 2) / COUNT(*)
        AS night_repeat_rate_pct
FROM customer_night_orders;
