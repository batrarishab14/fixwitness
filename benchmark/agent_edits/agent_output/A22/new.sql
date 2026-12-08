SELECT id, v FROM t QUALIFY v = max(v) OVER ()
