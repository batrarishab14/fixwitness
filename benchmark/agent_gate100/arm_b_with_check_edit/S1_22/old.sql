with payments as (
    select * from stg_payments where status = 'success'
),
pivot_and_aggregate_payments_to_order_grain as (
    select
        order_id,
        sum(case when payment_method = 'bank_transfer' then amount else 0 end) as bank_transfer_amount,
        sum(case when payment_method = 'credit_card' then amount else 0 end) as credit_card_amount,
        sum(amount) as total_amount
    from payments
    group by 1
),
orders as (
    select * from stg_orders
),
orders_and_order_payments_joined as (
    select
        orders.order_id,
        orders.customer_id,
        orders.order_date,
        coalesce(p.total_amount, 0) as total_amount,
        coalesce(p.bank_transfer_amount, 0) as bank_transfer_amount,
        coalesce(p.credit_card_amount, 0) as credit_card_amount
    from orders
    left join pivot_and_aggregate_payments_to_order_grain as p on orders.order_id = p.order_id
)
select * from orders_and_order_payments_joined
