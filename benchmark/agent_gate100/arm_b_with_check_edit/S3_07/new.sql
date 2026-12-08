select id, grp, ts,
  case when grp is null or ts is null then null
       else sum(val) over (partition by grp order by ts range between unbounded preceding and current row) end as running
from tbl
