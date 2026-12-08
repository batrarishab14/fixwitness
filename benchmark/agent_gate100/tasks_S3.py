SO = "https://stackoverflow.com/questions/"
TASKS = []
def T(i, source, request, schema, old):
    TASKS.append(dict(id=f"S3_{i:02d}", source=source, request=request, schema=schema, old=old.strip()))

U = {"users": {"id": "integer", "email": "text", "name": "text", "created_at": "timestamp"}}
O = {"orders": {"id": "integer", "customer_id": "integer", "order_date": "date", "amount": "double", "status": "text"}}

T(1, SO+"3800551 (Select first row in each GROUP BY group; ROW_NUMBER answer, adapted to dedup by email)",
  "Rewrite this using QUALIFY so it is shorter.", U,
  """select id, email, name, created_at from (
  select u.*, row_number() over (partition by email order by id) as rn from users u
) t where rn = 1""")
T(2, SO+"18932 (How can I remove duplicate rows? MIN(id) GROUP BY answer, as a select)",
  "Simplify this with a window function instead of the join to an aggregate.", U,
  """select u.id, u.email, u.name, u.created_at
from users u join (select min(id) as id from users group by email) m on u.id = m.id""")
T(3, SO+"18932 (dedupe: rows to delete = NOT IN keepers; written as select)",
  "Replace the NOT IN subquery with a NOT EXISTS or anti-join for performance.", U,
  """select * from users where id not in (select min(id) from users group by email)""")
T(4, SO+"121387 (Fetch the row which has the max value for a column; correlated subquery answer)",
  "Rewrite with a window function rather than the correlated subquery.", O,
  """select o.* from orders o
where o.order_date = (select max(o2.order_date) from orders o2 where o2.customer_id = o.customer_id)""")
T(5, SO+"121387 (anti-join self left join answer)",
  "Make this more readable, the self left join is confusing.", O,
  """select o.* from orders o left join orders o2
 on o.customer_id = o2.customer_id and (o.order_date < o2.order_date or (o.order_date = o2.order_date and o.id < o2.id))
where o2.id is null""")
T(6, SO+"2120544 (Calculate a running total in SQL; correlated subquery answer)",
  "Use a window function for the running total.",
  {"payments": {"id": "integer", "paid_on": "date", "amount": "double"}},
  """select p.id, p.paid_on, p.amount,
 (select sum(p2.amount) from payments p2 where p2.paid_on <= p.paid_on) as running_total
from payments p order by p.paid_on, p.id""")
T(7, "https://mode.com/sql-tutorial/sql-window-functions/ (running total by partition, self-join variant)",
  "Replace the self-join with a window function.",
  {"tbl": {"id": "integer", "grp": "text", "ts": "timestamp", "val": "double"}},
  """select a.id, a.grp, a.ts, sum(b.val) as running
from tbl a join tbl b on a.grp = b.grp and b.ts <= a.ts
group by a.id, a.grp, a.ts""")
T(8, SO+"17046204 (boundaries of groups of contiguous sequential numbers; id - row_number island trick)",
  "Simplify this query.",
  {"seq": {"id": "integer"}},
  """with x as (select id, id - row_number() over (order by id) as grp from seq)
select min(id) as start_id, max(id) as end_id, count(*) as n from x group by grp order by start_id""")
T(9, "https://www.red-gate.com/simple-talk/databases/sql-server/t-sql-programming-sql-server/the-sql-of-gaps-and-islands/ (date islands, adapted to DuckDB)",
  "Convert the nested subquery into CTEs.",
  {"logins": {"user_id": "integer", "day": "date"}},
  """select user_id, min(day) as streak_start, max(day) as streak_end, count(*) as days from (
  select user_id, day, day - cast(row_number() over (partition by user_id order by day) as integer) as g from logins
) t group by user_id, g""")
T(10, SO+"1312101 (Find missing numbers / gaps in a sequence; NOT EXISTS answer)",
  "Rewrite using LEAD instead of the NOT EXISTS subquery.",
  {"seq": {"id": "integer"}},
  """select s.id + 1 as gap_start from seq s
where not exists (select 1 from seq s2 where s2.id = s.id + 1)
 and s.id < (select max(id) from seq)""")
T(11, "https://mode.com/blog/finding-user-sessions-sql/ (sessionization with 30-minute inactivity, adapted)",
  "Collapse the CTEs to make this shorter.",
  {"events": {"user_id": "integer", "ts": "timestamp", "event": "text"}},
  """with lagged as (
  select user_id, ts, lag(ts) over (partition by user_id order by ts) as prev_ts from events),
flagged as (
  select user_id, ts, case when prev_ts is null or ts - prev_ts > interval 30 minute then 1 else 0 end as new_session from lagged),
sessions as (
  select user_id, ts, sum(new_session) over (partition by user_id order by ts) as session_id from flagged)
select user_id, session_id, min(ts) as session_start, max(ts) as session_end, count(*) as events
from sessions group by user_id, session_id""")
T(12, "https://mode.com/sql-tutorial/ + common cohort retention pattern (first-activity month cohorts; adapted)",
  "Make this more readable.",
  {"activity": {"user_id": "integer", "activity_date": "date"}},
  """select c.cohort_month, date_diff('month', c.cohort_month, date_trunc('month', a.activity_date)) as month_n,
 count(distinct a.user_id) as users
from (select user_id, date_trunc('month', min(activity_date)) as cohort_month from activity group by user_id) c
join activity a on a.user_id = c.user_id
group by 1, 2 order by 1, 2""")
T(13, "common cohort retention pattern, e.g. https://mode.com/blog/ retention analysis tutorials (self-join D7 retention; adapted)",
  "Rewrite this to avoid the self-join.",
  {"activity": {"user_id": "integer", "activity_date": "date"}},
  """select a.activity_date as day, count(distinct a.user_id) as active,
 count(distinct b.user_id) as retained_d7
from activity a left join activity b on b.user_id = a.user_id and b.activity_date = a.activity_date + 7
group by a.activity_date""")
SUB = {"subscriptions": {"id": "integer", "customer_id": "integer", "plan": "text", "monthly_amount": "double", "start_date": "date", "end_date": "date"}}
T(14, "https://github.com/dbt-labs/mrr-playbook (MRR by month idea; hand-written SQL adapted to a plain table)",
  "Make this faster.", SUB,
  """with months as (select unnest(generate_series(date '2023-01-01', date '2024-12-01', interval 1 month))::date as m)
select m, sum(monthly_amount) as mrr from months join subscriptions s
 on s.start_date <= months.m and (s.end_date is null or s.end_date > months.m)
group by m order by m""")
T(15, "https://github.com/dbt-labs/mrr-playbook (churn definition) / SaaS churn SQL tutorials (NOT IN variant)",
  "Replace the NOT IN with a LEFT JOIN.",
  {"monthly_mrr": {"customer_id": "integer", "month": "date", "mrr": "double"}},
  """select count(*) as churned_customers, sum(mrr) as churned_mrr
from monthly_mrr
where month = date '2024-05-01'
  and customer_id not in (select customer_id from monthly_mrr where month = date '2024-06-01')""")
T(16, SO+"176964 (Select top N per group; correlated count variant)",
  "Rewrite using a window function.",
  {"emp": {"id": "integer", "dept": "text", "salary": "double"}},
  """select e.* from emp e
where (select count(*) from emp e2 where e2.dept = e.dept and e2.salary > e.salary) < 3""")
T(17, "https://use-the-index-luke.com/sql/where-clause/obfuscation/dates (avoid functions on indexed column; DuckDB cast)",
  "Make this index-friendly.",
  {"sales": {"id": "integer", "sale_ts": "timestamp", "amount": "double"}},
  """select id, amount from sales where cast(sale_ts as date) = date '2024-01-15'""")
T(18, "https://mode.com/sql-tutorial/sql-count-distinct/ (COUNT DISTINCT; subquery variant)",
  "Simplify this.", O,
  """select count(*) as buyers from (select distinct customer_id from orders where status = 'paid') t""")
T(19, "https://sqlbolt.com/lesson/select_queries_with_outer_joins (buildings/employees LEFT JOIN ... IS NULL, adapted)",
  "Use NOT EXISTS instead of the left join.",
  {"buildings": {"name": "text", "capacity": "integer"}, "employees": {"id": "integer", "name": "text", "building": "text"}},
  """select b.name from buildings b left join employees e on e.building = b.name where e.id is null""")
T(20, "https://mode.com/sql-tutorial/sql-union/ (UNION of two tables with DISTINCT)",
  "Use UNION ALL, it is faster.",
  {"web_events": {"user_id": "integer", "ts": "timestamp"}, "app_events": {"user_id": "integer", "ts": "timestamp"}},
  """select user_id, ts from web_events union select user_id, ts from app_events""")
T(21, "https://mode.com/sql-tutorial/sql-window-functions/ (percent of total; scalar subquery variant)",
  "Use a window function instead of the scalar subquery.",
  {"sales": {"category": "text", "amount": "double"}},
  """select category, sum(amount) as total, sum(amount) * 100.0 / (select sum(amount) from sales) as pct
from sales group by category order by category""")
