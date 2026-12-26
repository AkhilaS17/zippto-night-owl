SELECT COUNT(*) AS raw_utc_timestamp_rows
FROM read_csv('data/raw/orders.csv', all_varchar = true)
WHERE RIGHT(created_at, 1) = 'Z';
