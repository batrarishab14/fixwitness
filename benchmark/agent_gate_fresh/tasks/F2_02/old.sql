with booking_by_owner as (
    select
        manager_id as b_manager_id,
        owner_id as b_owner_id,
        round(sum(closed_amount_this_month)) as bookings_amount_closed_this_month,
        count(*) as total_number_bookings,
        round(sum(amount)) as total_bookings_amount,
        max(amount) as largest_booking
    from opportunity_enhanced
    where status = 'Won'
    group by 1, 2
),
lost_by_owner as (
    select
        manager_id as l_manager_id,
        owner_id as l_owner_id,
        round(sum(closed_amount_this_month)) as lost_amount_this_month,
        count(*) as total_number_lost,
        round(sum(amount)) as total_lost_amount
    from opportunity_enhanced
    where status = 'Lost'
    group by 1, 2
),
pipeline_by_owner as (
    select
        manager_id as p_manager_id,
        owner_id as p_owner_id,
        round(sum(created_amount_this_month)) as pipeline_created_amount_this_month,
        round(sum(amount * probability / 100.0)) as total_pipeline_forecast_amount,
        count(*) as total_number_pipeline
    from opportunity_enhanced
    where status = 'Pipeline'
    group by 1, 2
)
select
    u.user_id as owner_id,
    coalesce(p.p_manager_id, b.b_manager_id, l.l_manager_id) as manager_id,
    b.bookings_amount_closed_this_month,
    b.total_number_bookings,
    b.total_bookings_amount,
    b.largest_booking,
    l.lost_amount_this_month,
    l.total_number_lost,
    l.total_lost_amount,
    p.pipeline_created_amount_this_month,
    p.total_pipeline_forecast_amount,
    p.total_number_pipeline
from sf_user u
left join booking_by_owner b on b.b_owner_id = u.user_id
left join lost_by_owner l on l.l_owner_id = u.user_id
left join pipeline_by_owner p on p.p_owner_id = u.user_id
order by u.user_id;
