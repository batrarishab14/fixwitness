-- Gemini-written, 11 Dec 2026, labels by reasoning only, no tool run, no tool output seen.
WITH g AS (SELECT customer_id, SUM(amount) AS cust_total FROM orders GROUP BY customer_id) SELECT o.id, o.customer_id, g.cust_total FROM orders o JOIN g ON o.customer_id IS NOT DISTINCT FROM g.customer_id
