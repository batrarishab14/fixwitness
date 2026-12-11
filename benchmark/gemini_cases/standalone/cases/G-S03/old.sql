-- Gemini-written, 11 Dec 2026, labels by reasoning only, no tool run, no tool output seen.
SELECT id, CAST(amount * 0.155 AS DECIMAL(10,2)) AS fee FROM orders
