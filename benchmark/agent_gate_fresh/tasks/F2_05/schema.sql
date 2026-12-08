create table email_campaign (email_campaign_id integer, source_relation text, campaign_name text);
create table email_send (email_send_id integer, email_campaign_id integer, source_relation text, delivered integer, opened integer, clicked integer, bounced integer);
