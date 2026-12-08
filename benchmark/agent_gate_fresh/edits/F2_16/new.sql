select
    oh.order_id,
    ol.sku,
    p.category,
    ol.qty * ol.unit_price as line_total
from order_header oh
join order_line ol using (order_id)
left join product p using (sku)
where oh.order_date >= date '2026-01-01'
order by 1, 2;
