-- Gemini-written, 11 Dec 2026, labels by reasoning only, no tool run, no tool output seen.
SELECT id FROM orders WHERE NOT (status = 'void' OR amount <= 0)
