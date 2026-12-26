WITH duplicate_groups AS (
    SELECT order_id, COUNT(*) AS rows_for_id
    FROM read_csv('data/raw/orders.csv', all_varchar = true)
    GROUP BY order_id
    HAVING COUNT(*) > 1
)
SELECT COALESCE(SUM(rows_for_id - 1), 0) AS duplicate_rows_removed
FROM duplicate_groups;
