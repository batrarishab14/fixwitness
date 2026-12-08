select
    contact_id,
    concat_ws(' ', first_name, last_name) as full_name,
    concat_ws(
        ' ',
        concat_ws(', ', concat_ws(' ', first_name, last_name), company),
        case when city is not null then '(' || city || ')' end
    ) as display_label,
    coalesce(first_name, '') || ' ' || coalesce(last_name, '') as padded_name
from contact
order by contact_id;
