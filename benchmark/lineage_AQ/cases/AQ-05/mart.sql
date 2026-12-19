select
    customer_tier,
    count(ticket_id) as total_tickets,
    count(escalation_id) as critical_escalations
from {{ ref('int') }}
group by customer_tier
