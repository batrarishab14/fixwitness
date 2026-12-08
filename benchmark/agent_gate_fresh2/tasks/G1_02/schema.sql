create table stg_order_discount_code (order_id integer, source_relation text, code text, type text, amount double);
create table shopify_orders (order_id integer, source_relation text, customer_id integer, email text, total_line_items_price double, shipping_cost double, refund_subtotal double, refund_total_tax double);
