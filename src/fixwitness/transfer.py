"""Where a verdict computed on DuckDB may not transfer to Snowflake or BigQuery, said before the verdict is read.

Warehouse SQL is translated by sqlglot and run on DuckDB (no warehouse account is used). The translation is
exact for most of what analytics SQL does, but a few constructs behave differently on the warehouse. This
module finds those constructs in the SQL itself and returns one note per construct. Every rule names the
probe in benchmark/transfer/probes.py that showed the difference (measured, see benchmark/transfer/RESULTS.md
and docs/DIALECT_COMPAT.md). A note means "a pass here may not hold there"; no note does not mean verified.
"""
from __future__ import annotations

WAREHOUSES = ("snowflake", "bigquery")
PREFIX = "dialect transfer: "


def _rules(dialect: str):
    """[(key, node-class-name list, predicate(node)->bool, text, probe ids)]"""
    from sqlglot import exp

    def numeric_literal(n):
        return isinstance(n, exp.Literal) and not n.is_string and not n.name.lstrip("-").isdigit() \
            and not any(c in n.name.lower() for c in "e")

    def bq_offset(n):
        return bool(n.args.get("offset") is not None and not n.args.get("safe"))

    def int_cast(n):
        t = n.args.get("to")
        return t is not None and t.this in (exp.DataType.Type.INT, exp.DataType.Type.SMALLINT, exp.DataType.Type.TINYINT)

    def bq_substr(n):
        s = n.args.get("start")
        return not (isinstance(s, exp.Literal) and s.name.isdigit() and int(s.name) > 0)

    def bq_instr(n):
        return n.args.get("position") is not None or n.args.get("occurrence") is not None

    def bq_week(n):
        t = n.this
        return isinstance(t, exp.WeekStart) or (isinstance(t, exp.Var) and t.name.upper() == "WEEK")

    common = [
        ("div", exp.Div, lambda n: not n.args.get("safe"),
         "division: a zero divisor raises an error on the warehouse but returns inf/NULL here, so a case that errors there is not reproduced",
         ["sf_div_zero", "bq_div_zero"]),
        ("dateadd", (exp.DateAdd, exp.TsOrDsAdd, exp.DatetimeAdd), lambda n: True,
         "date arithmetic: DuckDB returns a TIMESTAMP where the warehouse returns a DATE; the day is the same, the type is not",
         ["sf_dateadd_eom", "bq_dateadd_eom"]),
    ]
    if dialect == "bigquery":
        return common + [
            ("float_literal", exp.Literal, numeric_literal,
             "decimal literal: BigQuery reads 0.1 as FLOAT64 (binary), DuckDB as exact DECIMAL, so ROUND and = on decimals can differ (ROUND(1.005, 2) is 1.0 there, 1.01 here)",
             ["bq_round_float", "bq_float_sum"]),
            ("substr", exp.Substring, bq_substr,
             "SUBSTR: a start position of 0 (or a computed start) behaves differently; BigQuery treats 0 as 1, DuckDB does not",
             ["bq_substr_zero"]),
            ("sum", exp.Sum, lambda n: True,
             "SUM of integers: BigQuery raises an INT64 overflow error, DuckDB widens the result, so an overflow is not reproduced",
             ["bq_sum_big"]),
            ("offset", exp.Bracket, bq_offset,
             "array OFFSET/ORDINAL out of range: an error on BigQuery, NULL here (use SAFE_OFFSET to make both NULL)",
             ["bq_array_oob"]),
            # Added after the doc-sourced run (benchmark/dialect_docs/RESULTS_untuned.md): tuned on that set.
            ("instr", exp.StrPosition, bq_instr,
             "INSTR with a start position or occurrence: BigQuery documents INSTR('banana','an',1,2) = 4 and negative positions "
             "searching from the end; the translation here returns a different position (2), so the result can differ silently",
             ["B_str1", "B_str2", "B_str4", "B_str5", "B_str8"]),
            ("mod_div_zero", (exp.Mod, exp.IntDiv), lambda n: True,
             "MOD / DIV by zero: an error on BigQuery (documented), NULL here, so a case that errors there is not reproduced",
             ["B_math1", "B_math6"]),
            ("extract_week", exp.Extract, bq_week,
             "EXTRACT(WEEK ...): BigQuery weeks start on Sunday and days before the first Sunday are week 0 (documented: 2016-01-01 is "
             "week 0, and 2017-11-05 is week 45 for WEEK(SUNDAY)); the translation here gives 53 and 44",
             ["B_date22", "B_date26"]),
        ]
    return common + [
        ("int_cast", exp.Cast, int_cast,
         "CAST AS INT: Snowflake INT is NUMBER(38,0), DuckDB INTEGER is 32-bit, so values beyond 2,147,483,647 fail here and not there",
         ["sf_cast_int_big"]),
        ("int_arith", exp.Add, lambda n: any(isinstance(c, exp.Literal) and c.name.isdigit() and len(c.name) >= 10 for c in n.flatten() if hasattr(c, "name")),
         "large integer arithmetic: Snowflake numbers are NUMBER(38,0), DuckDB BIGINT overflows at 9.2e18",
         ["sf_big_add"]),
    ]


def transfer_notes(sql_texts: list[str], dialect: str | None) -> list[str]:
    """Notes for the warehouse constructs found in the given SQL texts (empty for other dialects or if sqlglot is missing)."""
    d = (dialect or "").lower()
    if d not in WAREHOUSES:
        return []
    try:
        import sqlglot
    except ImportError:
        return []
    found: dict[str, tuple[str, list[str]]] = {}
    for text in sql_texts:
        try:
            trees = [t for t in sqlglot.parse(text, read=d) if t is not None]
        except Exception:
            continue
        for tree in trees:
            for key, cls, pred, msg, probes in _rules(d):
                if key not in found and any(pred(n) for n in tree.find_all(cls)):
                    found[key] = (msg, probes)
    head = (f"{PREFIX}this verdict is from {d} SQL translated to DuckDB, not run on {d} (see docs/DIALECT_COMPAT.md)")
    if not found:
        return [head + "; no construct known to differ was found in the SQL"]
    return [head + f"; {len(found)} construct(s) known to differ"] + [f"{PREFIX}{msg} [probes: {', '.join(p)}]" for msg, p in found.values()]
