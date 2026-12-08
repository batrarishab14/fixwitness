with orders as (
    select id as order_id, user_id as customer_id, order_date, status from raw_orders
),
payments as (
    select id as payment_id, order_id, payment_method, amount / 100 as amount from raw_payments
),
order_payments as (
    select
        order_id,
        coalesce(sum(amount) filter (where payment_method = 'credit_card'), 0) as credit_card_amount,
        coalesce(sum(amount) filter (where payment_method = 'coupon'), 0) as coupon_amount,
        coalesce(sum(amount) filter (where payment_method = 'bank_transfer'), 0) as bank_transfer_amount,
        coalesce(sum(amount) filter (where payment_method = 'gift_card'), 0) as gift_card_amount,
        sum(amount) as total_amount
    from payments
    group by order_id
),
final as (
    select
        orders.order_id, orders.customer_id, orders.order_date, orders.status,
        order_payments.credit_card_amount, order_payments.coupon_amount,
        order_payments.bank_transfer_amount, order_payments.gift_card_amount,
        order_payments.total_amount as amount
    from orders
    left join order_payments on orders.order_id = order_payments.order_id
)
select * from final
