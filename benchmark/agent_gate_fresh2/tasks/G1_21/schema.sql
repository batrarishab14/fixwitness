create table stg_time_zone (time_zone text, source_relation text, standard_offset_minutes integer);
create table stg_daylight_time (time_zone text, source_relation text, daylight_start_utc timestamp, daylight_end_utc timestamp, daylight_offset_minutes integer);
