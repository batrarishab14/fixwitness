create table orders (order_id integer, customer_id integer, order_date date);
create table order_lines (line_id integer, order_id integer, sku text, quantity integer);
create table payments (payment_id integer, order_id integer, amount double);
