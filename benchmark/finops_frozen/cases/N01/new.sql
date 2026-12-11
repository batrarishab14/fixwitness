SELECT m.month, r.region FROM calendar_months m CROSS JOIN (SELECT DISTINCT region FROM customers) r
