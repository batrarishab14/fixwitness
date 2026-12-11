-- Gemini-written, 11 Dec 2026, labels by reasoning only, no tool run, no tool output seen.
SELECT id, CAST(FLOOR(amount * 100 * 0.155) / 100 AS DECIMAL(10,2)) AS fee FROM orders
