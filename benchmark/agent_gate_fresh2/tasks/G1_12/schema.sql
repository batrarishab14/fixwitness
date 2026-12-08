create table stg_comment (comment_id integer, issue_id integer, source_relation text, author_user_id integer, created_at timestamp, body text);
create table stg_user (user_id integer, source_relation text, user_display_name text);
