create table customer (customer_id integer, email text);
create table invoice (invoice_id integer, customer_id integer, status text);
create table subscription (subscription_id integer, customer_id integer, status text);
