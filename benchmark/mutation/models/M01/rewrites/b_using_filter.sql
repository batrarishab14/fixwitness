-- rewrite: join USING, status filter written positively with a FILTER-free CASE-less form
select
    customer_id,
    lower(first_name) as first_name,
    min(order_date) as first_order,
    max(order_date) as most_recent_order,
    count(order_id) as number_of_orders,
    coalesce(sum(amount), 0) as lifetime_value
from (
    select c.customer_id, c.first_name, o.order_id, o.order_date, p.amount
    from customers c
    left join (
        select order_id, customer_id, order_date from orders
        where not (lower(coalesce(status, '')) = 'returned' or lower(coalesce(status, '')) = 'return_pending')
    ) o using (customer_id)
    left join (select order_id, sum(amount_cents) / 100.0 as amount from payments group by 1) p using (order_id)
) t
group by customer_id, lower(first_name)
