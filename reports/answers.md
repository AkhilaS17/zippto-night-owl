# Stage 4 — The 12 Business Questions

Answers use the cleaned delivered-order table unless the question explicitly asks for raw rows. All SQL was executed with DuckDB; a separate pandas calculation was compared result-by-result.

## Answer and cross-check table

| Q | Question | Answer | SQL vs pandas |
| --- | --- | --- | --- |
| 1 | How many delivered orders are there after cleaning (all 16 weeks)? | 316,981 delivered orders | PASS |
| 2 | What is the net GMV (GMV minus refunds) by city since launch? Rank the cities. | 1. Bengaluru: ₹32,123,771.74; 2. Mumbai: ₹29,164,027.49; 3. Gurugram: ₹17,017,372.66; 4. Hyderabad: ₹16,815,852.52 | PASS |
| 3 | What share of orders since launch are night orders (%)? | 16.89% (29,343 / 173,726) | PASS |
| 4 | What is the average order value (GMV) of night orders and of day orders since launch? | Night: ₹475.08 (n=29,343); Day: ₹575.30 (n=144,383) | PASS |
| 5 | What is the on-time % (delivered within the promised minutes) for night and for day orders since launch? | Night: 80.31% (n=29,343); Day: 66.58% (n=144,383) | PASS |
| 6 | What is the contribution margin per order for night and for day orders since launch? | Night: ₹-21.52 main; ₹-34.44 with refunds deducted (n=29,343); Day: ₹97.17 main; ₹86.76 with refunds deducted (n=144,383) | PASS |
| 7 | Which city has the most negative contribution margin per night order? | Hyderabad: ₹-52.14 per night order before refunds; ₹-63.64 after refunds | PASS |
| 8 | What is the night repeat rate for customers with at least one night order since launch? | 85.72% (7,687 / 8,968 customers) | PASS |
| 9 | What is the refund rate (refunded GMV as % of GMV) for night and day orders since launch? | Night: 2.72%; Day: 1.81% | PASS |
| 10 | How many duplicate order rows did you remove? | 3,702 duplicate rows | PASS |
| 11 | How many raw rows have timestamps stamped in UTC? | 102,224 raw UTC-stamped rows | PASS |
| 12 | How many night orders per assigned user did free delivery and control place since launch, and what is the % lift? | Free: 0.7467 (n=21,098); control: 0.6501 (n=20,902) night orders per assigned user; lift: 14.85% | PASS |

## Q1: How many delivered orders are there after cleaning (all 16 weeks)?

**Answer:** 316,981 delivered orders

**Assumption:** Use the cleaned delivered-only table across the full observation period.

**SQL file:** `sql\q01_delivered_orders.sql`

```sql
SELECT COUNT(*) AS delivered_orders
FROM read_parquet('data/processed/orders_clean.parquet');
```

## Q2: What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.

**Answer:** 1. Bengaluru: ₹32,123,771.74; 2. Mumbai: ₹29,164,027.49; 3. Gurugram: ₹17,017,372.66; 4. Hyderabad: ₹16,815,852.52

**Assumption:** Use delivered parent orders since launch; net GMV is gmv minus the positive refund_amount linked to the parent; rank descending.

**SQL file:** `sql\q02_net_gmv_by_city.sql`

```sql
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
```

## Q3: What share of orders since launch are night orders (%)?

**Answer:** 16.89% (29,343 / 173,726)

**Assumption:** Night is local IST hour 00–03; denominator is all delivered orders since launch.

**SQL file:** `sql\q03_night_order_share.sql`

```sql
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
```

## Q4: What is the average order value (GMV) of night orders and of day orders since launch?

**Answer:** Night: ₹475.08 (n=29,343); Day: ₹575.30 (n=144,383)

**Assumption:** AOV uses gross gmv as asked, not GMV net of refunds; only delivered orders since launch.

**SQL file:** `sql\q04_night_day_aov.sql`

```sql
WITH clean_orders AS (
    SELECT
        gmv,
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
    AVG(gmv) AS average_order_value_gmv
FROM clean_orders
GROUP BY period
ORDER BY CASE period WHEN 'Night' THEN 1 ELSE 2 END;
```

## Q5: What is the on-time % (delivered within the promised minutes) for night and for day orders since launch?

**Answer:** Night: 80.31% (n=29,343); Day: 66.58% (n=144,383)

**Assumption:** Denominator is all delivered orders in each period; an order is on time only when delivered_minutes <= promised_minutes.

**SQL file:** `sql\q05_on_time_rate.sql`

```sql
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
```

## Q6: What is the contribution margin per order for night and for day orders since launch?

**Answer:** Night: ₹-21.52 main; ₹-34.44 with refunds deducted (n=29,343); Day: ₹97.17 main; ₹86.76 with refunds deducted (n=144,383)

**Assumption:** Main result follows the cost sheet and does not subtract refunds; sensitivity subtracts the full linked refund amount. The full fixed cost covers every night-enabled store and every calendar night from launch through the final order date.

**SQL file:** `sql\q06_margin_per_order.sql`

```sql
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
```

## Q7: Which city has the most negative contribution margin per night order?

**Answer:** Hyderabad: ₹-52.14 per night order before refunds; ₹-63.64 after refunds

**Assumption:** Rank city-level night contribution margin per night order under the main cost-sheet treatment; city store cost includes every night-enabled store-night.

**SQL file:** `sql\q07_city_night_margin.sql`

```sql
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
```

## Q8: What is the night repeat rate for customers with at least one night order since launch?

**Answer:** 85.72% (7,687 / 8,968 customers)

**Assumption:** Repeat customers are those with at least two delivered night orders; the denominator is customers with one or more.

**SQL file:** `sql\q08_night_repeat_rate.sql`

```sql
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
```

## Q9: What is the refund rate (refunded GMV as % of GMV) for night and day orders since launch?

**Answer:** Night: 2.72%; Day: 1.81%

**Assumption:** Refund rate is positive linked refund_amount divided by gross gmv of delivered parent orders in the same night/day period.

**SQL file:** `sql\q09_refund_rate.sql`

```sql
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
```

## Q10: How many duplicate order rows did you remove?

**Answer:** 3,702 duplicate rows

**Assumption:** Count extra raw rows beyond the first row for each order_id, after the strict duplicate agreement validation.

**SQL file:** `sql\q10_duplicate_rows_removed.sql`

```sql
WITH duplicate_groups AS (
    SELECT order_id, COUNT(*) AS rows_for_id
    FROM read_csv('data/raw/orders.csv', all_varchar = true)
    GROUP BY order_id
    HAVING COUNT(*) > 1
)
SELECT COALESCE(SUM(rows_for_id - 1), 0) AS duplicate_rows_removed
FROM duplicate_groups;
```

## Q11: How many raw rows have timestamps stamped in UTC?

**Answer:** 102,224 raw UTC-stamped rows

**Assumption:** Count raw orders.csv timestamps whose original text ends in Z; no cleaned-data filter is applied.

**SQL file:** `sql\q11_raw_utc_rows.sql`

```sql
SELECT COUNT(*) AS raw_utc_timestamp_rows
FROM read_csv('data/raw/orders.csv', all_varchar = true)
WHERE RIGHT(created_at, 1) = 'Z';
```

## Q12: How many night orders per assigned user did free delivery and control place since launch, and what is the % lift?

**Answer:** Free: 0.7467 (n=21,098); control: 0.6501 (n=20,902) night orders per assigned user; lift: 14.85%

**Assumption:** Divide by all assigned users in each group, including users with zero delivered night orders; lift is (free/control - 1) × 100.

**SQL file:** `sql\q12_experiment_night_orders_per_user.sql`

```sql
WITH assignments AS (
    SELECT customer_id, experiment_group
    FROM read_csv_auto('data/raw/experiment_assignment.csv')
),
clean_orders AS (
    SELECT customer_id
    FROM read_parquet('data/processed/orders_clean.parquet')
    WHERE created_at_ist >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30'
      AND EXTRACT(HOUR FROM timezone('Asia/Kolkata', created_at_ist)) < 4
),
night_orders_per_customer AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM clean_orders
    GROUP BY customer_id
),
assigned_users AS (
    SELECT
        a.customer_id,
        a.experiment_group,
        COALESCE(n.night_orders, 0) AS night_orders
    FROM assignments AS a
    LEFT JOIN night_orders_per_customer AS n USING (customer_id)
),
group_means AS (
    SELECT
        experiment_group,
        COUNT(*) AS assigned_users,
        SUM(night_orders) AS night_orders,
        AVG(night_orders) AS night_orders_per_assigned_user
    FROM assigned_users
    GROUP BY experiment_group
)
SELECT
    MAX(night_orders_per_assigned_user)
        FILTER (WHERE experiment_group = 'free_delivery')
        AS free_delivery_orders_per_user,
    MAX(night_orders_per_assigned_user)
        FILTER (WHERE experiment_group = 'control')
        AS control_orders_per_user,
    100.0 * (
        MAX(night_orders_per_assigned_user)
            FILTER (WHERE experiment_group = 'free_delivery')
        / MAX(night_orders_per_assigned_user)
            FILTER (WHERE experiment_group = 'control')
        - 1
    ) AS percent_lift,
    MAX(assigned_users) FILTER (WHERE experiment_group = 'free_delivery')
        AS free_delivery_assigned_users,
    MAX(assigned_users) FILTER (WHERE experiment_group = 'control')
        AS control_assigned_users
FROM group_means;
```
