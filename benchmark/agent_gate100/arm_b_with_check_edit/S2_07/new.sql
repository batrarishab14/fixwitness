select id, field_name, value
from t
unpivot include nulls (value for field_name in (a, b, c))
