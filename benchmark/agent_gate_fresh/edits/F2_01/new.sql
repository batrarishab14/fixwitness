with daily as (
    select
        ds.date_day,
        ds.account_id,
        sum(bt.amount) filter (where bt.type in ('charge', 'payment')) as sales_amount,
        sum(bt.amount) filter (where bt.type in ('payment_refund', 'refund')) as refunds_amount,
        sum(bt.amount) filter (where bt.type = 'adjustment') as adjustments_amount,
        sum(bt.fee * -1.0) filter (where bt.type = 'payout') as payout_fee_amount,
        count(*) filter (where bt.type in ('charge', 'payment')) as sales_count,
        count(*) filter (where bt.type = 'payout') as payouts_count,
        count(distinct bt.id) filter (where bt.type = 'adjustment') as adjustments_count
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
