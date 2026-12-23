with customers as (

    select * from {{ ref('stg_customers') }}

),

order_summary as (

    select
        customer_id,
        count(*) as order_count,
        sum(amount) as lifetime_spend,
        min(ordered_at) as first_ordered_at,
        max(ordered_at) as last_ordered_at
    from {{ ref('orders') }}
    group by 1

)

select
    customers.customer_id,
    customers.customer_name,
    customers.email,
    customers.segment,
    order_summary.order_count,
    order_summary.lifetime_spend,
    order_summary.first_ordered_at,
    order_summary.last_ordered_at
from customers
left join order_summary
    on customers.customer_id = order_summary.customer_id
