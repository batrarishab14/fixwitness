select
    t.ticket_id,
    t.customer_tier,
    t.created_date,
    e.escalation_id
from {{ ref('stg') }} as t
left join {{ source('raw', 'escalations') }} as e
    on t.ticket_id = e.ticket_id
    and e.severity = 'critical'
