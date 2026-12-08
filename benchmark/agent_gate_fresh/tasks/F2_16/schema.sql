create table order_header (order_id integer, customer_id integer, order_date date);
create table order_line (order_id integer, sku text, qty integer, unit_price double);
create table product (sku text, category text);
