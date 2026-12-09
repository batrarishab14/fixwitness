select order_id, sum(amount) as paid from payments where coalesce(reversed, false) = false group by order_id
