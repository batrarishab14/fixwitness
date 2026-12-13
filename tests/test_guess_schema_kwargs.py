"""O-C21: the column guess took the option value kind="mergesort" as a column name."""
import unittest

from fixwitness.equiv import pandas_adapter, polars_adapter


class PandasOptionKwargTests(unittest.TestCase):
    g = staticmethod(pandas_adapter.guess_schema)

    def test_option_strings_are_not_columns(self):
        self.assertEqual(set(self.g('df.sort_values("rep_id", kind="mergesort")')), {"rep_id"})
        self.assertEqual(set(self.g('df.sort_values(by="a", kind="mergesort", na_position="last")')), {"a"})
        self.assertEqual(set(self.g('df.drop_duplicates(subset=["a", "b"], keep="first")')), {"a", "b"})
        self.assertEqual(set(self.g('df.merge(o, on="k", how="left", suffixes=("_x", "_y"), validate="m:1")')), {"k"})

    def test_column_keywords_still_columns(self):
        self.assertEqual(set(self.g('df.merge(o, left_on="x", right_on="y", how="left")')), {"x", "y"})
        self.assertEqual(set(self.g('df.groupby("g", sort=False).agg({"v": "sum"})')) , {"g", "v"})


class PolarsOptionKwargTests(unittest.TestCase):
    g = staticmethod(polars_adapter.guess_schema)

    def test_join_suffix_not_a_column(self):
        self.assertEqual(set(self.g('df.join(o, on="k", how="left", suffix="_right")')), {"k"})

    def test_column_keywords_still_columns(self):
        self.assertEqual(set(self.g('df.join(o, left_on="x", right_on="y")')), {"x", "y"})
        self.assertEqual(set(self.g('df.sort("a")')), {"a"})


if __name__ == "__main__":
    unittest.main()
