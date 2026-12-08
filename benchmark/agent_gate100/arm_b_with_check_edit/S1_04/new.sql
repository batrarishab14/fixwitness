with
orders as (
    select id as order_id, store_id as location_id, customer as customer_id,
           date_trunc('day', ordered_at) as ordered_at
    from raw_orders
),
order_items as (
    select * from order_items_enriched
),
order_items_summary as (
    select
        order_id,
        sum(supply_cost) as order_cost,
        sum(product_price) as order_items_subtotal,
        count(order_item_id) as count_order_items,
        sum(case when is_food_item = 1 then 1 else 0 end) as count_food_items,
        sum(case when is_drink_item = 1 then 1 else 0 end) as count_drink_items
    from order_items
    group by 1
),
customer_order_count as (
    select
        orders.*,
        order_items_summary.order_cost,
        order_items_summary.order_items_subtotal,
        order_items_summary.count_food_items,
        order_items_summary.count_drink_items,
        order_items_summary.count_order_items,
        order_items_summary.count_food_items > 0 as is_food_order,
        order_items_summary.count_drink_items > 0 as is_drink_order,
        row_number() over (partition by orders.customer_id order by orders.ordered_at asc) as customer_order_number
    from orders
    left join order_items_summary on orders.order_id = order_items_summary.order_id
)
select * from customer_order_count
