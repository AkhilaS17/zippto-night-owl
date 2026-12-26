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
store_city_costs AS (
    SELECT s.city, COUNT(*) * c.store_night_cost AS city_store_cost
    FROM night_stores AS s
    CROSS JOIN calendar
    CROSS JOIN cost_sheet AS c
    GROUP BY s.city, c.store_night_cost
),
night_orders AS (
    SELECT
        o.city,
        COUNT(*) AS night_orders,
        SUM(
            c.margin_rate * (o.gmv - o.discount)
            + o.delivery_fee
            - r.rider_cost_per_order
            - c.packaging_cost
        ) AS core_margin,
        SUM(o.refund_amount) AS refunds
    FROM clean_orders AS o
    JOIN rider_costs AS r ON r.hour = o.local_hour
    CROSS JOIN cost_sheet AS c
    WHERE o.created_at_ist >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30'
      AND o.local_hour < 4
    GROUP BY o.city
)
SELECT
    n.city,
    n.night_orders,
    c.city_store_cost,
    (n.core_margin - c.city_store_cost) / n.night_orders
        AS margin_per_night_order_no_refunds,
    (n.core_margin - n.refunds - c.city_store_cost) / n.night_orders
        AS margin_per_night_order_with_refunds
FROM night_orders AS n
JOIN store_city_costs AS c USING (city)
ORDER BY margin_per_night_order_no_refunds, n.city
LIMIT 1;
