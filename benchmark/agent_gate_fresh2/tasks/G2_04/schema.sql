create table sales_receipt_txn (transaction_id integer, source_relation text, account_id integer, customer_id integer, amount double);
create table invoice_txn (transaction_id integer, source_relation text, account_id integer, customer_id integer, amount double);
create table accounts (account_id integer, source_relation text, account_name text, account_type text);
create table customers (customer_id integer, source_relation text, fully_qualified_name text, website text);
