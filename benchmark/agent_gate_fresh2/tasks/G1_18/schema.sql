create table stg_ticket (ticket_id integer, source_relation text, requester_id integer);
create table int_zendesk_updates (ticket_id integer, source_relation text, user_id integer, valid_starting_at timestamp);
