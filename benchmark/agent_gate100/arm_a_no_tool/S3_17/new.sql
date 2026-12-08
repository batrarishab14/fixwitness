select id, amount
from sales
where sale_ts >= date '2024-01-15'
  and sale_ts < date '2024-01-16'
