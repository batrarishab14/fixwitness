create table stg_ticket (ticket_id integer, source_relation text, brand_id integer, requester_id integer, type text, status text, subject text);
create table stg_ticket_tag (ticket_id integer, source_relation text, tags text);
create table stg_brand (brand_id integer, source_relation text, name text);
