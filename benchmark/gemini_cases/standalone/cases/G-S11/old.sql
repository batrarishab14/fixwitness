-- Gemini-written, 11 Dec 2026, labels by reasoning only, no tool run, no tool output seen.
SELECT o.id, c.name, a.city FROM orders o JOIN customers c ON c.id = o.customer_id JOIN addresses a ON a.customer_id = c.id
