-- Gemini-written, 11 Dec 2026, labels by reasoning only, no tool run, no tool output seen.
SELECT id, CASE WHEN status IS NULL OR status = '' THEN 'unknown' ELSE status END AS s FROM orders
