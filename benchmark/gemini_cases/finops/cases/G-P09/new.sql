WITH recent AS (SELECT id, amount FROM orders WHERE order_date >= DATE '2024-01-01') SELECT SUM(amount) FROM recent
