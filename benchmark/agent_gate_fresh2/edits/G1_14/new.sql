with transactions as (
    select *
    from stg_transaction
),

tender_transactions as (
    select *
    from stg_tender_transaction
),

joined as (
    select
        transactions.*,
        tender_transactions.payment_method,
        parent_transactions.created_timestamp as parent_created_timestamp,
        parent_transactions.kind as parent_kind,
        parent_transactions.amount as parent_amount,
        parent_transactions.status as parent_status
    from transactions
    left join tender_transactions
        on transactions.transaction_id = tender_transactions.transaction_id
        and transactions.source_relation = tender_transactions.source_relation
    left join transactions as parent_transactions
        on transactions.parent_id = parent_transactions.transaction_id
        and transactions.source_relation = parent_transactions.source_relation
),

exchange_rate_value as (
    select
        *,
        coalesce(cast(nullif(receipt_exchange_rate, '') as double), 1) as exchange_rate
    from joined
),

exchange_rate as (
    select
        *,
        exchange_rate * amount as currency_exchange_calculated_amount
    from exchange_rate_value
)

select *
from exchange_rate
