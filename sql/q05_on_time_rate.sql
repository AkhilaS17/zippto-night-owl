WITH clean_orders AS (
    SELECT
        promised_minutes,
        delivered_minutes,
        CASE
            WHEN EXTRACT(HOUR FROM timezone('Asia/Kolkata', created_at_ist)) < 4
                THEN 'Night'
            ELSE 'Day'
        END AS period
    FROM read_parquet('data/processed/orders_clean.parquet')
    WHERE created_at_ist >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30'
)
SELECT
    period,
    COUNT(*) AS orders,
    100.0 * COUNT(*) FILTER (
        WHERE delivered_minutes <= promised_minutes
    ) / COUNT(*) AS on_time_pct
FROM clean_orders
GROUP BY period
ORDER BY CASE period WHEN 'Night' THEN 1 ELSE 2 END;
