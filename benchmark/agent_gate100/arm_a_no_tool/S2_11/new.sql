select event_id,
  regexp_extract(url, '^(?:https?://)?(?:www\.)?([^/]+)', 1) as host
from events
