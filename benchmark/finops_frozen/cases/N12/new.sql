SELECT m.month, COALESCE(SUM(o.amount),0) s FROM calendar_months m LEFT JOIN orders o ON m.month=month(o.order_date) GROUP BY m.month
