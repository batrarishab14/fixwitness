select event_id,
  nullif(split_part(split_part(url, 'utm_source=', 2), '&', 1), '') as utm_source
from events
