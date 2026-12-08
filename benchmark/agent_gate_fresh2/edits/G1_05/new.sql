with ticket_form_history as (
    select *
    from stg_ticket_form_history
)

select
    source_relation,
    ticket_form_id,
    created_at,
    updated_at,
    display_name,
    is_active,
    name,
    row_number() over (partition by ticket_form_id, source_relation order by updated_at desc) as latest_form_index
from ticket_form_history
qualify row_number() over (partition by ticket_form_id, source_relation order by updated_at desc) = 1
