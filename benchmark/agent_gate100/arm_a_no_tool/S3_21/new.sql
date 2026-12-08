select category,
       sum(amount) as total,
       sum(amount) * 100.0 / sum(sum(amount)) over () as pct
from sales
group by category
order by category
