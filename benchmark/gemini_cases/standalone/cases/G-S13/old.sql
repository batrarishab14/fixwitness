-- Gemini-written, 11 Dec 2026, labels by reasoning only, no tool run, no tool output seen.
SELECT id, customer_id, SUM(amount) OVER (PARTITION BY customer_id) AS cust_total FROM orders
