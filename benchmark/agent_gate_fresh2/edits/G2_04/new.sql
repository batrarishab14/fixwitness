with sales_union as (
    select transaction_id, source_relation, account_id, customer_id, amount
    from sales_receipt_txn
    union all
    select transaction_id, source_relation, account_id, customer_id, amount
    from invoice_txn
),
income_accounts as (
    select account_id, source_relation, account_name
    from accounts
    where account_type = 'Income'
)
select
    cast('sales' as text) as transaction_source,
    s.transaction_id,
    s.source_relation,
    s.account_id,
    ia.account_name,
    s.customer_id,
    c.fully_qualified_name as customer_name,
    c.website as customer_website,
    s.amount
from sales_union as s
inner join income_accounts as ia
    on ia.account_id = s.account_id
    and ia.source_relation = s.source_relation
left join customers as c
    on c.customer_id = s.customer_id
    and c.source_relation = s.source_relation
order by transaction_source, transaction_id, source_relation
