select customer_id, sum(amount) from orders where order_date >= date '2026-01-02' group by customer_id
