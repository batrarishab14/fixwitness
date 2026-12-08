select id, field_name, unnest(v) as value
from (
  unpivot (select id, [a] as a, [b] as b, [c] as c from t)
  on a, b, c
  into name field_name value v
)
