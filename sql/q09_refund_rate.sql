WITH clean_orders AS (
    SELECT
        gmv,
        refund_amount,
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
    SUM(gmv) AS gmv,
    SUM(refund_amount) AS refunded_gmv,
    100.0 * SUM(refund_amount) / SUM(gmv) AS refund_rate_pct
FROM clean_orders
GROUP BY period
ORDER BY CASE period WHEN 'Night' THEN 1 ELSE 2 END;
