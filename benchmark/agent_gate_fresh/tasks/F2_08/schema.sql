create table company_list (company_list_id integer, source_relation text, list_name text);
create table company_list_member (company_list_id integer, company_id integer, source_relation text, is_deleted boolean);
