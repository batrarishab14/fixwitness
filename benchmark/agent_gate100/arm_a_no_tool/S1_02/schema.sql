create table raw_customers (id integer, first_name text, last_name text);
create table raw_orders (id integer, user_id integer, order_date date, status text);
create table raw_payments (id integer, order_id integer, payment_method text, amount integer);
