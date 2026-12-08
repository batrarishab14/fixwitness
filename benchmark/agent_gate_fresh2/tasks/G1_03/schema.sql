create table stg_order_shipping_line (order_id integer, source_relation text, order_shipping_line_id integer, price double, discounted_price double);
create table stg_order_shipping_tax_line (order_shipping_line_id integer, source_relation text, price double);
