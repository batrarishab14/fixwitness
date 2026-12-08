create table stg_gql_order_shipping_line (order_id integer, source_relation text, order_shipping_line_id integer, price_shop_amount double, discounted_price_shop_amount double);
create table stg_gql_order_shipping_tax_line (order_shipping_line_id integer, source_relation text, price_shop_amount double);
