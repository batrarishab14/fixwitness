with opp_by_owner_status as (
    select
        manager_id,
        owner_id,
        status,
        round(sum(closed_amount_this_month)) as closed_amount_this_month,
        count(*) as opp_count,
        round(sum(amount)) as total_amount,
        max(amount) as max_amount,
        round(sum(created_amount_this_month)) as created_amount_this_month,
        round(sum(amount * probability / 100.0)) as forecast_amount
    from opportunity_enhanced
    where status in ('Won', 'Lost', 'Pipeline')
    group by manager_id, owner_id, status
)
select
    u.user_id as owner_id,
    coalesce(p.manager_id, b.manager_id, l.manager_id) as manager_id,
    b.closed_amount_this_month as bookings_amount_closed_this_month,
    b.opp_count as total_number_bookings,
    b.total_amount as total_bookings_amount,
    b.max_amount as largest_booking,
    l.closed_amount_this_month as lost_amount_this_month,
    l.opp_count as total_number_lost,
    l.total_amount as total_lost_amount,
    p.created_amount_this_month as pipeline_created_amount_this_month,
    p.forecast_amount as total_pipeline_forecast_amount,
    p.opp_count as total_number_pipeline
from sf_user u
left join opp_by_owner_status b on b.owner_id = u.user_id and b.status = 'Won'
left join opp_by_owner_status l on l.owner_id = u.user_id and l.status = 'Lost'
left join opp_by_owner_status p on p.owner_id = u.user_id and p.status = 'Pipeline'
order by u.user_id;
