"""Regression tests."""
import tempfile
import textwrap
import unittest
from pathlib import Path

from fixwitness.equiv import pyspark_adapter as pa
from fixwitness.equiv.engine import verify_change

RUNNABLE = pa.available() is None
HEAD = "from pyspark.sql import DataFrame, functions as F\nfrom pyspark.sql.types import StructType\n"


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, name, body):
        p = Path(self.tmp.name) / name
        p.write_text(HEAD + textwrap.dedent(body))
        return str(p)

    def check(self, old, new, fn, schema=None, n=3):
        a, b = self.write("old.py", old), self.write("new.py", new)
        return verify_change(f"{b}:{fn}", "HEAD", f"{a}:{fn}", schema, n=n)


class GuessSchemaTests(unittest.TestCase):
    def test_nested_types_and_all_group_columns_are_guessed(self):
        s = pa.guess_schema('def f(df):\n    return df.groupBy("a_id", "b_name").agg(F.sum("item_total"))\n')
        self.assertEqual(set(s), {"a_id", "b_name", "item_total"})
        self.assertEqual(s["item_total"], "float")
        s = pa.guess_schema("def flatten_struct(df, col_name):\n    return df\n")
        self.assertEqual(s["struct_col"], "struct")
        s = pa.guess_schema("def f(df):\n    return [isinstance(x, MapType) or isinstance(x, ArrayType) for x in df.schema]\n")
        self.assertEqual((s["map_col"], s["array_col"]), ("map", "array"))

    def test_columns_named_only_on_the_other_side_are_still_found(self):
        import types
        a = pa.PySparkAdapter()
        old = 'def f(df):\n    return df.groupBy("a_id", "b_name").agg(F.sum("item_total"))\n'
        new = 'def f(df):\n    cols = ["a_id", "b_name"]\n    return df.groupBy(*cols).agg(F.sum("item_total"))\n'
        ns: dict = {}
        exec(old, {"F": None}, ns)
        a._sources = [old, new]
        self.assertEqual(set(a.infer_schema(types.SimpleNamespace(fn=ns["f"]))) , {"a_id", "b_name", "item_total"})

    def test_nested_kinds_become_spark_types(self):
        from fixwitness.equiv.adapter import Table
        if not RUNNABLE:
            self.skipTest("pyspark and Java needed")
        df = pa.to_frame(Table(["s", "m", "a"], [((1, "x"), {"k": 1}, [1, 2]), (None, None, None)]),
                         {"s": "struct", "m": "map", "a": "array"})
        self.assertEqual(df.schema.simpleString(), "struct<s:struct<a:bigint,b:string>,m:map<string,bigint>,a:array<bigint>>")


@unittest.skipUnless(RUNNABLE, "pyspark and Java needed")
class PySparkGapTests(_Base):
    def test_function_taking_two_frames_gets_a_verdict(self):
        old = '''
        def f(source_df: DataFrame, target_df: DataFrame) -> DataFrame:
            if set(source_df.columns) != set(target_df.columns):
                raise ValueError("schemas differ")
            return target_df.unionByName(source_df)
        '''
        same = old.replace("target_df.unionByName(source_df)", "source_df.unionByName(target_df)")
        drop = old.replace("set(source_df.columns) != set(target_df.columns)", "False")
        self.assertEqual(self.check(old, same, "f", "id=int,name=str")["verdict"], "PASS")
        r = self.check(old, drop, "f", "id=int,name=str")
        self.assertEqual(r["verdict"], "FAIL", r.get("reason"))   # the check is gone: the second frame lacking a column now returns

    def test_factory_taking_a_callable_is_applied_and_hostile_names_are_tried(self):
        old = '''
        from typing import Callable
        def f(fun: Callable[[str], str]):
            def _(df: DataFrame) -> DataFrame:
                return df.select(*[F.col(f"`{c}`").alias(fun(c)) for c in df.columns])
            return _
        '''
        same = old.replace('F.col(f"`{c}`").alias(fun(c)) for c in df.columns', 'F.col(f"`{c}`").alias(fun(c)) for c in list(df.columns)')
        new = '''
        from typing import Callable
        def f(fun: Callable[[str], str]):
            def _(df: DataFrame) -> DataFrame:
                return df.selectExpr(*[f"`{c}` AS `{fun(c)}`" for c in df.columns])
            return _
        '''
        self.assertEqual(self.check(old, same, "f", "id=int,name=str")["verdict"], "PASS")
        r = self.check(old, new, "f", "id=int,name=str")   # a renamed column that contains a backtick breaks the SQL text
        self.assertEqual(r["verdict"], "FAIL", r.get("reason"))

    def test_struct_column_function_gets_a_verdict_without_a_schema(self):
        old = '''
        def flatten_struct(df: DataFrame, col_name: str, separator: str = ":") -> DataFrame:
            fields = [f.name for f in df.schema[col_name].dataType.fields]
            return df.select("*", *[F.col(f"`{col_name}`.`{k}`").alias(col_name + separator + k) for k in fields]).drop(col_name)
        '''
        r = self.check(old, old.replace('col_name + separator + k', 'k + separator + col_name'), "flatten_struct")
        self.assertEqual(r["verdict"], "FAIL", r.get("reason"))
        r = self.check(old, old.replace("df.select(", "df.select( "), "flatten_struct")
        self.assertEqual(r["verdict"], "PASS", r.get("reason"))

    def test_old_raises_new_returns_is_a_divergence(self):
        old = '''
        def f(df: DataFrame) -> DataFrame:
            return df.select(*sorted(df.columns))
        '''
        new = '''
        def f(df: DataFrame) -> DataFrame:
            return df.selectExpr(*[f"`{c}`" for c in sorted(df.columns)])
        '''
        # a column name with a dot or a repeated name: the old code cannot select it by plain name, the new one can
        r = self.check(old, new, "f", "b=int,a=int")
        self.assertEqual(r["verdict"], "FAIL", r.get("reason"))

    def test_new_raises_old_returns_is_a_divergence(self):
        old = 'def f(df: DataFrame) -> DataFrame:\n    return df.selectExpr(*[f"`{c}`" for c in df.columns])\n'
        new = 'def f(df: DataFrame) -> DataFrame:\n    return df.selectExpr(*[c for c in df.columns])\n'
        self.assertEqual(self.check(old, new, "f", "b=int,a=int")["verdict"], "FAIL")

    def test_parameter_compared_with_constants_gets_one_of_them(self):
        old = '''
        def f(df: DataFrame, order: str) -> DataFrame:
            if order not in ["asc", "desc"]:
                raise ValueError(order)
            return df.orderBy("x") if order == "asc" else df.orderBy(F.col("x").desc())
        '''
        r = self.check(old, old.replace('"x") if', '"x").limit(100) if'), "f", "x=int")
        self.assertEqual(r["verdict"], "PASS", r.get("reason"))
        self.assertNotEqual(r["verdict"], "INCONCLUSIVE")

    def test_old_crash_that_new_survives_on_the_plain_input_is_said(self):
        old = 'def f(df: DataFrame) -> DataFrame:\n    return df.withColumn("y", F.col("x") / F.when(F.col("x") == 0, F.lit(None)).otherwise(F.col("x")))\n'
        old = 'def f(df: DataFrame) -> DataFrame:\n    n = df.count()\n    if n == 0:\n        raise ValueError("empty")\n    return df\n'
        new = 'def f(df: DataFrame) -> DataFrame:\n    return df\n'
        r = self.check(old, new, "f", "x=int")
        self.assertEqual(r["old_crashed_new_returns"], 1)
        self.assertTrue(any("error became output" in x for x in r["limits"]), r["limits"])


if __name__ == "__main__":
    unittest.main()
