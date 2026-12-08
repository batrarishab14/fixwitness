WITH lookup(c) AS (VALUES ('a'), ('b'), ('c'))
SELECT t.c
FROM t
LEFT JOIN lookup ON t.c = lookup.c
WHERE lookup.c IS NOT NULL OR t.c IS NULL
