select region, amt
from (
    select region, amt, max(amt) over (partition by region) as m
    from sales
) s
where region is not null
  and amt = m
