SELECT COUNT(*) AS delivered_orders
FROM read_parquet('data/processed/orders_clean.parquet');
