select
  order_id,
  case when amount >= 50 then 'large' else 'small' end as size
from {{ ref('orders') }}
