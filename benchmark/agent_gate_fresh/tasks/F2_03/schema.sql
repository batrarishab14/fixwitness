create table invoice (invoice_id integer, customer_id integer, charge_id integer, status text, number text, amount_due double, amount_paid double, created_at timestamp);
create table invoice_line_item (unique_invoice_line_item_id text, invoice_id integer, quantity integer, amount double);
create table customer (customer_id integer, email text, is_delinquent boolean);
create table charge (charge_id integer, invoice_id integer, amount double, status text);
