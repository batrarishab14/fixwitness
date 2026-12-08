select category, sum(amount) as total, sum(amount) * 100.0 / (select sum(amount) from sales) as pct
from sales group by category order by category
