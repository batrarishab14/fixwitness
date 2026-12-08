select p.id, p.paid_on, p.amount,
 (select sum(p2.amount) from payments p2 where p2.paid_on <= p.paid_on) as running_total
from payments p order by p.paid_on, p.id
