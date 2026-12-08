create table invoices (invoice_id integer, customer_id integer, invoice_amount double);
create table customer_tiers (customer_id integer, tier text, effective_from date);
create table discounts (customer_id integer, discount_pct double);
