create table stg_orders (order_id integer, customer_id integer, order_date date);
create table stg_payments (payment_id integer, order_id integer, payment_method text, status text, amount integer);
