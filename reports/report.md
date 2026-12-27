# Zippto Night Owl: Are Late-Night Orders Making Money?

## Data quality

| Issue / step | Rows affected | Fix | Rows before | Rows after |
| --- | --- | --- | --- | --- |
| Legacy UTC timestamps | 102,224 | Convert UTC to IST; keep app timestamps local. | 340,249 | 340,249 |
| City variants | 102,359 | Map recognized names to four canonical cities; fail on unknowns. | 340,249 | 340,249 |
| Duplicate order IDs | 3,702 | Remove only after strict field agreement validation. | 340,249 | 336,547 |
| Test orders | 900 | Remove test orders after deduplication. | 336,547 | 335,647 |
| Refund rows | 10,005 | Link positive refund to parent, then remove refund row. | 335,647 | 325,642 |
| Non-delivered orders | 8,661 | Keep only DELIVERED parent orders. | 325,642 | 316,981 |

Row-count reconciliation: 340,249 raw rows = 316,981 final delivered + 3,702 duplicate + 900 test + 10,005 refund + 8,661 other non-delivered rows. Unique refunds linked: 10,005; orphans: 0. Night delivered orders since launch: 29,343 across 56 delivery nights.

Scope and method: cleaned, delivered parent orders; night means local IST hours 00–03. Launch begins at 2026-09-28 00:00 IST. Margin follows `cost_sheet.json`; the main result does not subtract refunds, and the sensitivity subtracts each linked refund. Night-store cost covers every night-enabled store-night since launch, including empty store-nights.

## Unit economics

The fixed store cost is ₹2,060,800.00 (16 night-enabled stores × 56 post-launch calendar nights × ₹2,300.00 per store-night). Empty store-nights: 0; their cost remains in the total.

Night margin before fixed store cost is ₹48.71 per order before refunds. At ₹2,300.00 per store-night, break-even is 48 whole orders before refunds and 65 after refunds.

### Margin by hour band

| Hour band | Orders | Gross GMV (₹) | Allocated store cost (₹) | Margin/order (₹, before refunds) | Margin/order (₹, after refunds) |
| --- | --- | --- | --- | --- | --- |
| 00-04 | 29,343 | ₹13,940,154.26 | ₹2,060,800.00 | −₹21.52 | −₹34.44 |
| 04-12 | 30,545 | ₹17,517,924.07 | ₹0.00 | ₹97.61 | ₹86.85 |
| 12-17 | 39,435 | ₹22,847,519.08 | ₹0.00 | ₹98.88 | ₹88.43 |
| 17-22 | 59,747 | ₹34,263,985.71 | ₹0.00 | ₹97.58 | ₹87.42 |
| 22-24 | 14,656 | ₹8,434,222.32 | ₹0.00 | ₹90.02 | ₹79.39 |

### Margin by city and period

| City | Period | Orders | Store cost (₹) | Margin/order (₹, before refunds) | Margin/order (₹, after refunds) |
| --- | --- | --- | --- | --- | --- |
| Bengaluru | Day | 48,679 | ₹0.00 | ₹96.98 | ₹86.48 |
| Gurugram | Day | 25,770 | ₹0.00 | ₹97.63 | ₹87.27 |
| Hyderabad | Day | 25,581 | ₹0.00 | ₹97.14 | ₹87.01 |
| Mumbai | Day | 44,353 | ₹0.00 | ₹97.14 | ₹86.62 |
| Bengaluru | Night | 10,070 | ₹515,200.00 | −₹1.77 | −₹15.06 |
| Gurugram | Night | 5,239 | ₹515,200.00 | −₹50.65 | −₹63.53 |
| Hyderabad | Night | 5,061 | ₹515,200.00 | −₹52.14 | −₹63.64 |
| Mumbai | Night | 8,973 | ₹515,200.00 | −₹9.41 | −₹22.73 |

### Paid-control city estimates and break-even

The following is an **estimate**, not an observed result: each city's paid-control night orders, core margin, and refunds per control user are projected to all assigned users in that city. The full fixed cost for every night-enabled store and every post-launch night is then subtracted. The projection covers the observed post-launch window.

| City | Night stores | Paid-control orders observed | Projected night orders | Estimated orders/store-night | Full fixed cost | Control core margin/order | Break-even/store-night (main; refunds) | Estimated total night margin (main) | Estimated total night margin (after refunds) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Bengaluru | 4 | 4,731 | 9,552.4 | 42.64 | ₹515,200.00 | ₹61.83 | 38; 48 | ₹75,430.20 | −₹55,432.54 |
| Gurugram | 4 | 2,385 | 4,726.7 | 21.10 | ₹515,200.00 | ₹61.08 | 38; 49 | −₹226,502.28 | −₹291,420.55 |
| Hyderabad | 4 | 2,406 | 4,809.4 | 21.47 | ₹515,200.00 | ₹63.28 | 37; 44 | −₹210,871.10 | −₹258,489.78 |
| Mumbai | 4 | 4,067 | 8,220.5 | 36.70 | ₹515,200.00 | ₹61.93 | 38; 48 | −₹6,085.75 | −₹117,197.14 |

Across cities, the estimated paid-control night margin is −₹368,028.92 before refunds and −₹722,540.01 after refunds. The main estimate is not negative in every city: Bengaluru is positive before refunds, but its refund sensitivity is negative. All four cities are negative after refunds.

Break-even orders use the control group's average core margin per night order and the cost-sheet fixed charge of ₹2,300.00 per store-night. The refund-sensitive break-even uses control core margin after linked refunds. Estimated orders/store-night are projected orders divided by all city store-nights in the cost calendar. City targets are per night across that city's night-enabled stores.

## The 12 business questions — answer summary

DuckDB ran each query in `sql/`; pandas independently calculated each answer. The table shows all answers and their match results.

| Question | Answer | SQL vs pandas |
| --- | --- | --- |
| Q1 | 316,981 delivered orders | PASS |
| Q2 | 1. Bengaluru: ₹32,123,771.74; 2. Mumbai: ₹29,164,027.49; 3. Gurugram: ₹17,017,372.66; 4. Hyderabad: ₹16,815,852.52 | PASS |
| Q3 | 16.89% (29,343 / 173,726) | PASS |
| Q4 | Night: ₹475.08 (n=29,343); Day: ₹575.30 (n=144,383) | PASS |
| Q5 | Night: 80.31% (n=29,343); Day: 66.58% (n=144,383) | PASS |
| Q6 | Night: −₹21.52 main; −₹34.44 with refunds deducted (n=29,343); Day: ₹97.17 main; ₹86.76 with refunds deducted (n=144,383) | PASS |
| Q7 | Hyderabad: −₹52.14 per night order before refunds; −₹63.64 after refunds | PASS |
| Q8 | 85.72% (7,687 / 8,968 customers) | PASS |
| Q9 | Night: 2.72%; Day: 1.81% | PASS |
| Q10 | 3,702 duplicate rows | PASS |
| Q11 | 102,224 raw UTC-stamped rows | PASS |
| Q12 | Free: 0.7467 (n=21,098); control: 0.6501 (n=20,902) night orders per assigned user; lift: 14.85% | PASS |

## Free-delivery experiment

The assigned customer is the randomization unit. All 42,000 assigned users are included, including users with zero delivered orders. Estimates cover all post-launch day and night orders. The primary total-margin measure includes the full night-store cost; its main version follows the cost sheet, with refunds deducted as sensitivity.

Group sizes: free delivery 21,098; control 20,902. Sample-ratio p-value: 0.3389. City-mix chi-square p-value: 0.4925. Intervals use 2,000 customer-bootstrap replicates at 95%; p-values use 2,000 customer-level assignment permutations. For ratios such as AOV and margin per order, each bootstrap sample resamples customers, not orders.

### Pre-launch balance

| Balance check | Free | Control | Free − control | Nominal p-value |
| --- | --- | --- | --- | --- |
| Sample ratio (expected 50/50) | 21,098 | 20,902 | 196 | 0.3389 |
| Signup lead time (days) | 253.617 | 256.569 | -2.952 | 0.008847 |
| Pre-launch delivered orders per assigned user | 3.4076 | 3.4141 | -0.0065 | 0.8257 |
| Pre-launch GMV per assigned user | ₹1,961.78 | ₹1,972.91 | −₹11.13 | 0.5337 |
| Pre-launch AOV among ordering users | ₹575.71 | ₹577.87 | −₹2.16 | 0.1294 |

The signup lead-time difference is a caveat even though the other pre-launch comparisons show no detected difference. P-values are nominal balance diagnostics, not proof of perfect randomization.

### Treatment outcomes

For conversion, the difference and confidence interval are in percentage points; other differences use their metric's native unit. Percentage lift is relative to control.

| Metric | Free delivery | Control | Difference (free − control) | % lift | 95% customer-bootstrap CI for difference | Permutation p-value |
| --- | --- | --- | --- | --- | --- | --- |
| Night conversion | 21.53% | 21.18% | 0.35% | 1.67% | [-0.48%, 1.17%] | 0.3758 |
| Night orders per assigned user | 0.7467 | 0.6501 | 0.0966 | 14.85% | [0.0656, 0.1267] | 0.0004998 |
| Night AOV | ₹475.54 | ₹474.54 | ₹0.99 | 0.21% | [−₹4.31, ₹6.16] | 0.7071 |
| Night margin per order, before refunds | −₹32.91 | −₹8.31 | −₹24.60 | — | [−₹26.22, −₹23.05] | 0.0004998 |
| Night margin per order, refunds deducted | −₹45.78 | −₹21.29 | −₹24.48 | — | [−₹26.61, −₹22.26] | 0.0004998 |
| Total contribution margin per assigned user, proportional cost, before refunds | ₹311.97 | ₹326.13 | −₹14.16 | -4.34% | [−₹20.12, −₹8.30] | 0.0004998 |
| Total contribution margin per assigned user, proportional cost, refunds deducted | ₹266.49 | ₹281.96 | −₹15.47 | -5.49% | [−₹21.72, −₹9.38] | 0.0004998 |
| Total contribution margin per assigned user, 50/50 cost, before refunds | ₹315.53 | ₹322.54 | −₹7.01 | -2.17% | [−₹13.14, −₹0.90] | 0.03898 |
| Total contribution margin per assigned user, 50/50 cost, refunds deducted | ₹270.05 | ₹278.37 | −₹8.31 | -2.99% | [−₹14.57, −₹2.26] | 0.01299 |
| Day orders per assigned user after launch | 3.4539 | 3.4213 | 0.0326 | 0.95% | [-0.0243, 0.0885] | 0.2894 |
| Change in day orders per assigned user from pre-launch | 0.0464 | 0.0072 | 0.0392 | — | [-0.0092, 0.0880] | 0.1334 |

### Delivery fees and store-cost allocation

Night delivery fees were checked against assignment: free delivery should pay zero and control should pay the supplied regular fee. Observed mismatches: 0.

| experiment_group | night_orders | expected_fee | observed_fees | mismatches |
| --- | --- | --- | --- | --- |
| free_delivery | 15,754 | ₹0.00 | ₹0.00 | 0 |
| control | 13,589 | ₹25.00 | ₹25.00 | 0 |

Primary store-cost allocation divides each store-night cost among that store-night's orders and sums by customer group. The alternative splits the full fixed cost 50/50 between groups and divides by assigned users.

| experiment_group | assigned_users | night_orders | proportional_store_cost | night_order_share_pct | proportional_cost_share_pct | equal_50_50_store_cost | equal_cost_per_assigned_user |
| --- | --- | --- | --- | --- | --- | --- | --- |
| control | 20,902 | 13,589 | ₹955,309.47 | 46.31% | 46.36% | ₹1,030,400.00 | ₹49.30 |
| free_delivery | 21,098 | 15,754 | ₹1,105,490.53 | 53.69% | 53.64% | ₹1,030,400.00 | ₹48.84 |

### Day-to-night displacement

| Metric | Free delivery | Control | Difference (free − control) | % lift | 95% customer-bootstrap CI for difference | Permutation p-value |
| --- | --- | --- | --- | --- | --- | --- |
| Night orders per assigned user | 0.7467 | 0.6501 | 0.0966 | 14.85% | [0.0656, 0.1267] | 0.0004998 |
| Day orders per assigned user after launch | 3.4539 | 3.4213 | 0.0326 | 0.95% | [-0.0243, 0.0885] | 0.2894 |
| Change in day orders per assigned user from pre-launch | 0.0464 | 0.0072 | 0.0392 | — | [-0.0092, 0.0880] | 0.1334 |

The day-order difference-in-differences interval includes zero, so these data do not establish that free delivery moved individual day orders into the night.

### Weekly novelty

| week_start | free_orders_per_user | control_orders_per_user | difference_orders_per_user | lift_pct | lift_ci_low_pct | lift_ci_high_pct |
| --- | --- | --- | --- | --- | --- | --- |
| 2026-09-28 | 0.1084 | 0.0794 | 0.0290 | 36.57% | 27.06% | 46.58% |
| 2026-10-05 | 0.1003 | 0.0789 | 0.0214 | 27.19% | 18.19% | 37.23% |
| 2026-10-12 | 0.0954 | 0.0851 | 0.0103 | 12.05% | 4.04% | 20.74% |
| 2026-10-19 | 0.0904 | 0.0790 | 0.0114 | 14.42% | 5.88% | 23.64% |
| 2026-10-26 | 0.0883 | 0.0801 | 0.0082 | 10.19% | 2.26% | 18.75% |
| 2026-11-02 | 0.0917 | 0.0815 | 0.0102 | 12.51% | 4.09% | 21.09% |
| 2026-11-09 | 0.0880 | 0.0819 | 0.0061 | 7.47% | -0.43% | 16.14% |
| 2026-11-16 | 0.0842 | 0.0843 | -0.0000 | -0.03% | -7.27% | 7.66% |

Weekly lift slope: -4.26 percentage points per week (customer-bootstrap 95% CI [-5.50, -3.05]). Observed lift moved from 36.57% to -0.03%. The weekly pattern is exploratory and based on the observed weeks.

### How the experiment could be wrong

- Signup lead time differs between groups; adjustment was not part of the primary estimate.

- The experiment covers only the observed post-launch period; future demand, costs, and customer behavior can differ.

- Per-order AOV and margin compare customers who ordered at night, so treatment may change who enters that comparison.

- Proportional and 50/50 fixed-cost allocations answer different accounting questions; neither makes the store cost incremental.

- Aggregate pre/post day counts cannot identify whether a specific customer's daytime order shifted to night.

- Weekly intervals are exploratory and involve multiple week-by-week comparisons.

## AI judgment

### Where AI helped

The AI helped write code to clean the orders, calculate margins, answer the 12 questions, measure the delivery experiment, build the dashboard, and create the reports. The log also credits Claude with planning and the first raw-data profile.

### How it was checked

The log records checks against separate pandas calculations and SQL answers. After the dashboard correction, it records 36 passed in 87.04s and checks against the Stage 4 SQL answers.

### One place AI was wrong

The first dashboard entry records 33 passed in 126.03s, but its checks missed a mistake: the order count covered all 16 weeks while other measures covered only the time since launch, and net GMV was labeled GMV. The log says the fix used one time period and showed gross and net GMV separately.

## Appendix — SQL queries

Each query below is paired with its answer, assumption, and DuckDB-versus-pandas validation.

### Q1: How many delivered orders are there after cleaning (all 16 weeks)?

**Answer:** 316,981 delivered orders

**Assumption:** Use the cleaned delivered-only table across the full observation period.

**Validation:** PASS (DuckDB vs independent pandas)

**Query file:** `sql\q01_delivered_orders.sql`

```sql
SELECT COUNT(*) AS delivered_orders
FROM read_parquet('data/processed/orders_clean.parquet');
```

### Q2: What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.

**Answer:** 1. Bengaluru: ₹32,123,771.74; 2. Mumbai: ₹29,164,027.49; 3. Gurugram: ₹17,017,372.66; 4. Hyderabad: ₹16,815,852.52

**Assumption:** Use delivered parent orders since launch; net GMV is gmv minus the positive refund_amount linked to the parent; rank descending.

**Validation:** PASS (DuckDB vs independent pandas)

**Query file:** `sql\q02_net_gmv_by_city.sql`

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

### Q3: What share of orders since launch are night orders (%)?

**Answer:** 16.89% (29,343 / 173,726)

**Assumption:** Night is local IST hour 00–03; denominator is all delivered orders since launch.

**Validation:** PASS (DuckDB vs independent pandas)

**Query file:** `sql\q03_night_order_share.sql`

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

### Q4: What is the average order value (GMV) of night orders and of day orders since launch?

**Answer:** Night: ₹475.08 (n=29,343); Day: ₹575.30 (n=144,383)

**Assumption:** AOV uses gross gmv as asked, not GMV net of refunds; only delivered orders since launch.

**Validation:** PASS (DuckDB vs independent pandas)

**Query file:** `sql\q04_night_day_aov.sql`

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

### Q5: What is the on-time % (delivered within the promised minutes) for night and for day orders since launch?

**Answer:** Night: 80.31% (n=29,343); Day: 66.58% (n=144,383)

**Assumption:** Denominator is all delivered orders in each period; an order is on time only when delivered_minutes <= promised_minutes.

**Validation:** PASS (DuckDB vs independent pandas)

**Query file:** `sql\q05_on_time_rate.sql`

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

### Q6: What is the contribution margin per order for night and for day orders since launch?

**Answer:** Night: −₹21.52 main; −₹34.44 with refunds deducted (n=29,343); Day: ₹97.17 main; ₹86.76 with refunds deducted (n=144,383)

**Assumption:** Main result follows the cost sheet and does not subtract refunds; sensitivity subtracts the full linked refund amount. The full fixed cost covers every night-enabled store and every calendar night from launch through the final order date.

**Validation:** PASS (DuckDB vs independent pandas)

**Query file:** `sql\q06_margin_per_order.sql`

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

### Q7: Which city has the most negative contribution margin per night order?

**Answer:** Hyderabad: −₹52.14 per night order before refunds; −₹63.64 after refunds

**Assumption:** Rank city-level night contribution margin per night order under the main cost-sheet treatment; city store cost includes every night-enabled store-night.

**Validation:** PASS (DuckDB vs independent pandas)

**Query file:** `sql\q07_city_night_margin.sql`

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

### Q8: What is the night repeat rate for customers with at least one night order since launch?

**Answer:** 85.72% (7,687 / 8,968 customers)

**Assumption:** Repeat customers are those with at least two delivered night orders; the denominator is customers with one or more.

**Validation:** PASS (DuckDB vs independent pandas)

**Query file:** `sql\q08_night_repeat_rate.sql`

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

### Q9: What is the refund rate (refunded GMV as % of GMV) for night and day orders since launch?

**Answer:** Night: 2.72%; Day: 1.81%

**Assumption:** Refund rate is positive linked refund_amount divided by gross gmv of delivered parent orders in the same night/day period.

**Validation:** PASS (DuckDB vs independent pandas)

**Query file:** `sql\q09_refund_rate.sql`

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

### Q10: How many duplicate order rows did you remove?

**Answer:** 3,702 duplicate rows

**Assumption:** Count extra raw rows beyond the first row for each order_id, after the strict duplicate agreement validation.

**Validation:** PASS (DuckDB vs independent pandas)

**Query file:** `sql\q10_duplicate_rows_removed.sql`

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

### Q11: How many raw rows have timestamps stamped in UTC?

**Answer:** 102,224 raw UTC-stamped rows

**Assumption:** Count raw orders.csv timestamps whose original text ends in Z; no cleaned-data filter is applied.

**Validation:** PASS (DuckDB vs independent pandas)

**Query file:** `sql\q11_raw_utc_rows.sql`

```sql
SELECT COUNT(*) AS raw_utc_timestamp_rows
FROM read_csv('data/raw/orders.csv', all_varchar = true)
WHERE RIGHT(created_at, 1) = 'Z';
```

### Q12: How many night orders per assigned user did free delivery and control place since launch, and what is the % lift?

**Answer:** Free: 0.7467 (n=21,098); control: 0.6501 (n=20,902) night orders per assigned user; lift: 14.85%

**Assumption:** Divide by all assigned users in each group, including users with zero delivered night orders; lift is (free/control - 1) × 100.

**Validation:** PASS (DuckDB vs independent pandas)

**Query file:** `sql\q12_experiment_night_orders_per_user.sql`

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
