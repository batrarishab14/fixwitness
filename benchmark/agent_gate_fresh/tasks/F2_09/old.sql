with daily as (
    select sale_date, sum(amount) as amount
    from sales_log
    group by sale_date
)
select
    d.sale_date,
    d.amount,
    (select sum(d2.amount) from daily d2 where d2.sale_date <= d.sale_date) as running_total
from daily d
order by d.sale_date;
