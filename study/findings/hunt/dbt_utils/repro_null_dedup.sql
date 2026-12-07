-- run as a dbt model on dbt-duckdb with dbt-utils (any of 1.1.1, 1.3.3, 1.4.2, main 667bd8d)
-- expected 3 rows (one per id); actual 2: the row for id 2 (amt is NULL) is dropped
with t as (select * from (values (1,'a',10),(1,'a',10),(2,'b',null),(3,'b',5),(3,'c',7)) v(id,cat,amt))
select * from ({{ dbt_utils.deduplicate('t', 'id', 'amt desc') }}) d
