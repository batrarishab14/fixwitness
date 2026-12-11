WITH recent AS (SELECT * FROM orders WHERE order_date >= DATE '2025-01-01') SELECT status, COUNT(*) n FROM recent GROUP BY status
