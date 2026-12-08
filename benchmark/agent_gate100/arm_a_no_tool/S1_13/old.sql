with windowed as (
    select
        account_id,
        seq_no,
        lag(seq_no) over (partition by account_id order by seq_no) as previous_seq_no
    from invoices
),
validation_errors as (
    select * from windowed
    where not(seq_no = previous_seq_no + 1)
)
select * from validation_errors
