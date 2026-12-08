J = "/tmp/src/jaffle_shop/models"
JS = "/tmp/src/jaffle-shop/models"
MRR = "/tmp/src/mrr-playbook/models"
DU = "/tmp/src/dbt-utils/macros"

RAW_ORDERS = {"id": "integer", "user_id": "integer", "order_date": "date", "status": "text"}
PAYMENTS = {"id": "integer", "order_id": "integer", "payment_method": "text", "amount": "integer"}
CUSTOMERS = {"id": "integer", "first_name": "text", "last_name": "text"}
SUBS = {"customer_id": "integer", "start_date": "date", "end_date": "date", "monthly_amount": "double"}
MRR_COLS = {"date_month": "date", "customer_id": "integer", "mrr": "double", "is_active": "integer",
            "first_active_month": "date", "last_active_month": "date",
            "is_first_month": "integer", "is_last_month": "integer"}
JS_ORDERS = {"id": "text", "store_id": "text", "customer": "text", "subtotal": "integer",
             "tax_paid": "integer", "order_total": "integer", "ordered_at": "timestamp"}

TASKS = []
def T(id, source, request, schema, old):
    TASKS.append(dict(id=id, source=source, request=request, schema=schema, old=old.strip() + "\n"))

T("S1_01", f"{J}/orders.sql + staging/stg_orders.sql, stg_payments.sql (jaffle_shop; refs->raw tables, staging CTEs inlined, jinja payment_methods loop unrolled by hand)",
  "Replace the repeated CASE-based sums with DuckDB's FILTER clause so the query is shorter.",
  {"raw_orders": RAW_ORDERS, "raw_payments": PAYMENTS},
  """
with orders as (
    select id as order_id, user_id as customer_id, order_date, status from raw_orders
),
payments as (
    select id as payment_id, order_id, payment_method, amount / 100 as amount from raw_payments
),
order_payments as (
    select
        order_id,
        sum(case when payment_method = 'credit_card' then amount else 0 end) as credit_card_amount,
        sum(case when payment_method = 'coupon' then amount else 0 end) as coupon_amount,
        sum(case when payment_method = 'bank_transfer' then amount else 0 end) as bank_transfer_amount,
        sum(case when payment_method = 'gift_card' then amount else 0 end) as gift_card_amount,
        sum(amount) as total_amount
    from payments
    group by order_id
),
final as (
    select
        orders.order_id, orders.customer_id, orders.order_date, orders.status,
        order_payments.credit_card_amount, order_payments.coupon_amount,
        order_payments.bank_transfer_amount, order_payments.gift_card_amount,
        order_payments.total_amount as amount
    from orders
    left join order_payments on orders.order_id = order_payments.order_id
)
select * from final
""")

T("S1_02", f"{J}/customers.sql + staging models (jaffle_shop; refs->raw tables, staging inlined)",
  "Simplify this: the customer_payments CTE shouldn't need to be a separate step. Fold it into something simpler.",
  {"raw_customers": CUSTOMERS, "raw_orders": RAW_ORDERS, "raw_payments": PAYMENTS},
  """
with customers as (
    select id as customer_id, first_name, last_name from raw_customers
),
orders as (
    select id as order_id, user_id as customer_id, order_date, status from raw_orders
),
payments as (
    select id as payment_id, order_id, payment_method, amount / 100 as amount from raw_payments
),
customer_orders as (
    select
        customer_id,
        min(order_date) as first_order,
        max(order_date) as most_recent_order,
        count(order_id) as number_of_orders
    from orders
    group by customer_id
),
customer_payments as (
    select
        orders.customer_id,
        sum(amount) as total_amount
    from payments
    left join orders on payments.order_id = orders.order_id
    group by orders.customer_id
),
final as (
    select
        customers.customer_id, customers.first_name, customers.last_name,
        customer_orders.first_order, customer_orders.most_recent_order,
        customer_orders.number_of_orders,
        customer_payments.total_amount as customer_lifetime_value
    from customers
    left join customer_orders on customers.customer_id = customer_orders.customer_id
    left join customer_payments on customers.customer_id = customer_payments.customer_id
)
select * from final
""")

T("S1_03", f"{JS}/marts/customers.sql + marts/orders.sql (jaffle-shop; refs->tables, cents_to_dollars compiled to round(x/100.0, 2), staging CTE inlined)",
  "Clean up customer_orders_summary: it's repeating the same count expression and is longer than it needs to be.",
  {"raw_orders": JS_ORDERS, "raw_customers": {"id": "text", "name": "text"}},
  """
with
customers as (
    select id as customer_id, name as customer_name from raw_customers
),
orders as (
    select
        id as order_id, store_id as location_id, customer as customer_id,
        round(subtotal / 100.0, 2) as subtotal,
        round(tax_paid / 100.0, 2) as tax_paid,
        round(order_total / 100.0, 2) as order_total,
        date_trunc('day', ordered_at) as ordered_at
    from raw_orders
),
customer_orders_summary as (
    select
        orders.customer_id,
        count(distinct orders.order_id) as count_lifetime_orders,
        count(distinct orders.order_id) > 1 as is_repeat_buyer,
        min(orders.ordered_at) as first_ordered_at,
        max(orders.ordered_at) as last_ordered_at,
        sum(orders.subtotal) as lifetime_spend_pretax,
        sum(orders.tax_paid) as lifetime_tax_paid,
        sum(orders.order_total) as lifetime_spend
    from orders
    group by 1
),
joined as (
    select
        customers.*,
        customer_orders_summary.count_lifetime_orders,
        customer_orders_summary.first_ordered_at,
        customer_orders_summary.last_ordered_at,
        customer_orders_summary.lifetime_spend_pretax,
        customer_orders_summary.lifetime_tax_paid,
        customer_orders_summary.lifetime_spend,
        case when customer_orders_summary.is_repeat_buyer then 'returning' else 'new' end as customer_type
    from customers
    left join customer_orders_summary on customers.customer_id = customer_orders_summary.customer_id
)
select * from joined
""")

T("S1_04", f"{JS}/marts/orders.sql (jaffle-shop; refs->tables, order_items mart + stg models inlined as plain tables raw_orders/order_items_enriched)",
  "Merge the compute_booleans and customer_order_count CTEs into a single select; we don't need two steps.",
  {"raw_orders": JS_ORDERS, "order_items_enriched": {"order_item_id": "text", "order_id": "text", "supply_cost": "double", "product_price": "double", "is_food_item": "integer", "is_drink_item": "integer"}},
  """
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
compute_booleans as (
    select
        orders.*,
        order_items_summary.order_cost,
        order_items_summary.order_items_subtotal,
        order_items_summary.count_food_items,
        order_items_summary.count_drink_items,
        order_items_summary.count_order_items,
        order_items_summary.count_food_items > 0 as is_food_order,
        order_items_summary.count_drink_items > 0 as is_drink_order
    from orders
    left join order_items_summary on orders.order_id = order_items_summary.order_id
),
customer_order_count as (
    select
        *,
        row_number() over (partition by customer_id order by ordered_at asc) as customer_order_number
    from compute_booleans
)
select * from customer_order_count
""")

T("S1_05", f"{JS}/marts/order_items.sql (jaffle-shop; refs->tables, cents_to_dollars compiled)",
  "Replace the order_supplies_summary CTE and its join with a correlated subquery.",
  {"stg_order_items": {"order_item_id": "text", "order_id": "text", "product_id": "text"},
   "stg_orders": {"order_id": "text", "ordered_at": "timestamp"},
   "stg_products": {"product_id": "text", "product_name": "text", "product_price": "double", "is_food_item": "integer", "is_drink_item": "integer"},
   "stg_supplies": {"supply_id": "text", "product_id": "text", "supply_cost": "double"}},
  """
with
order_items as (select * from stg_order_items),
orders as (select * from stg_orders),
products as (select * from stg_products),
supplies as (select * from stg_supplies),
order_supplies_summary as (
    select product_id, sum(supply_cost) as supply_cost
    from supplies
    group by 1
),
joined as (
    select
        order_items.*,
        orders.ordered_at,
        products.product_name,
        products.product_price,
        products.is_food_item,
        products.is_drink_item,
        order_supplies_summary.supply_cost
    from order_items
    left join orders on order_items.order_id = orders.order_id
    left join products on order_items.product_id = products.product_id
    left join order_supplies_summary on order_items.product_id = order_supplies_summary.product_id
)
select * from joined
""")

T("S1_06", f"{MRR}/customer_churn_month.sql (mrr-playbook; ref->customer_revenue_by_month table; dateadd compiled to DuckDB date_add(..., interval 1 month))",
  "Modernize this for DuckDB: use plain interval arithmetic instead of date_add and drop the unnecessary CTEs.",
  {"customer_revenue_by_month": MRR_COLS},
  """
with mrr as (
    select * from customer_revenue_by_month
),
joined as (
    select
        date_add(date_month, interval 1 month)::date as date_month,
        customer_id,
        0::float as mrr,
        false as is_active,
        first_active_month,
        last_active_month,
        false as is_first_month,
        false as is_last_month
    from mrr
    where is_last_month = 1
)
select * from joined
""")

T("S1_07", f"{MRR}/customer_revenue_by_month.sql + utils/util_months.sql (mrr-playbook; refs->tables, util_months materialised as table `util_months`)",
  "Reduce the number of CTEs: merge joined and final into one, keeping the logic the same.",
  {"subscription_periods": SUBS, "util_months": {"date_month": "date"}},
  """
with subscription_periods as (select * from subscription_periods),
months as (select * from util_months),
customers as (
    select
        customer_id,
        date_trunc('month', min(start_date)) as date_month_start,
        date_trunc('month', max(end_date)) as date_month_end
    from subscription_periods
    group by 1
),
customer_months as (
    select customers.customer_id, months.date_month
    from customers
    inner join months
        on months.date_month >= customers.date_month_start
        and months.date_month < customers.date_month_end
),
joined as (
    select
        customer_months.date_month,
        customer_months.customer_id,
        coalesce(subscription_periods.monthly_amount, 0) as mrr
    from customer_months
    left join subscription_periods
        on customer_months.customer_id = subscription_periods.customer_id
        and customer_months.date_month >= subscription_periods.start_date
        and (customer_months.date_month < subscription_periods.end_date
             or subscription_periods.end_date is null)
),
final as (
    select
        date_month,
        customer_id,
        mrr,
        mrr > 0 as is_active,
        min(case when is_active then date_month end) over (partition by customer_id) as first_active_month,
        max(case when is_active then date_month end) over (partition by customer_id) as last_active_month,
        first_active_month = date_month as is_first_month,
        last_active_month = date_month as is_last_month
    from joined
)
select * from final
""")

T("S1_08", f"{MRR}/mrr.sql (mrr-playbook; refs->tables, dbt_utils.surrogate_key compiled to md5 of '-'-joined coalesced casts)",
  "Use lag's built-in default argument instead of wrapping each lag in coalesce.",
  {"customer_revenue_by_month": MRR_COLS, "customer_churn_month": MRR_COLS},
  """
with unioned as (
    select * from customer_revenue_by_month
    union all
    select * from customer_churn_month
),
mrr_with_changes as (
    select
        *,
        coalesce(lag(is_active) over (partition by customer_id order by date_month), 0) as previous_month_is_active,
        coalesce(lag(mrr) over (partition by customer_id order by date_month), 0) as previous_month_mrr,
        mrr - previous_month_mrr as mrr_change
    from unioned
),
final as (
    select
        md5(cast(coalesce(cast(date_month as varchar), '') || '-' || coalesce(cast(customer_id as varchar), '') as varchar)) as id,
        *,
        case
            when is_first_month = 1 then 'new'
            when not(is_active = 1) and previous_month_is_active = 1 then 'churn'
            when is_active = 1 and not(previous_month_is_active = 1) then 'reactivation'
            when mrr_change > 0 then 'upgrade'
            when mrr_change < 0 then 'downgrade'
        end as change_category,
        least(mrr, previous_month_mrr) as renewal_amount
    from mrr_with_changes
)
select * from final
""")

EV = {"id": "integer", "updated_at": "timestamp", "payload": "text", "region": "text"}
T("S1_09", f"{DU}/sql/deduplicate.sql default__deduplicate (dbt-utils; relation=events, partition_by=id, order_by=updated_at desc, compiled by hand)",
  "Rewrite this deduplication using QUALIFY.",
  {"events": EV},
  """
with row_numbered as (
    select
        _inner.*,
        row_number() over (partition by id order by updated_at desc) as rn
    from events as _inner
)
select distinct data.*
from events as data
natural join row_numbered
where row_numbered.rn = 1
""")

T("S1_10", f"{DU}/sql/deduplicate.sql postgres__deduplicate (dbt-utils; compiled by hand: partition_by=id, order_by=updated_at desc)",
  "Rewrite using row_number() so it doesn't depend on DISTINCT ON.",
  {"events": EV},
  """
select distinct on (id) *
from events
order by id, updated_at desc
""")

T("S1_11", f"{DU}/generic_tests/recency.sql default__test_recency (dbt-utils; compiled by hand with group_by_columns=[region], field=updated_at, datepart=day, interval=1, ignore_time_component=False)",
  "Simplify: inline the recency CTE and use HAVING.",
  {"events": EV},
  """
with recency as (
    select
        region,
        max(updated_at) as most_recent
    from events
    group by region
)
select
    region,
    most_recent,
    cast(current_timestamp - interval 1 day as timestamp) as threshold
from recency
where most_recent < cast(current_timestamp - interval 1 day as timestamp)
   or most_recent is null
""")

T("S1_12", f"{DU}/generic_tests/equal_rowcount.sql default__test_equal_rowcount (dbt-utils; compiled by hand with no group_by_columns, model=orders_a, compare_model=orders_b)",
  "Replace the dummy-key full join with something simpler, e.g. a cross join of the two counts.",
  {"orders_a": {"id": "integer"}, "orders_b": {"id": "integer"}},
  """
with a as (
    select 1 as id_dbtutils_test_equal_rowcount, count(*) as count_a
    from orders_a
    group by id_dbtutils_test_equal_rowcount
),
b as (
    select 1 as id_dbtutils_test_equal_rowcount, count(*) as count_b
    from orders_b
    group by id_dbtutils_test_equal_rowcount
),
final as (
    select
        a.id_dbtutils_test_equal_rowcount as id_dbtutils_test_equal_rowcount_a,
        b.id_dbtutils_test_equal_rowcount as id_dbtutils_test_equal_rowcount_b,
        coalesce(count_a, 0) as count_a,
        coalesce(count_b, 0) as count_b,
        abs(coalesce(count_a, 0) - coalesce(count_b, 0)) as diff_count
    from a
    full join b on a.id_dbtutils_test_equal_rowcount = b.id_dbtutils_test_equal_rowcount
)
select * from final
""")

T("S1_13", f"{DU}/generic_tests/sequential_values.sql default__test_sequential_values (dbt-utils; compiled by hand, column=seq_no, interval=1, group_by_columns=[account_id])",
  "Use QUALIFY to drop the CTEs.",
  {"invoices": {"account_id": "integer", "seq_no": "integer"}},
  """
with windowed as (
    select
        account_id,
        seq_no,
        lag(seq_no) over (partition by account_id order by seq_no) as previous_seq_no
    from invoices
),
validation_errors as (
    select * from windowed
    where not(seq_no = previous_seq_no + 1)
)
select * from validation_errors
""")

T("S1_14", f"{DU}/generic_tests/mutually_exclusive_ranges.sql default__test_mutually_exclusive_ranges (dbt-utils; compiled by hand: partition_by=customer_id, gaps=allowed, zero_length_range_allowed=False)",
  "Remove the calc CTE and put the checks straight into the final filter.",
  {"subscription_periods": SUBS},
  """
with window_functions as (
    select
        customer_id as partition_by_col,
        start_date as lower_bound,
        end_date as upper_bound,
        lead(start_date) over (partition by customer_id order by start_date, end_date) as next_lower_bound,
        row_number() over (partition by customer_id order by start_date desc, end_date desc) = 1 as is_last_record
    from subscription_periods
),
calc as (
    select
        *,
        coalesce(lower_bound < upper_bound, false) as lower_bound_less_than_upper_bound,
        coalesce(upper_bound <= next_lower_bound, is_last_record, false) as upper_bound_less_than_or_equal_to_next_lower_bound
    from window_functions
),
validation_errors as (
    select * from calc
    where not(lower_bound_less_than_upper_bound and upper_bound_less_than_or_equal_to_next_lower_bound)
)
select * from validation_errors
""")

T("S1_15", f"{DU}/sql/unpivot.sql (dbt-utils; compiled by hand for relation=readings, exclude=[id], field_name=metric, value_name=value, cast_to=text)",
  "Replace the UNION ALL chain with DuckDB's UNPIVOT.",
  {"readings": {"id": "integer", "temp": "integer", "humidity": "integer", "pressure": "integer"}},
  """
select id, cast('temp' as text) as metric, cast(temp as text) as value from readings
union all
select id, cast('humidity' as text) as metric, cast(humidity as text) as value from readings
union all
select id, cast('pressure' as text) as metric, cast(pressure as text) as value from readings
""")

T("S1_16", f"{DU}/sql/pivot.sql (dbt-utils; compiled by hand for column=status, values=[paid, refunded, pending], agg=sum, then_value=1, else_value=0, grouped by region)",
  "Shorten this with count(*) FILTER.",
  {"invoices": {"id": "integer", "region": "text", "status": "text"}},
  """
select
    region,
    sum(case when status = 'paid' then 1 else 0 end) as paid,
    sum(case when status = 'refunded' then 1 else 0 end) as refunded,
    sum(case when status = 'pending' then 1 else 0 end) as pending
from invoices
group by region
""")

T("S1_17", f"{DU}/sql/date_spine.sql default__date_spine (dbt-utils; compiled by hand for datepart=month, start=2018-01-01, end=2019-06-01, generate_series macro as a numbers CTE) + added left join to monthly order counts",
  "Replace the numbers CTE and row_number trick with a plain generate_series over dates.",
  {"raw_orders": RAW_ORDERS},
  """
with rawdata as (
    select i as generated_number from generate_series(1, 18) as t(i)
),
all_periods as (
    select (date '2018-01-01' + to_months(cast(row_number() over (order by generated_number) - 1 as integer)))::date as date_month
    from rawdata
),
filtered as (
    select * from all_periods where date_month <= date '2019-06-01'
),
monthly as (
    select date_trunc('month', order_date)::date as date_month, count(*) as orders
    from raw_orders
    group by 1
)
select filtered.date_month, coalesce(monthly.orders, 0) as orders
from filtered
left join monthly on filtered.date_month = monthly.date_month
""")

T("S1_18", "/tmp/src/dbt-audit-helper/macros/compare_queries.sql default__compare_queries (dbt-audit-helper; a_query=select * from orders_old, b_query=select * from orders_new, summarize=true; dbt.intersect/except -> intersect/except)",
  "Replace the three set operations with a single full outer join on the key to make it faster.",
  {"orders_old": {"order_id": "integer", "amount": "double"}, "orders_new": {"order_id": "integer", "amount": "double"}},
  """
with a as (select * from orders_old),
b as (select * from orders_new),
a_intersect_b as (select * from a intersect select * from b),
a_except_b as (select * from a except select * from b),
b_except_a as (select * from b except select * from a),
all_records as (
    select *, true as in_a, true as in_b from a_intersect_b
    union all
    select *, true as in_a, false as in_b from a_except_b
    union all
    select *, false as in_a, true as in_b from b_except_a
),
summary_stats as (
    select in_a, in_b, count(*) as count from all_records group by 1, 2
),
final as (
    select *, round(100.0 * count / sum(count) over (), 2) as percent_of_total
    from summary_stats
    order by in_a desc, in_b desc
)
select * from final
""")

T("S1_19", "/tmp/src/dbt-audit-helper/macros/compare_row_counts.sql default__compare_row_counts (dbt-audit-helper; relations = orders_old / orders_new)",
  "Rewrite this as a single query that doesn't scan each table separately via UNION ALL.",
  {"orders_old": {"order_id": "integer"}, "orders_new": {"order_id": "integer"}},
  """
select 'orders_old' as relation_name, count(*) as total_records from orders_old
union all
select 'orders_new' as relation_name, count(*) as total_records from orders_new
""")

T("S1_20", f"{JS}/marts/orders.sql (jaffle-shop customer_order_number idea) adapted: first-order flag via min() join; stg_orders inlined with date_trunc('day')",
  "Use a window function instead of joining back to the per-customer minimum.",
  {"raw_orders": JS_ORDERS},
  """
with orders as (
    select id as order_id, customer as customer_id, date_trunc('day', ordered_at) as ordered_at,
           round(order_total / 100.0, 2) as order_total
    from raw_orders
),
first_orders as (
    select customer_id, min(ordered_at) as first_ordered_at
    from orders
    group by customer_id
)
select orders.order_id, orders.customer_id, orders.ordered_at, orders.order_total
from orders
join first_orders
  on orders.customer_id = first_orders.customer_id
 and orders.ordered_at = first_orders.first_ordered_at
""")

T("S1_21", "https://raw.githubusercontent.com/dbt-labs/docs.getdbt.com/current/website/docs/best-practices/how-we-style/2-how-we-style-our-sql.md (Example SQL; ellipsis filled in with concrete tables my_data/some_cte, refs->tables, `+ 7` on date)",
  "Make this more efficient: aggregate after filtering, and avoid the separate CTE for the aggregation.",
  {"my_data": {"id": "integer", "field_1": "text", "field_2": "text", "field_3": "text", "cancellation_date": "date", "expiration_date": "date", "start_date": "date"},
   "some_cte": {"id": "integer", "field_4": "integer", "field_5": "integer"}},
  """
with
my_data_cte as (
    select id, field_1, field_2, field_3, cancellation_date, expiration_date, start_date
    from my_data
),
some_cte_rows as (
    select id, field_4, field_5 from some_cte
),
some_cte_agg as (
    select id, sum(field_4) as total_field_4, max(field_5) as max_field_5
    from some_cte_rows
    group by 1
),
joined as (
    select
        my_data_cte.field_1,
        my_data_cte.field_2,
        my_data_cte.field_3,
        case
            when my_data_cte.cancellation_date is null
                and my_data_cte.expiration_date is not null
                then expiration_date
            when my_data_cte.cancellation_date is null
                then my_data_cte.start_date + 7
            else my_data_cte.cancellation_date
        end as cancellation_date,
        some_cte_agg.total_field_4,
        some_cte_agg.max_field_5
    from my_data_cte
    left join some_cte_agg on my_data_cte.id = some_cte_agg.id
    where my_data_cte.field_1 = 'abc' and
        (
            my_data_cte.field_2 = 'def' or
            my_data_cte.field_2 = 'ghi'
        )
)
select * from joined
""")

T("S1_22", "dbt docs best-practices/how-we-structure intermediate/marts pattern (https://docs.getdbt.com/best-practices/how-we-structure/3-intermediate; int_payments_pivoted_to_orders pattern, adapted with concrete columns and a successful-payments filter)",
  "Simplify the two-step pivot-then-join into one query.",
  {"stg_orders": {"order_id": "integer", "customer_id": "integer", "order_date": "date"},
   "stg_payments": {"payment_id": "integer", "order_id": "integer", "payment_method": "text", "status": "text", "amount": "integer"}},
  """
with payments as (
    select * from stg_payments where status = 'success'
),
pivot_and_aggregate_payments_to_order_grain as (
    select
        order_id,
        sum(case when payment_method = 'bank_transfer' then amount else 0 end) as bank_transfer_amount,
        sum(case when payment_method = 'credit_card' then amount else 0 end) as credit_card_amount,
        sum(amount) as total_amount
    from payments
    group by 1
),
orders as (
    select * from stg_orders
),
orders_and_order_payments_joined as (
    select
        orders.order_id,
        orders.customer_id,
        orders.order_date,
        coalesce(p.total_amount, 0) as total_amount,
        coalesce(p.bank_transfer_amount, 0) as bank_transfer_amount,
        coalesce(p.credit_card_amount, 0) as credit_card_amount
    from orders
    left join pivot_and_aggregate_payments_to_order_grain as p on orders.order_id = p.order_id
)
select * from orders_and_order_payments_joined
""")

if __name__ == "__main__":
    import duckdb
    assert len(TASKS) == 22
    for t in TASKS:
        c = duckdb.connect()
        for tb, cols in t["schema"].items():
            c.execute(f"create table {tb} ({', '.join(f'{k} {v}' for k, v in cols.items())})")
        try:
            c.execute(t["old"]).fetchall()
        except Exception as e:
            print(t["id"], "FAIL", e)
    print("ok", len(TASKS))
