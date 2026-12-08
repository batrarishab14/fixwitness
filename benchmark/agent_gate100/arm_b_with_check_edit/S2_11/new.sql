select event_id,
  regexp_extract(regexp_replace(url, 'https?://|www\.', '', 'g'), '^([^/]*)', 1) as host
from events
