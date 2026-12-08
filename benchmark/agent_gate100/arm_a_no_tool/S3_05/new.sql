select * from orders qualify customer_id is null or order_date is null or row_number() over (partition by customer_id order by order_date desc nulls last, id desc) = 1
