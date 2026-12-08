select o.id from orders o where exists (select 1 from returns r where r.order_id = o.id)
