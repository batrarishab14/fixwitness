-- rewrite: NULL-safe equality spelled out with OR
select s.warehouse, count(*) as shipments, sum(s.qty) as units,
       round(sum(s.qty * r.rate_per_unit), 2) as shipping_cost
from carrier_rates r
join shipments s on (r.carrier = s.carrier) or (r.carrier is null and s.carrier is null)
where s.qty > 0
group by 1
