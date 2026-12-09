select sum(coalesce(amount, 0)) as total from payments
