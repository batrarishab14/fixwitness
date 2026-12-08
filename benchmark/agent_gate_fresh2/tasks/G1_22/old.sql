with customers as (
    select
        *,
        row_number() over (
            partition by email, source_relation
            order by created_timestamp desc, customer_id desc
        ) as customer_index
    from stg_customer
    where email is not null
),

customer_tags as (
    select *
    from stg_customer_tag
),

rollup_customers as (
    select
        lower(customers.email) as email,
        customers.source_relation,
        string_agg(distinct cast(customers.customer_id as text), ', ') as customer_ids,
        string_agg(distinct cast(customers.phone as text), ', ') as phone_numbers,
        string_agg(distinct cast(customer_tags.value as text), ', ') as customer_tags,
        min(customers.created_timestamp) as first_account_created_at,
        max(customers.created_timestamp) as last_account_created_at,
        max(customers.updated_timestamp) as last_updated_at,
        max(customers.marketing_consent_updated_at) as marketing_consent_updated_at,
        max(customers._fivetran_synced) as last_fivetran_synced,
        bool_or(case when customers.customer_index = 1 then customers.is_tax_exempt else null end) as is_tax_exempt,
        bool_or(customers.is_verified_email) as is_verified_email,
        max(case when customers.customer_index = 1 then customers.first_name else null end) as first_name
    from customers
    left join customer_tags
        on customers.customer_id = customer_tags.customer_id
        and customers.source_relation = customer_tags.source_relation
    group by 1, 2
)

select *
from rollup_customers
