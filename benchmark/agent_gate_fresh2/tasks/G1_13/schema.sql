create table stg_order_line (order_line_id integer, order_id integer, product_id integer, source_relation text, quantity integer, pre_tax_price double, quantity_net_refunds integer, subtotal_net_refunds double, order_line_tax double);
create table stg_orders (order_id integer, source_relation text, created_timestamp timestamp);
create table stg_discount_allocation (order_line_id integer, source_relation text, allocated_shop_amount double);
