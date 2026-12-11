-- Gemini-written, 11 Dec 2026, labels by reasoning only, no tool run, no tool output seen.
SELECT o.customer_id, SUM(o.amount) AS total_amount FROM orders o JOIN addresses a ON a.customer_id = o.customer_id GROUP BY o.customer_id
