-- Gemini-written, 11 Dec 2026, labels by reasoning only, no tool run, no tool output seen.
SELECT id, amount FROM orders WHERE status IS NOT NULL AND status <> ''
