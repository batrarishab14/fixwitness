-- rewrite: cohort size derived in the same CTE with a window, names changed
with u as (
    select user_id, date_trunc('month', signup_date) as cm from users
),
sized as (
    select user_id, cm, count(*) over (partition by cm) as sz from u
),
act as (
    select s.cm, s.sz, date_diff('month', s.cm, date_trunc('month', e.event_date)) as mn,
           count(distinct s.user_id) as au
    from sized s
    inner join events e on e.user_id = s.user_id
    group by s.cm, s.sz, mn
)
select cm as cohort_month, mn as month_number, sz as cohort_size, au as active_users,
       round(100.0 * au / sz, 1) as retention_pct
from act
