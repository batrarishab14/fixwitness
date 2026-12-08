select
    contact_id,
    first_name || ' ' || last_name as full_name,
    first_name || ' ' || last_name || ', ' || company || ' (' || city || ')' as display_label,
    coalesce(first_name, '') || ' ' || coalesce(last_name, '') as padded_name
from contact
order by contact_id;
