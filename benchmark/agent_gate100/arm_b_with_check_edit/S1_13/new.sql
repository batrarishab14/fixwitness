select
    account_id,
    seq_no,
    lag(seq_no) over (partition by account_id order by seq_no) as previous_seq_no
from invoices
qualify not(seq_no = lag(seq_no) over (partition by account_id order by seq_no) + 1)
