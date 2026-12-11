-- Gemini-written, 11 Dec 2026, labels by reasoning only, no tool run, no tool output seen.
SELECT o.id, o.amount FROM orders o JOIN customers c ON c.id = o.customer_id WHERE c.region = 'r1'
