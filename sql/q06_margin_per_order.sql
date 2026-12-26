WITH cost_sheet AS (
    SELECT
        gross_margin_on_goods AS margin_rate,
        packaging_cost_per_order AS packaging_cost,
        night_store_cost_per_store_per_night_inr AS store_night_cost
    FROM read_json_auto('data/raw/cost_sheet.json')
),
rider_costs AS (
    SELECT hour, rider_cost_per_order
    FROM read_csv_auto('data/raw/cost_rider_by_hour.csv')
),
clean_orders AS (
    SELECT
        o.*,
        CAST(timezone('Asia/Kolkata', o.created_at_ist) AS DATE) AS local_date,
        EXTRACT(HOUR FROM timezone('Asia/Kolkata', o.created_at_ist))::INTEGER AS local_hour
    FROM read_parquet('data/processed/orders_clean.parquet') AS o
),
last_date AS (
    SELECT MAX(local_date) AS final_date FROM clean_orders
),
calendar AS (
    SELECT CAST(night_date AS DATE) AS local_date
    FROM last_date,
    LATERAL generate_series(
        DATE '2026-09-28',
        final_date,
        INTERVAL 1 DAY
    ) AS dates(night_date)
),
night_stores AS (
    SELECT store_id, city
    FROM read_csv_auto('data/raw/stores.csv')
    WHERE night_enabled
),
night_order_counts AS (
    SELECT store_id, local_date, COUNT(*) AS night_order_count
    FROM clean_orders
    WHERE created_at_ist >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30'
      AND local_hour < 4
    GROUP BY store_id, local_date
),
store_nights AS (
    SELECT
        s.store_id,
        s.city,
        c.local_date,
        COALESCE(n.night_order_count, 0) AS night_order_count,
        costs.store_night_cost
    FROM night_stores AS s
    CROSS JOIN calendar AS c
    CROSS JOIN cost_sheet AS costs
    LEFT JOIN night_order_counts AS n
        ON n.store_id = s.store_id
       AND n.local_date = c.local_date
),
total_store_cost AS (
    SELECT SUM(store_night_cost) AS total_cost
    FROM store_nights
),
orders_with_margin AS (
    SELECT
        o.*,
        costs.margin_rate * (o.gmv - o.discount)
            + o.delivery_fee
            - r.rider_cost_per_order
            - costs.packaging_cost AS core_margin
    FROM clean_orders AS o
    JOIN rider_costs AS r ON r.hour = o.local_hour
    CROSS JOIN cost_sheet AS costs
    WHERE o.created_at_ist >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30'
),
segments AS (
    SELECT
        CASE WHEN local_hour < 4 THEN 'Night' ELSE 'Day' END AS period,
        COUNT(*) AS orders,
        SUM(gmv) AS gmv,
        SUM(refund_amount) AS refunds,
        SUM(core_margin) AS core_margin
    FROM orders_with_margin
    GROUP BY period
)
SELECT
    s.period,
    s.orders,
    s.gmv,
    s.refunds,
    CASE WHEN s.period = 'Night' THEN t.total_cost ELSE 0 END AS night_store_cost,
    (
        s.core_margin
        - CASE WHEN s.period = 'Night' THEN t.total_cost ELSE 0 END
    ) / s.orders AS margin_per_order_no_refunds,
    (
        s.core_margin
        - s.refunds
        - CASE WHEN s.period = 'Night' THEN t.total_cost ELSE 0 END
    ) / s.orders AS margin_per_order_with_refunds
FROM segments AS s
CROSS JOIN total_store_cost AS t
ORDER BY CASE s.period WHEN 'Night' THEN 1 ELSE 2 END;
