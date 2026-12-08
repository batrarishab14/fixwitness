select p.id, p.paid_on, p.amount, sum(p.amount) over (order by p.paid_on range between unbounded preceding and current row) as running_total from payments p order by p.paid_on, p.id
