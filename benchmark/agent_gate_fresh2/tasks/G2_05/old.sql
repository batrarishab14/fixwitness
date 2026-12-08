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
final as (
    select
        transaction_type,
        transaction_id,
        source_relation,
        doc_number,
        total_amount,
        current_balance,
        due_date,
        case
            when current_balance != 0 and due_date < current_date then true
            else false
        end as is_overdue,
        case
            when current_balance != 0 and due_date < current_date
            then date_diff('day', due_date, current_date)
            else 0
        end as days_overdue
    from ar_ap
)
select * from final
order by transaction_type, transaction_id
