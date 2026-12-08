SELECT g, score, rank() OVER w AS r FROM t WINDOW w AS (PARTITION BY g ORDER BY score DESC)
