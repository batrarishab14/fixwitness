select event_id,
  split_part(replace(replace(replace(url, 'https://', ''), 'http://', ''), 'www.', ''), '/', 1) as host
from events
