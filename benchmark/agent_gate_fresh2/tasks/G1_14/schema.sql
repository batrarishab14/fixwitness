create table stg_transaction (transaction_id integer, source_relation text, parent_id integer, kind text, status text, amount double, created_timestamp timestamp, receipt_exchange_rate text);
create table stg_tender_transaction (transaction_id integer, source_relation text, payment_method text);
