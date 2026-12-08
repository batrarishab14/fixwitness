select date_trunc('hour', event_ts) as d, count(*) from events group by 1
