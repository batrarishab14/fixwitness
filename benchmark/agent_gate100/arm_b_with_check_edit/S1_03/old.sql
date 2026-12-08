with
customers as (
    select id as customer_id, name as customer_name from raw_customers
),
orders as (
    select
        id as order_id, store_id as location_id, customer as customer_id,
        round(subtotal / 100.0, 2) as subtotal,
        round(tax_paid / 100.0, 2) as tax_paid,
        round(order_total / 100.0, 2) as order_total,
        date_trunc('day', ordered_at) as ordered_at
    from raw_orders
),
customer_orders_summary as (
    select
        orders.customer_id,
        count(distinct orders.order_id) as count_lifetime_orders,
        count(distinct orders.order_id) > 1 as is_repeat_buyer,
        min(orders.ordered_at) as first_ordered_at,
        max(orders.ordered_at) as last_ordered_at,
        sum(orders.subtotal) as lifetime_spend_pretax,
        sum(orders.tax_paid) as lifetime_tax_paid,
        sum(orders.order_total) as lifetime_spend
    from orders
    group by 1
),
joined as (
    select
        customers.*,
        customer_orders_summary.count_lifetime_orders,
        customer_orders_summary.first_ordered_at,
        customer_orders_summary.last_ordered_at,
        customer_orders_summary.lifetime_spend_pretax,
        customer_orders_summary.lifetime_tax_paid,
        customer_orders_summary.lifetime_spend,
        case when customer_orders_summary.is_repeat_buyer then 'returning' else 'new' end as customer_type
    from customers
    left join customer_orders_summary on customers.customer_id = customer_orders_summary.customer_id
)
select * from joined
