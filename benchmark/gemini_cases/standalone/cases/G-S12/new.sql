-- Gemini-written, 11 Dec 2026, labels by reasoning only, no tool run, no tool output seen.
SELECT id, amount FROM (SELECT id, amount FROM orders WHERE status = 'paid') sub WHERE amount > 10
