SELECT g, CASE WHEN count(v) > 0 THEN avg(coalesce(v, 0)) END AS avg_v FROM t GROUP BY g
