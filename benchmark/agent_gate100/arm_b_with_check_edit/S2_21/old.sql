select customer_id,
  case when email is not null then email else 'unknown' end as email_clean,
  case when country is null then 'n/a' when trim(country) = '' then 'n/a' else upper(country) end as country_clean,
  coalesce(nullif(trim(name), ''), name, 'anon') as display_name
from customers
