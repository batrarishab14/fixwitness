-- Gemini-written, 11 Dec 2026, labels by reasoning only, no tool run, no tool output seen.
SELECT o.id, o.amount FROM orders o LEFT JOIN customers c ON c.id = o.customer_id AND c.region = 'r1'
