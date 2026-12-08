select id, amount
from sales
where sale_ts >= timestamp '2024-01-15 00:00:00'
  and sale_ts < timestamp '2024-01-16 00:00:00'
