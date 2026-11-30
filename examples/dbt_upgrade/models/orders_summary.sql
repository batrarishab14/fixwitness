select
  customer_id,
  count(*) as n_orders,
  sum(amount_cents) as total_cents,
  sum(amount_cents) / sum(qty) as cents_per_unit,
  amount_cents / qty as first_div,
  string_agg(status, ',' order by order_id) as statuses,
  date_trunc('month', ordered_on) as first_month,
  min(zip) as min_zip,
  max(note) as max_note,
  bool_or(is_gift) as any_gift
from {{ ref('orders') }}
group by customer_id, amount_cents, qty, ordered_on
