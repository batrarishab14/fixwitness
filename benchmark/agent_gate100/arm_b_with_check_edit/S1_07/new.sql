with subscription_periods as (select * from subscription_periods),
months as (select * from util_months),
customers as (
    select
        customer_id,
        date_trunc('month', min(start_date)) as date_month_start,
        date_trunc('month', max(end_date)) as date_month_end
    from subscription_periods
    group by 1
),
customer_months as (
    select customers.customer_id, months.date_month
    from customers
    inner join months
        on months.date_month >= customers.date_month_start
        and months.date_month < customers.date_month_end
),
joined as (
    select
        customer_months.date_month,
        customer_months.customer_id,
        coalesce(subscription_periods.monthly_amount, 0) as mrr,
        coalesce(subscription_periods.monthly_amount, 0) > 0 as is_active,
        min(case when coalesce(subscription_periods.monthly_amount, 0) > 0 then customer_months.date_month end)
            over (partition by customer_months.customer_id) as first_active_month,
        max(case when coalesce(subscription_periods.monthly_amount, 0) > 0 then customer_months.date_month end)
            over (partition by customer_months.customer_id) as last_active_month,
        min(case when coalesce(subscription_periods.monthly_amount, 0) > 0 then customer_months.date_month end)
            over (partition by customer_months.customer_id) = customer_months.date_month as is_first_month,
        max(case when coalesce(subscription_periods.monthly_amount, 0) > 0 then customer_months.date_month end)
            over (partition by customer_months.customer_id) = customer_months.date_month as is_last_month
    from customer_months
    left join subscription_periods
        on customer_months.customer_id = subscription_periods.customer_id
        and customer_months.date_month >= subscription_periods.start_date
        and (customer_months.date_month < subscription_periods.end_date
             or subscription_periods.end_date is null)
)
select * from joined
