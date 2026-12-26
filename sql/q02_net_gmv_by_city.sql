WITH clean_orders AS (
    SELECT
        *,
        CAST(timezone('Asia/Kolkata', created_at_ist) AS DATE) AS local_date
    FROM read_parquet('data/processed/orders_clean.parquet')
),
city_totals AS (
    SELECT
        city,
        SUM(gmv - refund_amount) AS net_gmv
    FROM clean_orders
    WHERE created_at_ist >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30'
    GROUP BY city
)
SELECT
    city,
    net_gmv,
    DENSE_RANK() OVER (ORDER BY net_gmv DESC) AS city_rank
FROM city_totals
ORDER BY city_rank, city;
