WITH clean_orders AS (
    SELECT
        *,
        EXTRACT(HOUR FROM timezone('Asia/Kolkata', created_at_ist))::INTEGER AS local_hour
    FROM read_parquet('data/processed/orders_clean.parquet')
    WHERE created_at_ist >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30'
)
SELECT
    COUNT(*) FILTER (WHERE local_hour < 4) AS night_orders,
    COUNT(*) AS total_orders,
    100.0 * COUNT(*) FILTER (WHERE local_hour < 4) / COUNT(*) AS night_order_share_pct
FROM clean_orders;
