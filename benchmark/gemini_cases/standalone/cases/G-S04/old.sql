-- Gemini-written, 11 Dec 2026, labels by reasoning only, no tool run, no tool output seen.
SELECT o.customer_id, SUM(o.amount) AS total_amount FROM orders o GROUP BY o.customer_id
