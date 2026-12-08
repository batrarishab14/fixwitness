create table stg_order_items (order_item_id text, order_id text, product_id text);
create table stg_orders (order_id text, ordered_at timestamp);
create table stg_products (product_id text, product_name text, product_price double, is_food_item integer, is_drink_item integer);
create table stg_supplies (supply_id text, product_id text, supply_cost double);
