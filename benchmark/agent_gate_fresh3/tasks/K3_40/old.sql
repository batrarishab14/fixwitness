select date_trunc('day', event_ts) as d, count(*) from events group by 1
