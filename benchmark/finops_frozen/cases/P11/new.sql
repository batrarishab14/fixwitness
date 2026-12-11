WITH recent AS (SELECT * FROM orders) SELECT status, COUNT(*) n FROM recent GROUP BY status
