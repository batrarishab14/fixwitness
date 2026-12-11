-- Gemini-written, 11 Dec 2026, labels by reasoning only, no tool run, no tool output seen.
SELECT o.id, c.name, a.city FROM addresses a JOIN customers c ON c.id = a.customer_id JOIN orders o ON o.customer_id = c.id
