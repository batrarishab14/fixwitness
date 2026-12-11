SELECT m.month, COALESCE(SUM(o.amount),0) s FROM calendar_months m LEFT JOIN orders o ON month(o.order_date)=m.month GROUP BY m.month
