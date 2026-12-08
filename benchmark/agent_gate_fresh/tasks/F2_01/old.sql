with daily as (
    select
        ds.date_day,
        ds.account_id,
        sum(case when bt.type in ('charge', 'payment') then bt.amount else 0 end) as sales_amount,
        sum(case when bt.type in ('payment_refund', 'refund') then bt.amount else 0 end) as refunds_amount,
        sum(case when bt.type = 'adjustment' then bt.amount else 0 end) as adjustments_amount,
        sum(case when bt.type = 'payout' then bt.fee * -1.0 else 0 end) as payout_fee_amount,
        sum(case when bt.type in ('charge', 'payment') then 1 else 0 end) as sales_count,
        sum(case when bt.type = 'payout' then 1 else 0 end) as payouts_count,
        count(distinct case when bt.type = 'adjustment' then bt.id end) as adjustments_count
    from date_spine ds
    left join balance_transaction bt
        on cast(bt.created_at as date) = ds.date_day
        and bt.account_id = ds.account_id
    group by 1, 2
)
select
    date_day,
    account_id,
    coalesce(sales_amount, 0) as sales_amount,
    coalesce(refunds_amount, 0) as refunds_amount,
    coalesce(adjustments_amount, 0) as adjustments_amount,
    coalesce(payout_fee_amount, 0) as payout_fee_amount,
    coalesce(sales_count, 0) as sales_count,
    coalesce(payouts_count, 0) as payouts_count,
    coalesce(adjustments_count, 0) as adjustments_count
from daily
order by date_day, account_id;
