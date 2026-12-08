select
    source_relation,
    ticket_id,
    count(value) as group_stations_count
from int_zendesk_updates
where field_name = 'group_id'
group by 1, 2
