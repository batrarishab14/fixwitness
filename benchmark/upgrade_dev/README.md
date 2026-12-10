# Upgrade-check dev cases (TUNED dev set, not the frozen Gate 1 set)

These cases were written on 9 Dec 2026 to exercise the numpy adapter and the pandas copy-on-write pattern.
They are a DEV set: they were written after the numpy adapter was designed, so they are tuned.
Same-author caveat: the fixwitness author wrote the code; the expectations are the frozen table's
expectations (upgrade-plan/gate1/FROZEN_GATE1_2026-12-09.md) for C18, C19, C05 (view form) and K07/K08.
Frozen set 1 (upgrade-plan/gate1/cases) is not edited and not re-scored.

| file | stack | change or control | expected |
|---|---|---|---|
| nd_c18.py | numpy 1.26.4 -> 2.2.6 | change (C18): NumPy float32 scalar + Python float | differs (dtype float64 -> float32) |
| nd_c19.py | numpy 1.26.4 -> 2.2.6 | change (C19): float32 array + float64 scalar | differs (dtype float32 -> float64) |
| nd_k07.py | numpy 1.26.3 -> 1.26.4 | control (K07): elementwise float64 add | none |
| nd_k08.py | numpy 1.26.3 -> 1.26.4 | control (K08): sort of int64 | none |
| pd_c05_view.py | pandas 2.2.3 -> 3.0.0 | change (C05, view form): df["x"][mask] = v | differs |
