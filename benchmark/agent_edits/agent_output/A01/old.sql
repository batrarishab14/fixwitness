select id, amount from orders where customer not in (select customer from blocked)
