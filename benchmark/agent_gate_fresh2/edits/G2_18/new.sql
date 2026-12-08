select
    i.item_id,
    i.item_name,
    count(li.line_id) as lines_2024
from items i
inner join line_items li
    on li.item_id = i.item_id
where li.line_date >= date '2024-01-01'
group by i.item_id, i.item_name
order by i.item_id
