create table models (
    unique_id text, name text, model_type text, folder_model_type text,
    original_file_path text, directory_path text, file_name text, is_time_spine boolean
);
create table edges (parent_unique_id text, child_unique_id text, child_model_type text);
create table sources (unique_id text, source_name text);
