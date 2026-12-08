select status, count(*) filter (where amount > 100) as big_orders from orders group by status
