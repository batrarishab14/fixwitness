"""SQL dialect auto-detection: from a dbt profile or manifest, or words only one dialect has; always said."""
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fixwitness.config import load_config  # noqa: E402
from fixwitness.core import replay, run_check  # noqa: E402
from fixwitness.dbtmode import dbt_available  # noqa: E402
from fixwitness.dialect import detect_from_sql, probe, profile_adapter, sqlglot_dialect  # noqa: E402
from fixwitness.report import markdown  # noqa: E402

try:
    import sqlglot  # noqa: F401
    import duckdb  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@e.invalid", *args], cwd=cwd, check=True,
                   capture_output=True)


def put(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text).lstrip())
    return path


ORDERS = "id,customer_id,amount,status\n1,10,5.0,paid\n2,11,,paid\n3,10,7.5,refunded\n"


class DetectionTests(unittest.TestCase):
    def test_one_dialect_from_its_own_words(self):
        d, why = detect_from_sql(["select zeroifnull(sum(a)) from t"])
        self.assertEqual(d, "snowflake")
        self.assertIn("ZEROIFNULL", why)
        self.assertEqual(detect_from_sql(["select safe_divide(a, b) from `p.d.t`"])[0], "bigquery")
        self.assertEqual(detect_from_sql(["select top 5 a from [dbo].[t] with (nolock)"])[0], "tsql")

    def test_shared_syntax_is_not_enough(self):
        for sql in ("select a::int from t qualify row_number() over (order by a) = 1", "select a from t where b ilike 'x'",
                    "select count(*) from t"):
            self.assertIsNone(detect_from_sql([sql])[0], sql)

    def test_two_dialects_find_nothing_and_say_why(self):
        d, why = detect_from_sql(["select zeroifnull(a) from t", "select safe_cast(a as int) from t"])
        self.assertIsNone(d)
        self.assertIn("more than one dialect", why)

    def test_adapter_names_map_to_sqlglot_names(self):
        self.assertEqual(sqlglot_dialect("sqlserver"), "tsql") if HAVE else None
        self.assertIsNone(sqlglot_dialect("duckdb"))
        self.assertIsNone(sqlglot_dialect(None))

    def test_profile_with_one_adapter(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            put(tmp / "profiles.yml", """
                shop:
                  target: dev
                  outputs:
                    dev: {type: snowflake, account: a}
                    prod: {type: snowflake, account: b}
                other:
                  outputs:
                    dev: {type: bigquery}
                    prod: {type: postgres}
                """)
            adapter, how = profile_adapter("shop", [tmp])
            self.assertEqual(adapter, "snowflake")
            self.assertIn("profile 'shop'", how)
            adapter, why = profile_adapter("other", [tmp])
            self.assertIsNone(adapter)
            self.assertIn("different adapters", why)
            self.assertEqual(profile_adapter("missing", [tmp]), (None, None))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    @unittest.skipUnless(HAVE, "needs sqlglot and duckdb")
    def test_probe_reports_what_sqlglot_cannot_read(self):
        self.assertIsNone(probe(["select zeroifnull(a) from t"], "snowflake", "duckdb", {"t"}))
        self.assertIn("could not parse", probe(["select ((( from"], "snowflake", "duckdb", set()))


@unittest.skipUnless(HAVE, "needs sqlglot and duckdb")
class AutoDialectRunTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="fixwitness-dialect-"))
        self._old = os.getcwd()

    def tearDown(self):
        os.chdir(self._old)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def sql_repo(self, body: str) -> Path:
        repo = self.tmp / "repo"
        put(repo / "orders.csv", ORDERS)
        put(repo / "revenue.sql", body)
        git(repo, "init", "-q")
        git(repo, "add", ".")
        git(repo, "commit", "-q", "-m", "x")
        return repo

    def check(self, repo: Path, **kw):
        os.chdir(repo)
        return run_check(load_config(None, {"path": "revenue.sql", **kw}))

    def test_snowflake_only_function_is_translated_and_said(self):
        repo = self.sql_repo("select customer_id, count(*) as n, zeroifnull(sum(amount)) as total from orders group by 1\n")
        (repo / "revenue.sql").write_text(
            "select customer_id, count(amount) as n, zeroifnull(sum(amount)) as total from orders group by 1\n")
        proof = self.check(repo)
        self.assertEqual(proof["verdict"], "FAIL")  # without the dialect the original fails: INCONCLUSIVE
        self.assertEqual(proof["config"]["sql"]["dialect"], "snowflake")
        self.assertTrue(any(n.startswith("SQL dialect auto-detected: snowflake") and "ZEROIFNULL" in n
                            for n in proof["notes"]), proof["notes"])
        self.assertIn("SQL dialect auto-detected: snowflake", markdown(proof))   # shown in the terminal report
        self.assertTrue(replay(proof)["reproduced"])

    def test_explicit_dialect_wins_and_adds_no_note(self):
        repo = self.sql_repo("select customer_id, zeroifnull(sum(amount)) as t from orders group by 1\n")
        (repo / "revenue.sql").write_text("select customer_id, zeroifnull(sum(amount)) as t from orders group by 1 -- x\n")
        proof = self.check(repo, dialect="snowflake")
        self.assertFalse(any("auto-detected" in n for n in proof["notes"]))

    def test_two_dialects_are_not_guessed(self):
        repo = self.sql_repo("select zeroifnull(amount), safe_cast(id as int) from orders\n")
        (repo / "revenue.sql").write_text("select zeroifnull(amount), safe_cast(id as int) from orders -- y\n")
        proof = self.check(repo)
        self.assertTrue(any(n.startswith("SQL dialect not detected: the SQL has words of more than one dialect")
                            for n in proof["notes"]), proof["notes"])
        self.assertIsNone(proof["config"]["sql"]["dialect"])

    def test_plain_sql_stays_as_it_was(self):
        repo = self.sql_repo("select customer_id, count(*) as n from orders group by 1\n")
        (repo / "revenue.sql").write_text("select customer_id, count(amount) as n from orders group by 1\n")
        proof = self.check(repo)
        self.assertFalse(any("dialect" in n.lower() and "auto" in n for n in proof["notes"]))
        self.assertIsNone(proof["config"]["sql"]["dialect"])

    def test_failed_original_names_the_error_and_the_fix(self):
        repo = self.sql_repo("select customer_id, no_such_function_x(amount) as n from orders\n")
        (repo / "revenue.sql").write_text("select customer_id, no_such_function_x(amount) as n from orders -- y\n")
        proof = self.check(repo)
        self.assertEqual(proof["verdict"], "INCONCLUSIVE")
        self.assertTrue(any("no_such_function_x" in r and "--dialect" in r for r in proof["reasons"]), proof["reasons"])

    @unittest.skipUnless(dbt_available(), "needs dbt-core and dbt-duckdb")
    def test_dbt_profile_adapter(self):
        repo = self.tmp / "dbtrepo"
        put(repo / "dbt_project.yml", 'name: shop\nversion: "1.0"\nprofile: shop\nmodel-paths: ["models"]\nseed-paths: ["seeds"]\n')
        put(repo / "profiles.yml", "shop:\n  target: dev\n  outputs:\n    dev:\n      type: snowflake\n")
        put(repo / "seeds/orders.csv", ORDERS)
        put(repo / "models/revenue.sql",
            "select customer_id, count(*) as n, zeroifnull(sum(amount)) as total from {{ ref('orders') }} group by 1\n")
        put(repo / ".gitignore", "target/\n.fixwitness/\n")
        git(repo, "init", "-q")
        git(repo, "add", ".")
        git(repo, "commit", "-q", "-m", "x")
        (repo / "models/revenue.sql").write_text(
            "select customer_id, count(amount) as n, zeroifnull(sum(amount)) as total from {{ ref('orders') }} group by 1\n")
        os.chdir(repo)
        from fixwitness.changes import plan_items, run_items
        cfg = load_config(None, {})
        result = run_items(cfg, plan_items(cfg)[0])
        proof = result["checks"][0]["_proof"]
        self.assertEqual(proof["verdict"], "FAIL")
        self.assertTrue(any(n.startswith("SQL dialect auto-detected: snowflake (dbt profile 'shop'")
                            for n in proof["notes"]), proof["notes"])


if __name__ == "__main__":
    unittest.main()
