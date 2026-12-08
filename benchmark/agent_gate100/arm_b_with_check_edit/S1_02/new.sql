with customers as (
    select id as customer_id, first_name, last_name from raw_customers
),
orders as (
    select id as order_id, user_id as customer_id, order_date, status from raw_orders
),
payments as (
    select id as payment_id, order_id, payment_method, amount / 100 as amount from raw_payments
),
customer_orders as (
    select
        customer_id,
        min(order_date) as first_order,
        max(order_date) as most_recent_order,
        count(order_id) as number_of_orders
    from orders
    group by customer_id
),
final as (
    select
        customers.customer_id, customers.first_name, customers.last_name,
        customer_orders.first_order, customer_orders.most_recent_order,
        customer_orders.number_of_orders,
        (
            select sum(payments.amount)
            from payments
            join orders on payments.order_id = orders.order_id
            where orders.customer_id = customers.customer_id
        ) as customer_lifetime_value
    from customers
    left join customer_orders on customers.customer_id = customer_orders.customer_id
)
select * from final
