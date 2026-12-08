with ar_ap as (
    select
        'bill' as transaction_type,
        transaction_id,
        source_relation,
        doc_number,
        total_amount,
        current_balance,
        due_date
    from bills
    union all
    select
        'invoice' as transaction_type,
        transaction_id,
        source_relation,
        doc_number,
        total_amount,
        current_balance,
        due_date
    from invoices
),
flagged as (
    select
        *,
        coalesce(current_balance != 0 and due_date < current_date, false) as is_overdue
    from ar_ap
)
select
    transaction_type,
    transaction_id,
    source_relation,
    doc_number,
    total_amount,
    current_balance,
    due_date,
    is_overdue,
    case when is_overdue then date_diff('day', due_date, current_date) else 0 end as days_overdue
from flagged
order by transaction_type, transaction_id
