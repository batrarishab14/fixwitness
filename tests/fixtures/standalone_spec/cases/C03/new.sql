SELECT id, CASE WHEN amount IS NULL THEN 0 ELSE amount END AS amt FROM orders
