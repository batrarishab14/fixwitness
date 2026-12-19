select
    channel,
    count(lead_id) as open_leads
from {{ ref('int') }}
group by channel
