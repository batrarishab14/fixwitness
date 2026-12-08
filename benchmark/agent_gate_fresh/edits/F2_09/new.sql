with daily as (
    select sale_date, sum(amount) as amount
    from sales_log
    group by sale_date
)
select
    d.sale_date,
    d.amount,
    case
        when d.sale_date is null then null
        else sum(d.amount) over (
            order by d.sale_date nulls last
            rows between unbounded preceding and current row
        )
    end as running_total
from daily d
order by d.sale_date;
