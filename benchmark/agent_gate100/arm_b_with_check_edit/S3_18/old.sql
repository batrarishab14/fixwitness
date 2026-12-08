select count(*) as buyers from (select distinct customer_id from orders where status = 'paid') t
