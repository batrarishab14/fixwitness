-- Gemini-written, 11 Dec 2026, labels by reasoning only, no tool run, no tool output seen.
SELECT c.id FROM customers c WHERE c.id IN (SELECT o.customer_id FROM orders o)
