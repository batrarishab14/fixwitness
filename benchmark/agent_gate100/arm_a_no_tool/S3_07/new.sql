select id, grp, ts, sum(val) over (partition by grp order by ts range between unbounded preceding and current row) as running from tbl
