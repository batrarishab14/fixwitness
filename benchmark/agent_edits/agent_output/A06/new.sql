select substr('FFFFFFFCBAA', greatest(least(coalesce(score, 0) // 10, 10), 0) + 1, 1) as grade
from t
