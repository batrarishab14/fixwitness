-- rewrite: join key made explicit with a coalesce sentinel, CTEs renamed
with priced as (
    select s.warehouse, s.qty, s.qty * r.rate_per_unit as cost
    from shipments s
    inner join carrier_rates r
      on coalesce(r.carrier, '<none>') = coalesce(s.carrier, '<none>')
    where s.qty >= 1
)
select warehouse, count(*) as shipments, sum(qty) as units, round(sum(cost), 2) as shipping_cost
from priced
group by warehouse
