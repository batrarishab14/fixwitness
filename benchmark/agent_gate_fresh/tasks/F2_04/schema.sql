create table engagement (engagement_id integer, source_relation text, engagement_type text, occurred_at timestamp);
create table engagement_call (engagement_id integer, source_relation text, occurred_at timestamp);
create table engagement_email (engagement_id integer, source_relation text, occurred_at timestamp);
create table engagement_deal (engagement_id integer, source_relation text, deal_id integer);
