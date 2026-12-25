"""Regression tests."""
import importlib.util
import math
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fixwitness import upgradecheck
from fixwitness.equiv import versiondiff
from fixwitness.equiv.versiondiff import dec, enc

HAVE_PANDAS = importlib.util.find_spec("pandas") is not None
CX = {"columns": ["k"], "rows": [[1]], "before": [[0, "a"]], "after": [[0, "b"]]}


def _fake_check(answers):
    def check(path, schema, spec_b, spec_a, **kw):
        return {"counterexample": answers[(spec_b, spec_a)], "versions": {
            "before": {"python": "3.12", "pandas": spec_b.split("==")[1]},
            "after": {"python": "3.12", "pandas": spec_a.split("==")[1]}}}
    return check


class SelfCheckGuardTest(unittest.TestCase):
    def run_with(self, answers):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "m.py"
            f.write_text("def f(df):\n    return df\n", encoding="utf-8")
            with mock.patch.object(versiondiff, "check_versions", side_effect=_fake_check(answers)):
                return upgradecheck.run_upgrade("pandas", f"{f}:f", before="1", after="2", schema="k=int")

    def test_same_version_disagreeing_with_itself_is_cant_tell_not_fail(self):
        rec = self.run_with({("pandas==1", "pandas==2"): CX, ("pandas==1", "pandas==1"): CX})
        self.assertEqual(rec["verdict"], "unverified", rec)
        self.assertIn("same version run twice", rec["detail"])

    def test_stable_version_keeps_the_fail(self):
        rec = self.run_with({("pandas==1", "pandas==2"): CX, ("pandas==1", "pandas==1"): None})
        self.assertEqual(rec["verdict"], "fail", rec)

    def test_no_difference_is_still_pass(self):
        rec = self.run_with({("pandas==1", "pandas==2"): None})
        self.assertEqual(rec["verdict"], "pass", rec)


@unittest.skipUnless(HAVE_PANDAS, "needs pandas")
class RandomOutputRealRunTest(unittest.TestCase):
    def test_random_ids_are_never_a_fail(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "m.py"
            f.write_text("import uuid\nSCHEMA = {'k': 'int', 'x': 'float'}\ndef f(df):\n    return df.assign(run_id=[uuid.uuid4().hex for _ in range(len(df))])\n",
                         encoding="utf-8")
            import pandas
            v = pandas.__version__   # both sides are this interpreter: the pins must name the pandas it imports
            with mock.patch.object(versiondiff, "ensure_env", side_effect=lambda spec: sys.executable):
                rec = upgradecheck.run_upgrade("pandas", f"{f}:f", before=v, after=v)
        self.assertEqual(rec["verdict"], "unverified", rec)


class ContainerByValueTest(unittest.TestCase):
    def same(self, a, b):
        return dec(enc(a)) == dec(enc(b))

    def test_dict_of_lists_none_and_nan_are_one_null(self):
        self.assertTrue(self.same({"k": [None, ""], "x": [math.nan, 1.5]}, {"k": [math.nan, ""], "x": [math.nan, 1.5]}))

    def test_a_changed_value_inside_a_dict_still_differs(self):
        self.assertFalse(self.same({"k": [None, ""]}, {"k": ["z", ""]}))
        self.assertFalse(self.same({"x": [1.5]}, {"x": [2.5]}))

    def test_returned_text_is_never_rewritten(self):
        # a string the code built is what the user sees: None -> NaN inside it stays a difference
        self.assertFalse(self.same("k\nNone", "k\nNaN"))

    def test_objects_fall_back_to_their_printed_text(self):
        class O:
            def __repr__(self):
                return "O()"
        self.assertEqual(dec(enc({"o": O()})), "{'o': O()}")

    @unittest.skipUnless(HAVE_PANDAS and importlib.util.find_spec("numpy"), "needs pandas and numpy")
    def test_numpy_arrays_and_frames_inside_a_dict(self):
        import numpy as np
        import pandas as pd
        a = {"k": np.array([None, ""], dtype=object), "x": np.array([np.nan, 1.5])}
        b = {"k": np.array([np.nan, ""], dtype=object), "x": np.array([np.nan, 1.5])}
        self.assertTrue(self.same(a, b))
        f1 = pd.DataFrame({"k": [None, ""], "x": [np.nan, 1.5]})
        f2 = pd.DataFrame({"k": [np.nan, ""], "x": [np.nan, 1.5]})
        self.assertTrue(self.same({"past": f1, "cov": None}, {"past": f2, "cov": None}))
        self.assertFalse(self.same({"past": f1}, {"past": f1.astype({"x": "float32"})}))   # a real dtype change stays
        self.assertFalse(self.same({"past": f1}, {"past": f1.iloc[::-1]}))                 # so does the index


class MoreContainersTest(unittest.TestCase):
    def same(self, a, b):
        return dec(enc(a)) == dec(enc(b))

    def test_library_container_compared_by_its_data(self):
        class Box:   # stands in for an awkward Array / chdb DataStore: printed text differs, data does not
            __module__ = "somelib.core"
            def __init__(self, rows, text):
                self.rows, self.text = rows, text
            def to_list(self):
                return self.rows
            def __repr__(self):
                return self.text
        self.assertTrue(self.same([Box([{"k": None}], "{k: None}")], [Box([{"k": math.nan}], "{k: nan}")]))
        self.assertFalse(self.same([Box([{"k": 1}], "{k: 1}")], [Box([{"k": 2}], "{k: 1}")]))

    @unittest.skipUnless(HAVE_PANDAS and importlib.util.find_spec("numpy"), "needs pandas and numpy")
    def test_object_and_pandas_text_dtypes_and_arrays(self):
        import numpy as np
        import pandas as pd
        self.assertTrue(self.same([["s", np.dtype("O")]], [["s", pd.StringDtype()]]))
        self.assertFalse(self.same([["y", np.dtype("int64")]], [["y", np.dtype("float64")]]))
        self.assertTrue(self.same([np.array(["k"], dtype=object)], [pd.array(["k"], dtype="string")]))
        self.assertFalse(self.same([np.array(["k"], dtype=object)], [pd.array(["j"], dtype="string")]))

    @unittest.skipUnless(HAVE_PANDAS and importlib.util.find_spec("numpy"), "needs pandas and numpy")
    def test_mixed_shape_rows_compare_objects_by_value(self):
        # callargs.combine's mixed-shape path used repr() of each row: a tuple holding a StringArray read as a change
        import numpy as np
        import pandas as pd
        from fixwitness.equiv.callargs import _canon_row
        self.assertEqual(_canon_row((np.array([[0.0]]), np.array(["x"], dtype=object))),
                         _canon_row((np.array([[0.0]]), pd.array(["x"], dtype="string"))))
        self.assertNotEqual(_canon_row((np.array([[0.0]]),)), _canon_row((np.array([[1.0]]),)))
        self.assertEqual(_canon_row((1, None, 2.0)), "(1, None, 2.0)")   # plain cells: unchanged text

    def test_worker_hash_seed_is_fixed(self):
        import os
        captured = {}

        class P:
            def __init__(self, *a, env=None, **k):
                captured.update(env or {})
        with mock.patch.object(versiondiff.subprocess, "Popen", P), mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("PYTHONHASHSEED", None)
            versiondiff._Worker(sys.executable)
        self.assertEqual(captured.get("PYTHONHASHSEED"), "0")


@unittest.skipUnless(importlib.util.find_spec("pyarrow"), "needs pyarrow")
class ArrowBytesTest(unittest.TestCase):
    def ipc(self, values, version, index_type="object", col_type="int64"):
        import pyarrow as pa
        meta = ('{"column_indexes": [{"name": null, "numpy_type": "%s"}], "columns": [{"name": "x", "numpy_type": "%s"}], '
                '"pandas_version": "%s", "creator": {"library": "pyarrow"}}' % (index_type, col_type, version))
        t = pa.table({"x": values}).replace_schema_metadata({b"pandas": meta.encode()})
        sink = pa.BufferOutputStream()
        with pa.ipc.new_stream(sink, t.schema) as w:
            w.write_table(t)
        return sink.getvalue().to_pybytes()

    def test_version_stamp_alone_is_not_a_difference(self):
        a, b = self.ipc([1, 2], "2.3.3"), self.ipc([1, 2], "3.1.2")
        self.assertNotEqual(a, b)
        self.assertEqual(dec(enc(a)), dec(enc(b)))

    def test_object_to_str_name_index_is_pandas_3_default_text(self):
        self.assertEqual(dec(enc(self.ipc([1, 2], "2.3.3"))), dec(enc(self.ipc([1, 2], "3.1.2", index_type="str"))))

    def test_a_changed_column_type_in_the_metadata_still_differs(self):
        self.assertNotEqual(dec(enc(self.ipc([1, 2], "2.3.3"))), dec(enc(self.ipc([1, 2], "3.1.2", col_type="float64"))))

    def test_a_changed_value_in_the_file_still_differs(self):
        self.assertNotEqual(dec(enc(self.ipc([1, 2], "2.3.3"))), dec(enc(self.ipc([1, 3], "3.1.2"))))

    def test_string_and_large_string_are_the_same_text(self):
        import pyarrow as pa

        def ipc(t):
            sink = pa.BufferOutputStream()
            with pa.ipc.new_stream(sink, t.schema) as w:
                w.write_table(t)
            return sink.getvalue().to_pybytes()
        a = ipc(pa.table({"s": pa.array(["a", None], pa.string())}))
        b = ipc(pa.table({"s": pa.array(["a", None], pa.large_string())}))
        self.assertEqual(dec(enc(a)), dec(enc(b)))
        c = ipc(pa.table({"s": pa.array([1, None], pa.int64())}))
        self.assertNotEqual(dec(enc(a)), dec(enc(c)))

    def test_other_bytes_are_compared_as_bytes(self):
        self.assertEqual(dec(enc(b"\x00\x01")), b"\x00\x01")


if __name__ == "__main__":
    unittest.main()
