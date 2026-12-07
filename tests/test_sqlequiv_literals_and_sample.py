import json
import tempfile
import unittest
from pathlib import Path

from fixwitness import sqlequiv as se

UR = {"t": {"u": "text"}}
try:
    import duckdb  # noqa: F401
    import sqlglot  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False
needs = unittest.skipUnless(HAVE, "needs sqlglot and duckdb")


class HarvestStrings(unittest.TestCase):
    def test_literal_variants(self):
        got = se.harvest_strings("select split_part(u, 'g=', 2) from t")
        for want in ("g=", "xg=", "g=x", "mg=", "a=1&g=v&b=2"):
            self.assertIn(want, got)

    def test_like_and_regex_fragments(self):
        got = se.harvest_strings("select 1 from t where u like '%ab_c%' or regexp_matches(u, '[?&]g=([^&]+)')")
        self.assertIn("g=", got)
        self.assertIn("ab", got)
        self.assertNotIn("%ab_c%", got)

    def test_dates_skipped_and_bounded(self):
        self.assertEqual(se.harvest_strings("select 1 where d > '2024-01-01'"), [])
        self.assertLessEqual(len(se.harvest_strings(*[f"select '{c}abc'" for c in "pqrstuvwxyz"])), 40)

    def test_unparseable_sql_falls_back(self):
        self.assertIn("zz", se.harvest_strings("select ((( 'zz'"))


@needs
class SubstringMatch(unittest.TestCase):
    def test_msg_vs_g_is_different(self):
        old = "select nullif(split_part(split_part(u, 'g=', 2), '&', 1), '') as p from t"
        new = "select nullif(regexp_extract(u, '[?&]g=([^&]+)', 1), '') as p from t"
        self.assertEqual(se.check_equivalence(old, new, UR)["verdict"], "different")

    def test_equivalent_rewrite_still_equivalent(self):
        a = "select u from t where u like '%g=%'"
        b = "select u from t where strpos(u, 'g=') > 0"
        self.assertEqual(se.check_equivalence(a, b, UR)["verdict"], "equivalent")


class SampleRows(unittest.TestCase):
    schema = {"t": {"id": "integer", "name": "text"}}
    # differ only on a value (a 4-character name) that is not in the built-in pool
    old = "select id from t"
    new = "select id from t where length(name) <> 4 or name is null"

    @needs
    def test_sample_catches_what_pool_misses(self):
        rows = {"t": [{"id": 1, "name": "Zed "}]}
        rec = se.check_equivalence(self.old, self.new, self.schema, sample_rows=rows)
        self.assertEqual(rec["verdict"], "different")
        ok, _ = se.replay_proof(rec)
        self.assertTrue(ok)

    def test_load_json_and_csv_dir(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "r.json").write_text(json.dumps({"t": [{"id": "3", "name": "q"}]}))
            self.assertEqual(se.load_sample_rows(str(Path(d) / "r.json"), self.schema), {"t": [{"id": 3, "name": "q"}]})
            (Path(d) / "csv").mkdir()
            (Path(d) / "csv" / "t.csv").write_text("id,name\n1,\n2,b\n")
            self.assertEqual(se.load_sample_rows(str(Path(d) / "csv"), self.schema),
                             {"t": [{"id": 1, "name": None}, {"id": 2, "name": "b"}]})

    def test_bad_rows_rejected(self):
        with self.assertRaises(se.EquivError):
            se.coerce_sample_rows({"nope": []}, self.schema)
        with self.assertRaises(se.EquivError):
            se.coerce_sample_rows({"t": [{"id": 1, "zzz": 1}]}, self.schema)
        with self.assertRaises(se.EquivError):
            se.coerce_sample_rows({"t": [{"id": "abc"}]}, self.schema)


if __name__ == "__main__":
    unittest.main()
