with ticket as (
    select *
    from stg_ticket
),

final as (
    select
        ticket.source_relation,
        ticket.ticket_id,
        ticket.assignee_id,
        max(ticket_updates.valid_starting_at) as last_updated,
        count(*) as total_updates
    from ticket
    left join int_zendesk_updates as ticket_updates
        on ticket_updates.ticket_id = ticket.ticket_id
        and ticket_updates.user_id = ticket.assignee_id
        and ticket_updates.source_relation = ticket.source_relation
    group by 1, 2, 3
)

select *
from final
