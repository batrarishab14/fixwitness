with sales_union as (
    select transaction_id, source_relation, account_id, customer_id, amount
    from sales_receipt_txn
    union all
    select transaction_id, source_relation, account_id, customer_id, amount
    from invoice_txn
),
income_accounts as (
    select account_id, source_relation, account_name, account_type
    from accounts
    where account_type = 'Income'
),
final as (
    select
        cast('sales' as text) as transaction_source,
        sales_union.transaction_id,
        sales_union.source_relation,
        sales_union.account_id,
        income_accounts.account_name,
        sales_union.customer_id,
        customers.fully_qualified_name as customer_name,
        customers.website as customer_website,
        sales_union.amount
    from sales_union
    inner join income_accounts
        on sales_union.account_id = income_accounts.account_id
        and sales_union.source_relation = income_accounts.source_relation
    left join customers
        on customers.customer_id = sales_union.customer_id
        and customers.source_relation = sales_union.source_relation
)
select * from final
order by transaction_source, transaction_id, source_relation
