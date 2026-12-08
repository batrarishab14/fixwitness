select customer_id,
  coalesce(email, 'unknown') as email_clean,
  case when coalesce(trim(country), '') = '' then 'n/a' else upper(country) end as country_clean,
  coalesce(nullif(trim(name), ''), name, 'anon') as display_name
from customers
