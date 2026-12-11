-- Gemini-written, 11 Dec 2026, labels by reasoning only, no tool run, no tool output seen.
WITH paid AS (SELECT id, amount FROM orders WHERE status = 'paid') SELECT id, amount FROM paid WHERE amount > 10
