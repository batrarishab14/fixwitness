select a.id, a.grp, a.ts, sum(b.val) as running
from tbl a join tbl b on a.grp = b.grp and b.ts <= a.ts
group by a.id, a.grp, a.ts
