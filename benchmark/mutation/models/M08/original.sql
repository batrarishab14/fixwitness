-- title: shipping cost per warehouse; a NULL carrier means "unassigned" and has its own rate row
select
    s.warehouse,
    count(*) as shipments,
    sum(s.qty) as units,
    round(sum(s.qty * r.rate_per_unit), 2) as shipping_cost
from shipments s
join carrier_rates r on r.carrier is not distinct from s.carrier
where s.qty > 0
group by s.warehouse
