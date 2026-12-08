select event_id,
  nullif(regexp_extract(url, 'utm_source=([^&]*)', 1), '') as utm_source
from events
