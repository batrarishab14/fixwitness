select * from orders where customer_id is not null qualify order_date = max(order_date) over (partition by customer_id)
