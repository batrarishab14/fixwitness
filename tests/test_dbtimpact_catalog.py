"""merge_catalog: catalog.json column types fill the empty columns of manifest seeds and sources; declared ones win."""
import pytest

pytest.importorskip("sqlglot")

import unittest

from fixwitness import dbtimpact


class MergeCatalogTest(unittest.TestCase):
    def test_fills_empty_and_keeps_declared(self):
        raw = {"nodes": {"seed.p.s": {"columns": {"id": {"name": "id", "data_type": "bigint"}}}},
               "sources": {"source.p.a.t": {"columns": {}}}}
        cat = {"nodes": {"seed.p.s": {"columns": {"ID": {"name": "ID", "type": "INTEGER"}, "x": {"name": "x", "type": "VARCHAR"}}}},
               "sources": {"source.p.a.t": {"columns": {"c": {"name": "c", "type": "DATE"}}}}}
        out = dbtimpact.merge_catalog(raw, cat)
        self.assertEqual(out["nodes"]["seed.p.s"]["columns"]["id"]["data_type"], "bigint")   # declared wins
        self.assertEqual(out["nodes"]["seed.p.s"]["columns"]["x"]["data_type"], "VARCHAR")
        self.assertEqual(out["sources"]["source.p.a.t"]["columns"]["c"]["data_type"], "DATE")

    def test_none_catalog_is_noop(self):
        raw = {"nodes": {}}
        self.assertIs(dbtimpact.merge_catalog(raw, None), raw)


if __name__ == "__main__":
    unittest.main()
