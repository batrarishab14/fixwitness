-- Gemini-written, 11 Dec 2026, labels by reasoning only, no tool run, no tool output seen.
SELECT customer_id, SUM(CASE WHEN status = 'paid' THEN amount END) AS paid_sum FROM orders GROUP BY customer_id
