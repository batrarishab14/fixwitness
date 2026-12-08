select
    id,
    metric,
    cast(value as text) as value
from (
    unpivot readings
    on temp, humidity, pressure
    into name metric value value
)
