select
    cur.account_id,
    cur.month,
    cur.mrr,
    coalesce(prev.mrr, 0) as prev_mrr,
    cur.mrr - coalesce(prev.mrr, 0) as mrr_change
from monthly_mrr cur
left join monthly_mrr prev
    on prev.account_id = cur.account_id
    and prev.month = cast(cur.month - interval 1 month as date)
order by 1, 2;
