create table raw_orders (id text, store_id text, customer text, subtotal integer, tax_paid integer, order_total integer, ordered_at timestamp);
create table order_items_enriched (order_item_id text, order_id text, supply_cost double, product_price double, is_food_item integer, is_drink_item integer);
