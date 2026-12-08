select id, metric, cast(value as text) as value
from readings
unpivot include nulls (value for metric in (temp, humidity, pressure))
