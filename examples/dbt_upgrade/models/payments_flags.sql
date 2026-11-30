select p.*,
  typeof(paid_at) as paid_at_type, typeof(big_ref) as big_ref_type, typeof(flag) as flag_type,
  typeof(pct) as pct_type, typeof(code) as code_type, typeof(amount) as amount_type,
  amount * 100 as amount_x100,
  sum(amount) over () as total,
  lead(amount) over (order by amount) as next_amount,
  row_number() over (order by method) as rn_method
from {{ ref('payments') }} p
