select status, sum(case when amount > 100 then 1 else 0 end) as big_orders from orders group by status
