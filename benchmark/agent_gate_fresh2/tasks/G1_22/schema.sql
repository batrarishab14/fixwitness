create table stg_customer (customer_id integer, source_relation text, email text, phone text, first_name text, created_timestamp timestamp, updated_timestamp timestamp, marketing_consent_updated_at timestamp, is_tax_exempt boolean, is_verified_email boolean, _fivetran_synced timestamp);
create table stg_customer_tag (customer_id integer, source_relation text, value text);
