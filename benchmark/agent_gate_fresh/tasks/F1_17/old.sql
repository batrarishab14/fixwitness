with order_times as (
    select order_id, customer_id, created_at, shipped_at, status
    from orders
),

localized as (
    select order_id, customer_id, status,
        cast(cast(created_at as timestamp) at time zone 'UTC' at time zone 'America/New_York' as timestamp) as created_local,
        cast(cast(shipped_at as timestamp) at time zone 'UTC' at time zone 'America/New_York' as timestamp) as shipped_local
    from order_times
)

select l.order_id,
       l.customer_id,
       l.status,
       l.created_local,
       l.shipped_local,
       case
           when l.shipped_local is null then 'not shipped'
           when cast(l.shipped_local as date) = cast(l.created_local as date) then 'same day'
           else 'later'
       end as ship_timing
from localized l
left join customers c on c.customer_id = l.customer_id
where c.region is not null or l.status = 'open'
order by l.order_id
