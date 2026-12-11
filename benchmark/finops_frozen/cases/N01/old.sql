SELECT m.month, r.region FROM (VALUES (1),(2),(3),(4),(5),(6),(7),(8),(9),(10),(11),(12)) m(month) JOIN (SELECT DISTINCT region FROM customers) r ON TRUE
