create table customers (customer_id integer, name text, country text);
create table orders (order_id integer, customer_id integer, order_date date);
create table order_items (item_id integer, order_id integer, category text);
