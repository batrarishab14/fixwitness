select status, count(*) from orders group by 1 having count(*) > 2
