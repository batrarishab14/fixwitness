-- title: monthly signup-cohort retention
with cohorts as (
    select user_id, date_trunc('month', signup_date) as cohort_month
    from users
),
cohort_sizes as (
    select cohort_month, count(*) as cohort_size
    from cohorts
    group by cohort_month
),
activity as (
    select
        c.cohort_month,
        datediff('month', c.cohort_month, date_trunc('month', e.event_date)) as month_number,
        count(distinct e.user_id) as active_users
    from cohorts c
    join events e on e.user_id = c.user_id
    group by 1, 2
)
select
    a.cohort_month,
    a.month_number,
    s.cohort_size,
    a.active_users,
    round(100.0 * a.active_users / s.cohort_size, 1) as retention_pct
from activity a
join cohort_sizes s on s.cohort_month = a.cohort_month
