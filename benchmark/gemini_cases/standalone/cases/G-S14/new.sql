-- Gemini-written, 11 Dec 2026, labels by reasoning only, no tool run, no tool output seen.
SELECT id, COALESCE(NULLIF(status, ''), 'unknown') AS s FROM orders
