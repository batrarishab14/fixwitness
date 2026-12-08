select
    c.customer_id,
    c.billing_address_id,
    c.first_name || ' ' || c.last_name as full_name,
    concat(a.line1, a.line2) as address_line,
    a.line1 || ', ' || a.city || ' ' || a.postal_code as short_address,
    coalesce(a.country, 'n/a') as country
from customers c
left join addresses a
    on a.address_id = c.billing_address_id
order by c.customer_id
