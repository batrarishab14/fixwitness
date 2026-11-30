select
  order_id,
  cast(amount_cents as integer) / 100 as dollars_int_div,
  cast(amount_cents as decimal(18,2)) / 100 as dollars_dec,
  amount_cents % 7 as modulo,
  cast(zip as integer) as zip_int,
  coalesce(note, 'missing') as note_c,
  row_number() over (order by amount_cents) as rn_nulls_default,
  row_number() over (order by amount_cents desc) as rn_desc_default,
  date_trunc('week', ordered_on) as wk,
  ordered_on + interval 1 month as plus_month,
  typeof(zip) as zip_type, typeof(is_gift) as gift_type, typeof(note) as note_type,
  typeof(ordered_on) as date_type, typeof(amount_cents) as amt_type
from {{ ref('orders') }}
