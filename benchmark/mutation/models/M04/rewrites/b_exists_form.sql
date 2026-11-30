-- rewrite: months computed from year/month arithmetic instead of datediff
with cohorts as (
    select user_id, date_trunc('month', signup_date) as cohort_month from users
),
sizes as (select cohort_month, count(*) as cohort_size from cohorts group by 1),
act as (
    select c.cohort_month,
           (year(e.event_date) - year(c.cohort_month)) * 12 + (month(e.event_date) - month(c.cohort_month)) as month_number,
           count(distinct c.user_id) as active_users
    from events e
    join cohorts c on c.user_id = e.user_id
    group by 1, 2
)
select act.cohort_month, act.month_number, sizes.cohort_size, act.active_users,
       round(100.0 * act.active_users / sizes.cohort_size, 1) as retention_pct
from sizes join act on act.cohort_month = sizes.cohort_month
