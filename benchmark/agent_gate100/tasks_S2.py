O = dict(order_id='integer', customer_id='integer', status='text', amount='double', order_date='date')
C = dict(customer_id='integer', name='text', email='text', country='text', created_at='timestamp')
E = dict(event_id='integer', user_id='integer', url='text', ts='timestamp', score='double')
DU = "dbt-utils macros/"
DE = "dbt-expectations macros/"
DA = "dbt-audit-helper macros/"
_c = " (Jinja compiled by hand, ref() replaced by plain table name)"
TASKS = [
dict(id='S2_01', source=DU+"sql/deduplicate.sql (default/postgres branch) /tmp/src/dbt-utils"+_c,
 request="Use QUALIFY instead of the wrapping subquery.",
 schema={'orders': O},
 old="""select * from (
  select *, row_number() over (partition by customer_id order by order_date desc) as rn
  from orders
) t
where t.rn = 1"""),
dict(id='S2_02', source=DU+"generic_tests/relationships_where.sql /tmp/src/dbt-utils"+_c,
 request="Replace the left join with NOT EXISTS.",
 schema={'orders': O, 'customers': C},
 old="""with left_table as (
  select customer_id as id from orders where customer_id is not null and status <> 'cancelled'
),
right_table as (
  select customer_id as id from customers where country is not null
),
exceptions as (
  select left_table.id as id
  from left_table
  left join right_table on left_table.id = right_table.id
  where right_table.id is null
)
select * from exceptions"""),
dict(id='S2_03', source=DU+"generic_tests/unique_combination_of_columns.sql /tmp/src/dbt-utils"+_c,
 request="Rewrite this with a window function instead of GROUP BY/HAVING.",
 schema={'orders': O},
 old="""select customer_id, order_date, count(*) as n_records
from orders
group by customer_id, order_date
having count(*) > 1"""),
dict(id='S2_04', source=DA+"compare_queries.sql / compare_row_counts.sql (EXCEPT form) /tmp/src/dbt-audit-helper"+_c,
 request="Rewrite the diff as a full outer join on all columns so it is a single pass.",
 schema={'orders': O, 'orders_new': O},
 old="""select 'only_in_a' as side, * from (select * from orders except select * from orders_new) a
union all
select 'only_in_b' as side, * from (select * from orders_new except select * from orders) b"""),
dict(id='S2_05', source=DU+"generic_tests/recency.sql /tmp/src/dbt-utils"+_c,
 request="Simplify this; it has too many CTEs.",
 schema={'orders': O},
 old="""with recency as (
  select max(order_date) as most_recent from orders
),
threshold as (
  select current_date - interval 7 day as cutoff
)
select recency.most_recent, threshold.cutoff
from recency cross join threshold
where recency.most_recent < threshold.cutoff"""),
dict(id='S2_06', source=DU+"sql/pivot.sql /tmp/src/dbt-utils"+_c,
 request="Use the FILTER clause instead of CASE WHEN inside the sums.",
 schema={'orders': O},
 old="""select
  customer_id,
  sum(case when status = 'completed' then amount else 0 end) as completed,
  sum(case when status = 'returned' then amount else 0 end) as returned,
  sum(case when status = 'placed' then amount else 0 end) as placed
from orders
group by customer_id"""),
dict(id='S2_07', source=DU+"sql/unpivot.sql /tmp/src/dbt-utils"+_c,
 request="Use DuckDB's UNPIVOT instead of the UNION ALL.",
 schema={'t': dict(id='integer', a='double', b='double', c='double')},
 old="""select id, 'a' as field_name, a as value from t
union all
select id, 'b' as field_name, b as value from t
union all
select id, 'c' as field_name, c as value from t"""),
dict(id='S2_08', source="DuckDB docs, QUALIFY clause / top-N per group, https://duckdb.org/docs/sql/query_syntax/qualify",
 request="Use arg_max to get the latest order per customer instead of the window function.",
 schema={'orders': O},
 old="""select order_id, customer_id, amount
from orders
qualify row_number() over (partition by customer_id order by order_date desc) = 1"""),
dict(id='S2_09', source="PostgreSQL wiki 'Don't Do This' NOT IN, https://wiki.postgresql.org/wiki/Don%27t_Do_This#Don.27t_use_NOT_IN",
 request="Replace NOT IN with NOT EXISTS so it can use an anti join.",
 schema={'orders': O, 'customers': C},
 old="""select c.customer_id, c.name
from customers c
where c.customer_id not in (select o.customer_id from orders o)"""),
dict(id='S2_10', source=DU+"sql/safe_divide.sql /tmp/src/dbt-utils"+_c,
 request="Use NULLIF instead of the CASE expression.",
 schema={'t': dict(id='integer', num='double', den='double')},
 old="""select id, case when den = 0 then null else num / den end as ratio from t"""),
dict(id='S2_11', source=DU+"web/get_url_host.sql /tmp/src/dbt-utils"+_c,
 request="Use regexp_extract to get the host instead of nested split_part/replace.",
 schema={'events': E},
 old="""select event_id,
  split_part(replace(replace(replace(url, 'https://', ''), 'http://', ''), 'www.', ''), '/', 1) as host
from events"""),
dict(id='S2_12', source=DU+"web/get_url_parameter.sql /tmp/src/dbt-utils"+_c,
 request="Clean this up using regexp_extract.",
 schema={'events': E},
 old="""select event_id,
  nullif(split_part(split_part(url, 'utm_source=', 2), '&', 1), '') as utm_source
from events"""),
dict(id='S2_13', source=DU+"sql/date_spine.sql / generate_series.sql /tmp/src/dbt-utils"+_c+"; DuckDB docs https://duckdb.org/docs/sql/functions/list#range-functions",
 request="Use range() instead of generate_series().",
 schema={'orders': O},
 old="""select cast(d as date) as date_day
from generate_series(date '2024-01-01', date '2024-01-31', interval 1 day) as t(d)"""),
dict(id='S2_14', source=DU+"sql/width_bucket.sql /tmp/src/dbt-utils"+_c,
 request="Replace the width_bucket arithmetic with a CASE-free version using floor().",
 schema={'orders': O},
 old="""select order_id, amount,
  case when amount < 0 then 0
       when amount >= 100 then 11
       else cast(amount / 10 as integer) + 1 end as bucket
from orders"""),
dict(id='S2_15', source=DE+"math/median.sql, percentile_cont.sql /tmp/src/dbt-expectations"+_c,
 request="Use the median() aggregate instead of quantile_cont.",
 schema={'orders': O},
 old="""select customer_id, quantile_cont(amount, 0.5) as median_amount
from orders
group by customer_id"""),
dict(id='S2_16', source=DU+"generic_tests/sequential_values.sql /tmp/src/dbt-utils"+_c,
 request="Rewrite using a self join instead of lag().",
 schema={'orders': O},
 old="""with windowed as (
  select order_id, lag(order_id) over (order by order_id) as previous_order_id
  from orders
)
select * from windowed
where order_id <> previous_order_id + 1"""),
dict(id='S2_17', source=DU+"generic_tests/mutually_exclusive_ranges.sql /tmp/src/dbt-utils"+_c,
 request="Make this shorter.",
 schema={'r': dict(customer_id='integer', lower_bound='date', upper_bound='date')},
 old="""with windowed as (
  select customer_id, lower_bound, upper_bound,
    lead(lower_bound) over (partition by customer_id order by lower_bound, upper_bound) as next_lower_bound,
    row_number() over (partition by customer_id order by lower_bound desc, upper_bound desc) = 1 as is_last_record
  from r
),
calc as (
  select *,
    coalesce(lower_bound <= upper_bound, false) as lower_bound_lte_upper_bound,
    coalesce(upper_bound <= next_lower_bound, is_last_record, false) as upper_bound_lte_next_lower_bound
  from windowed
)
select * from calc
where not (lower_bound_lte_upper_bound and upper_bound_lte_next_lower_bound)"""),
dict(id='S2_18', source="PostgreSQL tutorial, UNION/INTERSECT, https://www.postgresql.org/docs/current/queries-union.html",
 request="Replace INTERSECT with an INNER JOIN.",
 schema={'orders': O, 'customers': C},
 old="""select customer_id from orders where status = 'completed'
intersect
select customer_id from customers where country = 'US'"""),
dict(id='S2_19', source="PostgreSQL tutorial, UNION/INTERSECT, https://www.postgresql.org/docs/current/queries-union.html",
 request="Switch UNION to UNION ALL, we don't need the dedup overhead.",
 schema={'orders': O, 'customers': C},
 old="""select customer_id from orders where amount > 100
union
select customer_id from customers where created_at >= timestamp '2024-01-01'"""),
dict(id='S2_20', source="DuckDB docs, date functions, https://duckdb.org/docs/sql/functions/date",
 request="Use date_trunc instead of strftime/cast for the monthly bucket.",
 schema={'orders': O},
 old="""select cast(strftime(order_date, '%Y-%m-01') as date) as month, count(*) as n, sum(amount) as total
from orders
where status <> 'cancelled'
group by 1
order by 1"""),
dict(id='S2_21', source=DE+"schema_tests/column_values_basic/expect_column_values_to_not_be_null / expression_is_true; dbt-utils not_empty_string.sql /tmp/src"+_c,
 request="Simplify the CASE/COALESCE logic.",
 schema={'customers': C},
 old="""select customer_id,
  case when email is not null then email else 'unknown' end as email_clean,
  case when country is null then 'n/a' when trim(country) = '' then 'n/a' else upper(country) end as country_clean,
  coalesce(nullif(trim(name), ''), name, 'anon') as display_name
from customers"""),
dict(id='S2_22', source="DuckDB docs, QUALIFY/top-N, https://duckdb.org/docs/sql/query_syntax/qualify ; PostgreSQL wiki Top-N per group",
 request="Use rank() so we get the top 3 orders per customer in a single QUALIFY, no subquery.",
 schema={'orders': O},
 old="""select order_id, customer_id, amount from (
  select *, row_number() over (partition by customer_id order by amount desc) as rn
  from orders
) x
where rn <= 3"""),
]
