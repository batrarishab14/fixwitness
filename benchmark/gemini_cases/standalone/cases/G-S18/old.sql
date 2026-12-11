-- Gemini-written, 11 Dec 2026, labels by reasoning only, no tool run, no tool output seen.
SELECT customer_id, SUM(amount) FILTER (WHERE status = 'paid') AS paid_sum FROM orders GROUP BY customer_id
