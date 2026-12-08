with months as (select unnest(generate_series(date '2023-01-01', date '2024-12-01', interval 1 month))::date as m)
select m, sum(monthly_amount) as mrr from months join subscriptions s
 on s.start_date <= months.m and (s.end_date is null or s.end_date > months.m)
group by m order by m
