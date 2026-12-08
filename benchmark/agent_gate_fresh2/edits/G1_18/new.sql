with ticket_updates as (
    select *
    from int_zendesk_updates
),

ticket as (
    select *
    from stg_ticket
),

ticket_requester as (
    select
        ticket.source_relation,
        ticket.ticket_id,
        ticket.requester_id,
        ticket_updates.valid_starting_at
    from ticket
    left join ticket_updates
        on ticket_updates.ticket_id = ticket.ticket_id
        and ticket_updates.user_id = ticket.requester_id
        and ticket_updates.source_relation = ticket.source_relation
),

final as (
    select distinct
        source_relation,
        ticket_id,
        requester_id,
        max(valid_starting_at) over (partition by source_relation, ticket_id, requester_id) as last_updated,
        count(*) over (partition by source_relation, ticket_id, requester_id) as total_updates
    from ticket_requester
)

select *
from final
