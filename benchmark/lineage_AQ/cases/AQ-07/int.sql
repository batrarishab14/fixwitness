select
    l.lead_id,
    l.channel,
    l.created_date
from {{ ref('stg') }} as l
left join {{ source('raw', 'converted_leads') }} as c
    on l.lead_id = c.lead_id
where c.lead_id is null
