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
