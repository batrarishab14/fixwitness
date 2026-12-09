select order_id, sum(amount) as paid from payments where reversed = false group by order_id
