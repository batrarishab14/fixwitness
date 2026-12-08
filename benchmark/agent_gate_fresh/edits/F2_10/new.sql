with with_prev as (
    select
        account_id,
        month,
        mrr,
        lag(month) over (partition by account_id order by month) as prev_month,
        lag(mrr) over (partition by account_id order by month) as prev_mrr_raw
    from monthly_mrr
),
matched as (
    select
        account_id,
        month,
        mrr,
        case
            when prev_month = cast(month - interval 1 month as date) then prev_mrr_raw
        end as prev_mrr_matched
    from with_prev
)
select
    account_id,
    month,
    mrr,
    coalesce(prev_mrr_matched, 0) as prev_mrr,
    mrr - coalesce(prev_mrr_matched, 0) as mrr_change
from matched
order by 1, 2;
