select k, ts, v
from t
qualify row_number() over (partition by k order by ts desc) = 1
