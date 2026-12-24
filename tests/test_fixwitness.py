import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fixwitness.cases import CANARY_PREFIX, generate_cases  # noqa: E402
from fixwitness.compare import CompareOptions, compare, unstable_columns  # noqa: E402
from fixwitness.config import ConfigError, load_config  # noqa: E402
from fixwitness.core import dry_run, replay, run_check  # noqa: E402
from fixwitness.plan import PlanError  # noqa: E402
from fixwitness.runner import Invocation, RunConfigError, Side, build_command, no_network_available, run_side  # noqa: E402
from fixwitness.score import confidence  # noqa: E402

EXAMPLES = ROOT / "src" / "fixwitness" / "examples"
SAMPLE = "id,name,amount\n1,alpha,1.5\n2,beta,2.5\n3,gamma,3.5\n"


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                   cwd=cwd, check=True, capture_output=True)


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text).lstrip())
    return path


class TempDirTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="fixwitness-test-"))
        self._old = os.getcwd()
        # Programs fixwitness starts by name (python3 ...) must be the interpreter running the tests, so the
        # optional libraries installed in an unactivated virtualenv are found by them too.
        patcher = mock.patch.dict(os.environ, {"PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", "")})
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        os.chdir(self._old)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def repo(self, files: dict[str, str]) -> Path:
        repo = self.tmp / "repo"
        for rel, text in files.items():
            write(repo / rel, text)
        git(repo, "init", "-q")
        git(repo, "add", ".")
        git(repo, "commit", "-q", "-m", "original")
        return repo

    def check(self, **settings):
        return run_check(load_config(None, settings))


# ---------------------------------------------------------------- unit tests

class CaseGenerationTests(unittest.TestCase):
    S = SAMPLE.encode()

    def test_deterministic(self):
        a, b = generate_cases(self.S, seed=7), generate_cases(self.S, seed=7)
        self.assertEqual([(c.id, c.value, c.content) for c in a], [(c.id, c.value, c.content) for c in b])

    def test_numeric_column_gets_numeric_formats(self):
        cats = {c.category for c in generate_cases(self.S, columns=["amount"])}
        self.assertIn("numeric-format", cats)
        self.assertNotIn("unicode", cats)

    def test_attack_families_and_canaries(self):
        attacks = [c for c in generate_cases(self.S, columns=["name"], canary_dir="/tmp/x") if c.kind == "attack"]
        self.assertEqual({c.family for c in attacks},
                         {"command-injection", "code-injection", "path-traversal", "template-injection"})
        files = [c for c in attacks if c.oracle == "file"]
        self.assertEqual(len({c.canary for c in files}), len(files))
        for c in files:
            self.assertTrue(c.canary.startswith(CANARY_PREFIX))
            self.assertIn(c.canary.encode(), c.content)
        self.assertTrue(any(b"/tmp/x/" in c.content for c in files if c.family == "command-injection"))

    def test_date_and_duplicate_categories(self):
        s = b"id,day,amount\n1,2026-01-02,1\n2,2026-02-03,2\n3,2026-03-04,3\n"
        cases = generate_cases(s, columns=["day"])
        cats = {c.category for c in cases}
        self.assertIn("date-format", cats)
        self.assertIn("duplicate", cats)
        self.assertNotIn("unicode", cats)

    def test_review_category_changes_kind(self):
        cases = generate_cases(self.S, columns=["name"], review=["quotes"])
        self.assertEqual({c.kind for c in cases if c.category == "quotes"}, {"review"})

    def test_cap_keeps_attacks_and_file_cases(self):
        capped = generate_cases(self.S, columns=["amount"], max_cases=20)
        self.assertEqual(len(capped), 20)
        self.assertEqual(sum(c.kind == "attack" for c in capped), 13)
        self.assertEqual(sum(c.category == "file-structure" for c in capped), 3)

    def test_unknown_column(self):
        with self.assertRaises(ValueError):
            generate_cases(self.S, columns=["missing"])

    def test_structural_cases(self):
        incident = b"id;name;amount_v2;amount\n9;z;1;2\n"
        cases = generate_cases(self.S, incident=incident, attacks=False)
        by_cat = {}
        for c in cases:
            by_cat.setdefault(c.category, []).append(c)
        # schema: the incident's new column added to data the job already handles, and reordered columns
        added = [c for c in by_cat["schema"] if "amount_v2" in c.value]
        self.assertTrue(added)
        self.assertTrue(added[0].content.startswith(b"id,name,amount,amount_v2\n"))
        self.assertTrue(any("reverse" in c.value for c in by_cat["schema"]))
        # header-names: for every other delimiter, a header line with more of it than commas
        firsts = [c.content.decode().split("\n", 1)[0] for c in by_cat["header-names"]]
        for d in (";", "\t", "|"):
            self.assertTrue(any(f.count(d) > f.count(",") for f in firsts), d)
            # and a header record whose first physical line has the delimiter but no comma
            self.assertTrue(any(d in f and "," not in f for f in firsts), d)
        # delimiter-mix: quoted and unquoted forms, in a text column and in an added column
        values = {c.value for c in by_cat["delimiter-mix"]}
        self.assertIn('a; "b"', values)
        self.assertIn('a; "b" (unquoted)', values)
        self.assertTrue(any("added 'note' column" in v for v in values))

    def test_delimiter_mix_follows_review_of_its_characters(self):
        reviewed = generate_cases(self.S, columns=["name"], review=["shell-metachar", "quotes"], attacks=False)
        kinds = {c.value: c.kind for c in reviewed if c.category == "delimiter-mix"}
        self.assertEqual(kinds['a; "b"'], "review")           # ; and quotes
        self.assertEqual(kinds["a|b|c (unquoted)"], "review")   # | is a shell metacharacter
        self.assertEqual(kinds["a\tb\tc"], "valid")             # tabs only: neither category
        plain = generate_cases(self.S, columns=["name"], attacks=False)
        self.assertEqual({c.kind for c in plain if c.category == "delimiter-mix"}, {"valid"})

    def test_structural_cases_without_incident(self):
        cats = {c.category for c in generate_cases(self.S, columns=["amount"], attacks=False)}
        self.assertTrue({"schema", "header-names", "delimiter-mix"} <= cats)


class CompareTests(unittest.TestCase):
    def test_identical_and_same_data(self):
        o = CompareOptions()
        self.assertEqual(compare(b"a,b\n1,2\n", b"a,b\n1,2\n", o)[0], "identical")
        self.assertEqual(compare(b"a,b\n1,2\n", b'"a","b"\r\n"1","2"\r\n', o)[0], "same-data")

    def test_changed_reports_cell(self):
        status, details = compare(b"a,b\n1,2\n", b"a,b\n1,2.0\n", CompareOptions())
        self.assertEqual(status, "changed")
        self.assertIn("'2' -> '2.0'", details[0])

    def test_tolerance_unordered_ignore(self):
        self.assertEqual(compare(b"a\n0.1\n", b"a\n0.1000000001\n", CompareOptions(tolerance=1e-6))[0], "same-data")
        self.assertEqual(compare(b"a\n1\n2\n", b"a\n2\n1\n", CompareOptions(unordered=True))[0], "same-data")
        self.assertEqual(compare(b"a,t\n1,x\n", b"a,t\n1,y\n", CompareOptions(ignore_columns={"t"}))[0], "same-data")
        import re
        o = CompareOptions(ignore_patterns=[re.compile(r"\d{4}-\d\d-\d\d")])
        self.assertEqual(compare(b"a\nrun 2026-01-01\n", b"a\nrun 2026-02-02\n", o)[0], "same-data")

    def test_unstable_columns(self):
        cols, problem = unstable_columns(b"a,t\n1,x\n", b"a,t\n1,y\n")
        self.assertEqual((cols, problem), ({"t"}, None))


class RunnerTests(TempDirTest):
    def test_disallowed_program_and_shell_operators(self):
        with self.assertRaises(RunConfigError):
            build_command("curl {script} {input}", "s", "i", "o", allow_any=False)
        with self.assertRaises(RunConfigError):
            build_command("python3 {script} {input} | tee x", "s", "i", "o", allow_any=False)
        with self.assertRaises(RunConfigError):
            build_command("python3 {input}", "s", "i", "o", allow_any=False)

    def test_stdin_and_stdout_forms(self):
        cmd = build_command("python3 {script} < {input}", "s.py", "in.csv", "out.csv", False)
        self.assertEqual((cmd.argv, cmd.stdin_from_input, cmd.output_from), (["python3", "s.py"], True, "stdout"))
        cmd = build_command("python3 {script} {input} {output}", "a b;rm", "in", "out", False)
        self.assertEqual(cmd.argv[1], "a b;rm")
        self.assertEqual(cmd.output_from, "file")

    def test_timeout_kills_background_children(self):
        script = write(self.tmp / "slow.sh", "sleep 31.4159 &\nsleep 31.4159\n")
        inv = Invocation(template="bash {script} {input}", timeout=1)
        start = time.time()
        result = run_side(inv, Side("original", None, script), self.tmp / "case", b"x\n")
        self.assertTrue(result.timed_out)
        self.assertLess(time.time() - start, 10)
        time.sleep(0.3)
        left = subprocess.run(["pgrep", "-f", "sleep 31.4159"], capture_output=True, text=True).stdout.strip()
        self.assertEqual(left, "", "background processes must be killed")

    @unittest.skipUnless(no_network_available(), "needs unprivileged user namespaces")
    def test_no_network(self):
        script = write(self.tmp / "net.py", """
            import socket, sys
            try:
                socket.create_connection(("10.255.255.1", 80), timeout=2)
                print("net-ok")
            except OSError:
                print("net-blocked")
        """)
        inv = Invocation(template="python3 {script} {input}", no_network=True)
        result = run_side(inv, Side("original", None, script), self.tmp / "case", b"x\n")
        self.assertEqual(result.stdout.strip(), b"net-blocked")


class ScoreTests(unittest.TestCase):
    def test_score(self):
        self.assertEqual(confidence("FAIL", 100, True)["score"], 0)
        self.assertEqual(confidence("PASS", 30, True)["score"], 90)
        self.assertEqual(confidence("PASS", 30, False)["score"], 63)
        # a hundred variations of three kinds of change count as three pieces of evidence
        self.assertEqual(confidence("PASS", 100, True, kinds=3)["score"], 0)
        self.assertEqual(confidence("PASS", 100, True, kinds=30)["score"], 90)
        self.assertIn("Not a proof", confidence("PASS", 100, True)["limitation"])


class ConfigTests(unittest.TestCase):
    def test_unknown_setting_and_missing_target(self):
        with self.assertRaises(ConfigError):
            load_config(None, {"path": "x.py", "nonsense": 1})
        load_config(None, {})  # no file named: valid, it checks every change in the working tree
        with self.assertRaises(ConfigError):
            load_config(None, {}).require_target()  # ... but a single check needs one
        with self.assertRaises(ConfigError):
            load_config(None, {"before": "a.py"})


# ---------------------------------------------------------------- end to end

class ExampleBase(TempDirTest):
    def setUp(self):
        super().setUp()
        shutil.copytree(EXAMPLES, self.tmp / "examples")

    def example(self, folder, after):
        cfg = load_config(self.tmp / "examples" / folder / "fixwitness.toml",
                          {"after": str(self.tmp / "examples" / folder / after)})
        return run_check(cfg)


class ExampleTests(ExampleBase):
    def test_python_naive_fails_safe_passes(self):
        naive = self.example("python_eval", "clean_amounts_fix_naive.py")
        self.assertEqual(naive["verdict"], "FAIL")
        self.assertEqual(naive["cases"][0]["status"], "identical", "naive fix looks fine on the sample alone")
        safe = self.example("python_eval", "clean_amounts_fix_safe.py")
        self.assertEqual(safe["verdict"], "PASS")
        self.assertIn("code-injection", safe["security"]["families_reproduced"])
        # the score counts kinds of change checked, not raw inputs: a 3-column sample gives a modest score
        self.assertGreaterEqual(safe["confidence"]["score"], 60)
        self.assertIn("Not a proof", safe["confidence"]["limitation"])
        from fixwitness.report import markdown
        text = markdown(safe)
        self.assertIn("Why the score is", text)  # a PASS that is not HIGH says why
        self.assertIn("different kinds of change", text)
        self.assertGreater(safe["confidence"]["components"]["kinds_of_change_checked"], 0)

    def test_shell_naive_fails_safe_passes(self):
        self.assertEqual(self.example("shell_eval", "normalize_regions_fix_naive.sh")["verdict"], "FAIL")
        safe = self.example("shell_eval", "normalize_regions_fix_safe.sh")
        self.assertEqual(safe["verdict"], "PASS")
        self.assertIn("command-injection", safe["security"]["families_reproduced"])

    def test_unfixed_script_is_still_exploitable(self):
        proof = self.example("python_eval", "clean_amounts.py")
        self.assertEqual(proof["verdict"], "FAIL")
        self.assertFalse(proof["security"]["hole_closed"])

    def test_replay_and_tampering(self):
        proof = self.example("python_eval", "clean_amounts_fix_safe.py")
        self.assertTrue(replay(proof)["reproduced"])
        after = Path(proof["replay"]["after"])
        after.write_text(after.read_text() + "\n# edited\n")
        result = replay(proof)
        self.assertFalse(result["reproduced"])
        self.assertIn("changed", result["problems"][0])


class RepairModeTests(ExampleBase):
    def test_naive_repair_goes_green_but_turns_refunds_into_charges(self):
        proof = self.example("pipeline_repair", "load_payments_repair_naive.py")
        self.assertEqual((proof["incident"]["file"], proof["incident"]["status"]), ("incident.csv", "resolved"))
        self.assertIn("one row per input row", proof["incident"]["checks"])
        self.assertEqual(proof["verdict"], "FAIL")
        self.assertFalse(proof["security"]["checked"])
        details = " ".join(" ".join(d["details"]) for d in proof["differences"])
        self.assertIn("'-300' -> '300'", details)

    def test_safe_repair_passes(self):
        proof = self.example("pipeline_repair", "load_payments_repair_safe.py")
        self.assertEqual(proof["verdict"], "PASS", proof["reasons"])
        self.assertEqual(proof["incident"]["status"], "resolved")
        self.assertEqual(proof["confidence"]["components"]["reproduction_factor"], 1.0)
        self.assertGreaterEqual(proof["confidence"]["score"], 60)
        self.assertEqual(proof["security"]["payloads"], 0)

    def test_unrepaired_job_still_fails(self):
        proof = self.example("pipeline_repair", "load_payments.py")
        self.assertEqual(proof["verdict"], "FAIL")
        self.assertEqual(proof["incident"]["status"], "still-failing")

    def test_replay_checks_incident_file(self):
        proof = self.example("pipeline_repair", "load_payments_repair_safe.py")
        self.assertTrue(replay(proof)["reproduced"])
        inc = Path(proof["replay"]["incident"])
        inc.write_text(inc.read_text() + "P-9,Z,1.00\n")
        self.assertIn("incident", " ".join(replay(proof)["problems"]))

    def _repair(self, body: str, **extra):
        ex = self.tmp / "examples" / "pipeline_repair"
        write(ex / "repair_x.py", body)
        return run_check(load_config(ex / "fixwitness.toml", {"after": str(ex / "repair_x.py"), **extra}))

    REPAIR = """
        import csv, sys
        src, dst = sys.argv[1], sys.argv[2]
        with open(src, newline="", encoding="utf-8") as f, open(dst, "w", newline="", encoding="utf-8") as g:
            reader = csv.DictReader(f)
            writer = csv.DictWriter(g, fieldnames=reader.fieldnames + ["amount_cents"])
            writer.writeheader()
            for row in reader:
                try:
                    amount = float(row["amount"])
                except ValueError:
                    {handler}
                row["amount_cents"] = round(amount * 100)
                writer.writerow(row)
    """

    def test_repair_that_drops_rows_fails(self):
        proof = self._repair(self.REPAIR.replace("{handler}", "continue"))
        self.assertEqual(proof["incident"]["status"], "resolved-incorrectly")
        self.assertIn("rows were dropped", " ".join(proof["reasons"]))
        self.assertEqual(proof["verdict"], "FAIL")

    def test_repair_that_fills_zero_needs_expected_output(self):
        body = self.REPAIR.replace("{handler}", "amount = 0.0")
        self.assertEqual(self._repair(body)["verdict"], "PASS")  # invisible without the right answer
        ex = self.tmp / "examples" / "pipeline_repair"
        write(ex / "expected.csv", "payment_id,customer,amount,amount_cents\nP-3001,Acme Ltd,125.00,12500\n"
                                   "P-3002,Globex,\"1,250.00\",125000\nP-3003,Initech,42.75,4275\n")
        proof = self._repair(body, incident_expected=str(ex / "expected.csv"))
        self.assertEqual(proof["verdict"], "FAIL")
        self.assertEqual(proof["incident"]["status"], "resolved-incorrectly")
        safe = run_check(load_config(ex / "fixwitness.toml", {"incident_expected": str(ex / "expected.csv")}))
        self.assertEqual(safe["verdict"], "PASS", safe["reasons"])

    def test_attacks_off_generates_no_payloads(self):
        cases = generate_cases(SAMPLE.encode(), attacks=False)
        self.assertFalse([c for c in cases if c.kind == "attack"])


class StructuralRepairTests(TempDirTest):
    """Repairs that pass on the sample and the incident but change files the job already handled."""

    JOB = """
        import csv, sys

        def open_rows(f):
            {open_rows}

        def column(r):
            {column}

        with open(sys.argv[1], newline="") as f, open(sys.argv[2], "w", newline="") as g:
            w = csv.writer(g)
            w.writerow(["id", "cents"])
            for r in open_rows(f):
                w.writerow([r["id"], round(float(r[column(r)]) * 100)])
    """
    BY_NAME = "return csv.DictReader(f)"
    PRICE = 'return "price"'

    def _job(self, after_open=BY_NAME, after_column=PRICE, incident=""):
        write(self.tmp / "s.csv", "id,item,price\n1,pen,1.50\n2,ink,2.25\n3,pad,3.00\n")
        write(self.tmp / "inc.csv", incident)
        job = textwrap.dedent(self.JOB)
        write(self.tmp / "b.py", job.replace("{open_rows}", self.BY_NAME).replace("{column}", self.PRICE))
        write(self.tmp / "a.py", job.replace("{open_rows}", after_open).replace("{column}", after_column))
        return self.check(before=str(self.tmp / "b.py"), after=str(self.tmp / "a.py"),
                          sample=str(self.tmp / "s.csv"), incident=str(self.tmp / "inc.csv"),
                          attacks=False, output="csv")

    def test_fix_that_prefers_the_new_column_fails(self):
        incident = "id,item,price_eur\n7,cap,4.00\n"
        proof = self._job(after_column='return "price_eur" if "price_eur" in r else "price"', incident=incident)
        self.assertEqual(proof["incident"]["status"], "resolved")
        self.assertEqual(proof["verdict"], "FAIL")
        self.assertIn("schema", {d["category"] for d in proof["differences"]})
        good = self._job(after_column='return "price" if "price" in r else "price_eur"', incident=incident)
        self.assertEqual(good["verdict"], "PASS", good["reasons"])

    def test_fix_that_guesses_the_delimiter_from_the_first_line_fails(self):
        incident = "id;item;price\n7;cap;4.00\n"
        guess = ('h = f.readline(); f.seek(0); '
                 'return csv.DictReader(f, delimiter=";" if h.count(";") > h.count(",") else ",")')
        proof = self._job(after_open=guess, incident=incident)
        self.assertEqual(proof["incident"]["status"], "resolved")
        self.assertEqual(proof["verdict"], "FAIL")
        self.assertIn("header-names", {d["category"] for d in proof["differences"]})
        retry = ('text = f.read(); rows = list(csv.DictReader(text.splitlines())); '
                 'return rows if rows and "price" in rows[0] else list(csv.DictReader(text.splitlines(), delimiter=";"))')
        good = self._job(after_open=retry, incident=incident)
        self.assertEqual(good["verdict"], "PASS", good["reasons"])

    def test_fix_that_sniffs_the_delimiter_fails(self):
        incident = "id;item;price\n7;cap;4.00\n"
        sniff = ('d = csv.Sniffer().sniff(f.read(4096), delimiters=",;").delimiter; f.seek(0); '
                 'return csv.DictReader(f, delimiter=d)')
        proof = self._job(after_open=sniff, incident=incident)
        self.assertEqual(proof["incident"]["status"], "resolved")
        self.assertEqual(proof["verdict"], "FAIL")


class RewriteTests(TempDirTest):
    def test_shell_script_rewritten_in_python(self):
        shutil.copy(EXAMPLES / "shell_eval" / "normalize_regions_fix_safe.sh", self.tmp / "legacy.sh")
        shutil.copy(EXAMPLES / "shell_eval" / "sample.csv", self.tmp / "sample.csv")
        good = """
            import string, sys
            UP = str.maketrans(string.ascii_lowercase, string.ascii_uppercase)
            lines = open(sys.argv[1], newline="").read().split("\\n")
            with open(sys.argv[2], "w", newline="") as g:
                g.write(lines[0] + "\\n")
                for line in lines[1:]:
                    if line:
                        rid, region, amount = (line.split(",", 2) + ["", ""])[:3]
                        g.write(f"{rid},{' '.join(region.split()).translate(UP)},{amount}\\n")
        """
        write(self.tmp / "rewrite.py", good)
        args = dict(before=str(self.tmp / "legacy.sh"), after=str(self.tmp / "rewrite.py"), columns=["region"],
                    attacks=False)
        proof = self.check(**args)
        self.assertEqual(proof["config"]["run"], "bash {script} {input} {output}")
        self.assertEqual(proof["config"]["run_after"], "python3 {script} {input} {output}")
        self.assertEqual(proof["verdict"], "PASS", proof["reasons"])
        write(self.tmp / "rewrite.py", good.replace("' '.join(region.split())", "region.strip()"))
        self.assertEqual(self.check(**args)["verdict"], "FAIL")


class AutoDetectTests(TempDirTest):
    def test_stdout_and_stdin_scripts_are_detected(self):
        write(self.tmp / "s.csv", SAMPLE)
        write(self.tmp / "out_before.py", """
            import csv, sys
            for r in csv.DictReader(open(sys.argv[1])):
                print(r["id"], eval(r["amount"]))
        """)
        write(self.tmp / "out_after.py", """
            import csv, sys
            for r in csv.DictReader(open(sys.argv[1])):
                s = r["amount"].strip()
                try:
                    v = int(s, 0)
                except ValueError:
                    v = float(s)
                print(r["id"], v)
        """)
        proof = self.check(before=str(self.tmp / "out_before.py"), after=str(self.tmp / "out_after.py"),
                           columns=["amount"])
        self.assertEqual(proof["config"]["run"], "python3 {script} {input}")
        self.assertEqual(proof["verdict"], "PASS")

        write(self.tmp / "in_before.py", "import sys\nfor line in sys.stdin: print(eval(line.split(',')[2]) if line[0].isdigit() else line.strip())\n")
        write(self.tmp / "in_after.py", "import sys\nfor line in sys.stdin: print(float(line.split(',')[2]) if line[0].isdigit() else line.strip())\n")
        summary = dry_run(load_config(None, {"before": str(self.tmp / "in_before.py"),
                                             "after": str(self.tmp / "in_after.py")}))
        self.assertEqual(summary["run"], "python3 {script} < {input}")
        self.assertIn("sample: found s.csv", " ".join(summary["notes"]))

    def test_sample_discovery_errors(self):
        write(self.tmp / "a.py", "print(1)\n")
        write(self.tmp / "b.py", "print(1)\n")
        with self.assertRaises(PlanError):
            dry_run(load_config(None, {"before": str(self.tmp / "a.py"), "after": str(self.tmp / "b.py")}))
        write(self.tmp / "x.csv", SAMPLE)
        write(self.tmp / "y.csv", SAMPLE)
        with self.assertRaises(PlanError) as ctx:
            dry_run(load_config(None, {"before": str(self.tmp / "a.py"), "after": str(self.tmp / "b.py")}))
        self.assertIn("several files could be the sample", str(ctx.exception))


class RobustnessTests(TempDirTest):
    def test_nondeterministic_column_is_ignored(self):
        write(self.tmp / "s.csv", SAMPLE)
        body = """
            import csv, sys, uuid
            r = csv.DictReader(open(sys.argv[1])); w = csv.writer(open(sys.argv[2], "w", newline=""))
            w.writerow(["id", "amount", "run_id"])
            for row in r:
                w.writerow([row["id"], {expr}, uuid.uuid4().hex])
        """
        write(self.tmp / "b.py", body.replace("{expr}", "eval(row['amount'])"))
        helper = "def num(s):\n    s = s.strip()\n    try:\n        return int(s, 0)\n    except ValueError:\n        return float(s)\n"
        (self.tmp / "a.py").write_text(helper + textwrap.dedent(body).lstrip().replace("{expr}", "num(row['amount'])"))
        args = dict(before=str(self.tmp / "b.py"), after=str(self.tmp / "a.py"), sample=str(self.tmp / "s.csv"),
                    columns=["amount"])
        proof = self.check(**args)
        self.assertEqual(proof["config"]["auto_ignored_columns"], ["run_id"])
        self.assertEqual(proof["verdict"], "PASS", proof["reasons"])
        self.assertEqual(self.check(**args, auto_ignore_unstable=False)["verdict"], "FAIL")

    def test_tolerance_and_unordered(self):
        write(self.tmp / "s.csv", "id,x\n1,1.5\n2,2.5\n3,3.5\n")
        write(self.tmp / "b.py", """
            import csv, sys
            rows = list(csv.DictReader(open(sys.argv[1])))
            print("id,y")
            for r in rows: print(r["id"] + "," + repr(round(float(r["x"]) * 0.1, 12)))
        """)
        write(self.tmp / "a.py", """
            import csv, sys
            rows = list(csv.DictReader(open(sys.argv[1])))
            print("id,y")
            for r in reversed(rows): print(r["id"] + "," + repr(float(r["x"]) / 10))
        """)
        args = dict(before=str(self.tmp / "b.py"), after=str(self.tmp / "a.py"), sample=str(self.tmp / "s.csv"),
                    columns=["x"], output="csv")
        self.assertEqual(self.check(**args)["verdict"], "FAIL")
        self.assertEqual(self.check(**args, tolerance=1e-9, unordered=True)["verdict"], "PASS")

    def test_template_and_path_traversal_payloads(self):
        write(self.tmp / "s.csv", "id,region\n1,north\n2,south\n3,east\n")
        write(self.tmp / "b.py", """
            import csv, os, re, sys
            os.makedirs("parts", exist_ok=True)
            out = open(sys.argv[2], "w")
            out.write("id,label\\n")
            for r in csv.DictReader(open(sys.argv[1])):
                label = re.sub(r"\\{\\{(.*?)\\}\\}", lambda m: str(eval(m.group(1), {"__builtins__": {}})), r["region"])
                open(os.path.join("parts", r["region"] + ".txt"), "w").write(r["id"])
                out.write(r["id"] + "," + label.replace(",", " ").replace("\\n", " ") + "\\n")
        """)
        write(self.tmp / "a.py", """
            import csv, os, sys
            os.makedirs("parts", exist_ok=True)
            out = open(sys.argv[2], "w")
            out.write("id,label\\n")
            for r in csv.DictReader(open(sys.argv[1])):
                open(os.path.join("parts", os.path.basename(r["region"]) + ".txt"), "w").write(r["id"])
                out.write(r["id"] + "," + r["region"].replace(",", " ").replace("\\n", " ") + "\\n")
        """)
        proof = self.check(before=str(self.tmp / "b.py"), after=str(self.tmp / "a.py"),
                           sample=str(self.tmp / "s.csv"), columns=["region"], attacks=True)
        fams = set(proof["security"]["families_reproduced"])
        self.assertIn("template-injection", fams)
        self.assertIn("path-traversal", fams)
        self.assertTrue(proof["security"]["hole_closed"])


class GitModeTests(TempDirTest):
    BEFORE = """
        import csv, sys
        src, dst = sys.argv[1], sys.argv[2]
        with open(src, newline="") as f, open(dst, "w", newline="") as g:
            r = csv.DictReader(f); w = csv.DictWriter(g, fieldnames=r.fieldnames)
            w.writeheader()
            for row in r:
                row["amount"] = eval(row["amount"])
                w.writerow(row)
    """
    SAFE = BEFORE.replace('eval(row["amount"])', 'num(row["amount"])').replace(
        "import csv, sys", "import csv, sys\n"
        "        def num(s):\n            s = s.strip()\n            try:\n                return int(s, 0)\n"
        "            except ValueError:\n                return float(s)")

    def test_one_line_usage(self):
        repo = self.repo({"etl/clean.py": self.BEFORE, "etl/sample.csv": SAMPLE})
        write(repo / "etl/clean.py", self.SAFE)
        os.chdir(repo)
        proof = self.check(path="etl/clean.py", columns=["amount"])
        self.assertEqual(proof["inputs"]["mode"], "git")
        self.assertEqual(proof["inputs"]["target"], "etl/clean.py")
        self.assertEqual(proof["config"]["run"], "python3 {script} {input} {output}")
        self.assertEqual(proof["verdict"], "PASS", proof["reasons"])
        from fixwitness.report import write_outputs
        path = write_outputs(proof, repo / ".fixwitness")
        self.assertTrue(replay(json.loads(path.read_text()))["reproduced"], "proof output must not affect replay")

    def test_multi_file_fix_with_command(self):
        repo = self.repo({
            "etl/run.py": "import sys\nfrom helpers import parse\nimport csv\n"
                          "r = csv.DictReader(open(sys.argv[1]))\nprint('id,amount')\n"
                          "for row in r: print(row['id'] + ',' + str(parse(row['amount'])))\n",
            "etl/helpers.py": "def parse(s):\n    return eval(s)\n",
            "data/sample.csv": SAMPLE,
        })
        write(repo / "etl/helpers.py", "def parse(s):\n    return float(s)\n")
        os.chdir(repo)
        proof = self.check(command="python3 etl/run.py {input}", sample="data/sample.csv", columns=["amount"])
        self.assertEqual([c["path"] for c in proof["inputs"]["changed"]], ["etl/helpers.py"])
        self.assertEqual(proof["verdict"], "FAIL")  # float() turns 1200 into 1200.0
        self.assertTrue(proof["security"]["hole_closed"])

    def test_no_changes_is_an_error(self):
        repo = self.repo({"etl/clean.py": self.BEFORE, "etl/sample.csv": SAMPLE})
        os.chdir(repo)
        with self.assertRaises(PlanError):
            self.check(path="etl/clean.py")


ORDERS = "order_id,customer_id,amount,status\n1,10,12.50,paid\n2,10,300.75,paid\n3,11,99.99,refunded\n4,12,5.25,paid\n"
CUSTOMERS = "customer_id,name,region\n10,Acme Ltd,east\n11,Globex,west\n12,Initech,east\n"
REVENUE = """
    select c.region, sum(o.amount) as revenue, count(*) as orders
    from orders o
    join customers c on c.customer_id = o.customer_id
    where o.status = 'paid'
    group by c.region
"""


class SqlUnitTests(unittest.TestCase):
    def test_run_query_types_nulls_and_order(self):
        from fixwitness.sql import make_bundle, run_query, table_types
        t = {"orders": ORDERS.replace("5.25", "").encode()}
        types = {"orders": table_types(ORDERS.encode())}
        self.assertEqual(types["orders"], {"order_id": "integer", "customer_id": "integer", "amount": "number",
                                           "status": "text"})
        out = run_query("select order_id, amount from orders order by order_id desc", make_bundle(t, types),
                        engine="sqlite", ordered=True).decode()
        self.assertEqual(out.splitlines(), ["order_id,amount", "4,", "3,99.99", "2,300.75", "1,12.5"])
        unordered = run_query("select order_id from orders order by order_id desc", make_bundle(t, types),
                              engine="sqlite").decode()
        self.assertEqual(unordered.splitlines()[1:], ["1", "2", "3", "4"])  # compared as a set: sorted

    def test_values_that_do_not_fit_the_column_type_fail_the_load(self):
        from fixwitness.sql import SqlError, make_bundle, run_query, table_types
        types = {"orders": table_types(ORDERS.encode())}
        bad = make_bundle({"orders": ORDERS.replace("12.50", '"1,250"').encode()}, types)
        with self.assertRaises(SqlError):
            run_query("select * from orders", bad, engine="sqlite")

    def test_dbt_rendering(self):
        from fixwitness.sql import SqlError, render_dbt
        sql = "{{ config(materialized='table') }}\nselect * from {{ ref('stg_orders') }} o " \
              "join {{ source('crm', 'customers') }} c using (customer_id) {# note #}"
        self.assertEqual(render_dbt(sql).strip(), "select * from stg_orders o join customers c using (customer_id)")
        self.assertEqual(render_dbt("select * from {{ ref('pkg', 'model_x') }}").strip(), "select * from model_x")
        with self.assertRaises(SqlError):
            render_dbt("select {{ dbt_utils.star(ref('x')) }} from t")
        with self.assertRaises(SqlError):
            render_dbt("{% if is_incremental() %} where 1=1 {% endif %}")

    def test_cases_vary_one_table_at_a_time_and_skip_unloadable(self):
        from fixwitness.sql import generate_sql_cases, read_bundle, table_types
        tables = {"orders": ORDERS.encode(), "customers": CUSTOMERS.encode()}
        types = {k: table_types(v) for k, v in tables.items()}
        cases = generate_sql_cases(tables, types, rows=3, max_cases=300)
        self.assertTrue(cases)
        for c in cases:
            got, _ = read_bundle(c.content)
            changed = [t for t in tables if got[t].encode() != tables[t]]
            self.assertLessEqual(len(changed), 1, c.value)
        self.assertTrue(any(c.column == "customers.customer_id" and c.category == "duplicate" for c in cases))
        self.assertFalse(any(c.category == "header-names" for c in cases))
        only = generate_sql_cases(tables, types, columns=["orders.amount"])
        self.assertEqual({c.column for c in only} - {"orders"}, {"orders.amount"})
        with self.assertRaises(ValueError):
            generate_sql_cases(tables, types, columns=["customer_id"])  # in both tables: ambiguous

    def test_cases_do_not_each_hold_every_table(self):
        """dbt_jira's 17 MB comment seed: every case held a copy of every table and fixwitness grew
        past 5 GB before the cap. The cases now share the tables and build their input when read."""
        import tracemalloc
        from fixwitness.sql import generate_sql_cases, make_bundle, read_bundle, table_types
        big = "id,body\n" + "".join(f"{i},{'x' * 20_000}\n" for i in range(100))  # 2 MB, unchanged
        tables = {"orders": ORDERS.encode(), "customers": CUSTOMERS.encode(), "comments": big.encode()}
        types = {k: table_types(v) for k, v in tables.items()}
        tracemalloc.start()
        try:
            cases = generate_sql_cases(tables, types, columns=["orders.amount", "customers.customer_id"],
                                       rows=3, max_cases=300)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertGreater(len(cases), 20)
        self.assertLess(peak, 40 * 2**20, f"{len(cases)} cases took {peak / 2**20:.0f} MB")  # a copy each: 40+ MB
        got, _ = read_bundle(cases[0].content)
        self.assertEqual(got["comments"], big)  # the whole table still reaches the run
        self.assertEqual(cases[0].content, cases[0].content)
        self.assertIn("comments", read_bundle(make_bundle(tables, types))[0])
        self.assertNotIn("x" * 100, repr(cases[0]))


class LinkedKeysTests(TempDirTest):
    """Samples taken table by table rarely join; their keys are linked so join logic is exercised."""
    ORD = "order_id,customer_id,amount\n1,90,10\n2,91,20\n3,92,30\n4,93,40\n"
    CUS = "id,region\n1,EU\n2,US\n3,EU\n"

    def test_link_tables(self):
        from fixwitness.sql import link_tables, table_types
        tables = {"orders": self.ORD.encode(), "customers": self.CUS.encode()}
        types = {t: table_types(v) for t, v in tables.items()}
        linked, links = link_tables(tables, types)
        self.assertEqual(links, ["orders.customer_id -> customers.id"])
        self.assertIn(b"1,1,10\n2,1,20\n3,2,30\n4,2,40", linked["orders"])  # one to many: two orders per customer
        self.assertEqual(linked["customers"], tables["customers"])
        self.assertEqual(link_tables(linked, types)[1], [])  # keys that already join are left alone
        both = {"orders": self.ORD.encode(), "customers": self.CUS.encode(), "customer": self.CUS.encode()}
        self.assertEqual(link_tables(both, {t: table_types(v) for t, v in both.items()})[1], [])  # ambiguous

    def test_link_table_with_two_suffixes(self):
        # `conversation_history_data` is the table of `conversation_id`: both suffixes come off (intercom seeds)
        from fixwitness.sql import _names_for, link_tables, table_types
        self.assertIn("conversation", _names_for("conversation_history_data"))
        tables = {"conversation_history_data": b"id,note\n10,a\n11,b\n",
                  "conversation_contact_history_data": b"contact_id,conversation_id\n5,900\n6,901\n"}
        types = {t: table_types(v) for t, v in tables.items()}
        links = link_tables(tables, types)[1]
        self.assertIn("conversation_contact_history_data.conversation_id -> conversation_history_data.id", links)

    def test_exact_types_respected(self):
        from fixwitness.sql import fits_exact, link_tables, table_types
        self.assertTrue(fits_exact("2147483647", "integer"))
        self.assertFalse(fits_exact("2147483648", "integer"))
        self.assertTrue(fits_exact("2147483648", "bigint"))
        self.assertFalse(fits_exact("north-east", "timestamp without time zone"))
        self.assertTrue(fits_exact("", "integer"))
        tables = {"orders": self.ORD.encode(), "customers": b"id,region\n5000000000,EU\n5000000001,US\n"}
        types = {t: table_types(v) for t, v in tables.items()}
        exact = {"orders": {"customer_id": "integer"}, "customers": {"id": "bigint"}}
        self.assertEqual(link_tables(tables, types, exact=exact)[1], [])  # BIGINT keys don't fit INTEGER

    def test_link_table_fans_out_both_ways(self):
        """A link table with two keys: each side gets several rows, and every pair is distinct."""
        from fixwitness.sql import link_tables, table_types
        tables = {"interview_feedback": b"feedback_form_id,interview_id\n90,70\n91,71\n92,72\n93,73\n",
                  "feedback_form": b"id,deleted_at\n1,\n2,\n3,\n", "interview": b"id,subject\n5,a\n6,b\n7,c\n"}
        types = {t: table_types(v) for t, v in tables.items()}
        linked, links = link_tables(tables, types)
        self.assertEqual(len(links), 2)
        rows = [tuple(l.split(",")) for l in linked["interview_feedback"].decode().split()[1:]]
        self.assertEqual(len(set(rows)), len(rows))
        self.assertGreater(len(rows) - len({r[0] for r in rows}), 0)  # a form with two interviews
        self.assertGreater(len(rows) - len({r[1] for r in rows}), 0)  # an interview with two forms

    def test_join_logic_change_is_seen_only_with_linked_keys(self):
        write(self.tmp / "orders.csv", self.ORD)
        write(self.tmp / "customers.csv", self.CUS)
        before = "select c.region, sum(o.amount) as total from orders o join customers c on c.id = o.customer_id group by c.region"
        write(self.tmp / "before.sql", before)
        write(self.tmp / "after.sql", before.replace("group by", "where c.region <> 'US' group by"))
        proof = self.check(before=str(self.tmp / "before.sql"), after=str(self.tmp / "after.sql"), engine="sqlite",
                           tables={"orders": str(self.tmp / "orders.csv"), "customers": str(self.tmp / "customers.csv")})
        self.assertEqual(proof["verdict"], "FAIL")
        self.assertTrue(any("did not join" in n and "orders.customer_id -> customers.id" in n for n in proof["notes"]))
        self.assertEqual(proof["cases"][0]["status"], "identical")  # the tables as given: nothing joins


class DbtWarehouseUnitTests(TempDirTest):
    def test_profile_keeps_secrets_out(self):
        from fixwitness.dbtmode import _warehouse_profile
        path = self.tmp / "profiles.yml"
        kind = _warehouse_profile(path, "shop", "postgres://ci@db.internal:5433/analytics", "fw_0123456789")
        text = path.read_text()
        self.assertEqual(kind, "postgres")
        for want in ("type: postgres", 'host: "db.internal"', "port: 5433", 'dbname: "analytics"',
                     'schema: "fw_0123456789"', "env_var('PGPASSWORD'"):
            self.assertIn(want, text)
        from fixwitness.warehouse import WarehouseError
        with self.assertRaises(WarehouseError):
            _warehouse_profile(path, "shop", "postgres://ci:secret@db/analytics", "fw_0123456789")

    def test_schema_variables(self):
        from fixwitness.dbtmode import schema_variables
        write(self.tmp / "dbt_project.yml", "name: z\nvars:\n  zendesk_schema: zendesk_integration_tests\n"
                                            "  zendesk_history_schema: zendesk_integration_tests\n"
                                            "  zendesk:\n    zendesk_ticket_identifier: \"ticket_data\"\n")
        self.assertEqual(schema_variables(self.tmp, "zendesk_integration_tests"),
                         ["zendesk_history_schema", "zendesk_schema"])
        self.assertEqual(schema_variables(self.tmp, "other"), [])
        # Not set by the project: the default of the variable in an installed package.
        write(self.tmp / "dbt_packages/klaviyo_source/models/src_klaviyo.yml",
              "sources:\n  - name: klaviyo\n    schema: \"{{ var('klaviyo_schema', 'klaviyo') }}\"\n")
        self.assertEqual(schema_variables(self.tmp, "klaviyo"), ["klaviyo_schema"])

    def test_reserved_words_are_quoted(self):
        from fixwitness.warehouse import ident
        self.assertEqual(ident("orders", "postgres"), "orders")
        self.assertEqual(ident("user", "postgres"), '"user"')
        self.assertEqual(ident("default", "postgres"), '"default"')
        self.assertEqual(ident("end", "bigquery"), "`end`")
        self.assertEqual(ident("Order Total", "postgres"), '"Order Total"')
        self.assertEqual(ident("Amount", "postgres", exact=True), '"Amount"')

    def test_targets_named_after_the_adapter(self):
        from fixwitness.dbtmode import _profile, _warehouse_profile
        _profile(self.tmp / "a.yml", "shop", self.tmp / "x.duckdb", "main")
        self.assertIn("target: duckdb", (self.tmp / "a.yml").read_text())
        _warehouse_profile(self.tmp / "b.yml", "shop", "postgres://ci@h/db", "fw_0123456789")
        self.assertIn("target: postgres", (self.tmp / "b.yml").read_text())

    def test_private_schemas_only(self):
        from fixwitness.warehouse import WarehouseError, _schemas
        with self.assertRaises(WarehouseError):
            _schemas("postgres://ci@localhost/test", "analytics")

    def test_seed_table_as_dbt_loads_it(self):
        from fixwitness.dbtmode import seed_table
        write(self.tmp / "new.csv", "id,amount,amount,note\n1, ,5,null\n2,3,4,N/A\n")
        write(self.tmp / "old.csv", "id,amount,end_date\n1,2,2020-01-01\n")
        out = seed_table([self.tmp / "new.csv", self.tmp / "old.csv"], self.tmp / "s.csv",
                         stored=["id", "amount", "amount_2", "note"])
        self.assertEqual(out.read_text().split(), ["id,amount,amount_2,note,end_date", "1,,5,,", "2,3,4,,"])

    def test_compile_cache(self):
        from fixwitness import dbtmode
        tree = self.tmp / "tree"
        write(tree / "proj/dbt_project.yml", "name: p\n")
        write(tree / "proj/models/a.sql", "select 1 as x\n")
        write(tree / "proj/target/manifest.json", "{}")  # build output: not part of the key
        k1 = dbtmode.tree_key(tree, tree / "proj", None)
        write(tree / "proj/target/run_results.json", "{}")
        self.assertEqual(dbtmode.tree_key(tree, tree / "proj", None), k1)
        self.assertNotEqual(dbtmode.tree_key(tree, tree / "proj", "postgres://ci@h/db"), k1)
        write(tree / "proj/models/a.sql", "select 2 as x\n")
        self.assertNotEqual(dbtmode.tree_key(tree, tree / "proj", None), k1)
        cache = self.tmp / "cache"
        old = os.environ.get(dbtmode.CACHE_ENV)
        os.environ[dbtmode.CACHE_ENV] = str(cache)
        try:
            key = dbtmode.tree_key(tree, tree / "proj", None)
            write(cache / "dbt" / key / "manifest.json", '{"cached": true}')
            notes = []
            got = dbtmode.compile_cached(tree, tree / "proj", self.tmp / "out", notes)
            self.assertEqual(json.loads(got.read_text()), {"cached": True})
            self.assertTrue(any("reused an identical earlier compile" in n for n in notes))
            os.environ[dbtmode.CACHE_ENV] = "off"
            self.assertIsNone(dbtmode.cache_dir())
        finally:
            if old is None:
                os.environ.pop(dbtmode.CACHE_ENV, None)
            else:
                os.environ[dbtmode.CACHE_ENV] = old

    def test_kinds_of_warehouse_types(self):
        from fixwitness.sql import kind_of
        for sql_type, kind in [("double precision", "number"), ("timestamp without time zone", "timestamp"),
                               ("character varying", "text"), ("NUMBER(38,0)", "integer"), ("NUMBER(18,2)", "number"),
                               ("INT64", "integer"), ("FLOAT64", "number"), ("BOOL", "boolean"),
                               ("TIMESTAMP_NTZ", "timestamp"), ("STRING", "text"), ("BIGNUMERIC", "number")]:
            self.assertEqual(kind_of(sql_type), kind, sql_type)


class DbtContractTests(TempDirTest):
    """The project's own dbt tests (unique, not_null, accepted_values) are rules on the inputs: a
    difference only on data that breaks them is reviewed, not failed."""
    R = staticmethod(lambda n: f'"memory"."main"."{n}"')

    def _manifest(self, stg_sql, mart_sql, tests=True):
        R = self.R

        def node(kind, name, code=None, deps=()):
            return {"resource_type": kind, "name": name, "package_name": "shop", "language": "sql",
                    "original_file_path": f"seeds/{name}.csv" if kind == "seed" else f"models/{name}.sql",
                    "relation_name": R(name), "config": {"materialized": "table"},
                    "depends_on": {"nodes": list(deps)}, **({"compiled_code": code} if code else {})}

        def test(name, test_name, model, column, **kw):
            return {"resource_type": "test", "name": name, "package_name": "shop", "config": {"enabled": True},
                    "attached_node": f"model.shop.{model}", "column_name": column,
                    "test_metadata": {"name": test_name, "kwargs": {"column_name": column, **kw}},
                    "depends_on": {"nodes": [f"model.shop.{model}"]}}

        nodes = {"seed.shop.raw_orders": node("seed", "raw_orders"),
                 "model.shop.stg_orders_tmp": node("model", "stg_orders_tmp", f"select * from {R('raw_orders')}",
                                                   ["seed.shop.raw_orders"]),
                 "model.shop.stg_orders": node("model", "stg_orders", stg_sql, ["model.shop.stg_orders_tmp"]),
                 "model.shop.revenue": node("model", "revenue", mart_sql, ["model.shop.stg_orders"])}
        if tests:
            nodes["test.shop.unique_stg_orders_order_id"] = test("unique_stg_orders_order_id", "unique", "stg_orders", "order_id")
            nodes["test.shop.not_null_stg_orders_order_id"] = test("not_null_stg_orders_order_id", "not_null", "stg_orders", "order_id")
            nodes["test.shop.accepted_values_stg_orders_status"] = test(
                "accepted_values_stg_orders_status", "accepted_values", "stg_orders", "status", values=["paid", "refunded"])
        return {"metadata": {"adapter_type": "duckdb", "project_name": "shop"}, "sources": {}, "nodes": nodes}

    STG = 'with base as (select * from {t}) select order_id as order_id, "amount", status from base'

    def _setup(self, tests=True):
        R = self.R
        write(self.tmp / "dbt_project.yml", "name: shop\nprofile: shop\n")
        write(self.tmp / "seeds/raw_orders.csv", "order_id,amount,status\n1,10,paid\n2,20,paid\n3,5,refunded\n")
        stg = self.STG.format(t=R("stg_orders_tmp"))
        sum_by_order = f"select status, sum(amount) as total, count(*) as n from {R('stg_orders')} group by status"
        # The refactor counts distinct orders: the same as count(*) unless an order_id repeats.
        changed = sum_by_order.replace("count(*)", "count(distinct order_id)")
        for name, mart in {"base": sum_by_order, "fix": changed}.items():
            (self.tmp / f"{name}.json").write_text(json.dumps(self._manifest(stg, mart, tests)))
        os.chdir(self.tmp)

    def test_contracts_traced_to_the_seed(self):
        from fixwitness.dbtmode import read_manifest
        self._setup()
        g = read_manifest(self.tmp / "base.json", self.tmp)
        got = sorted((c["table"], tuple(c["columns"]), c["test"]) for c in g.contracts)
        self.assertEqual(got, [("raw_orders", ("order_id",), "not_null"), ("raw_orders", ("order_id",), "unique"),
                               ("raw_orders", ("status",), "accepted_values")])

    def test_no_contract_through_a_filter(self):
        from fixwitness.dbtmode import read_manifest
        self._setup()
        data = json.loads((self.tmp / "base.json").read_text())
        data["nodes"]["model.shop.stg_orders"]["compiled_code"] += " where status <> 'void'"
        (self.tmp / "base.json").write_text(json.dumps(data))
        self.assertEqual(read_manifest(self.tmp / "base.json", self.tmp).contracts, [])

    def test_every_model_downstream_of_a_change_is_compared(self):
        """Staging and intermediate models are compared too; a model that reads nothing changed is not."""
        from fixwitness.dbtmode import Graph, compared_models
        g = Graph(adapter="duckdb")
        for name, path, deps in [("stg_a", "models/staging/stg_a.sql", []),
                                 ("int_b", "models/intermediate/int_b.sql", ["stg_a"]),
                                 ("interview_enhanced", "models/interview_enhanced.sql", ["int_b"]),
                                 ("stage_history", "models/stage_history.sql", ["interview_enhanced"]),
                                 ("other", "models/other.sql", [])]:
            g.models[name], g.paths[name], g.depends[name] = "select 1", path, set(deps)
        self.assertEqual(compared_models(g, ["int_b"]), ["int_b", "interview_enhanced", "stage_history"])
        self.assertEqual(compared_models(g, ["stg_a"]), ["int_b", "interview_enhanced", "stage_history", "stg_a"])
        self.assertEqual(compared_models(g, ["stage_history"]), ["stage_history"])

    def test_contract_breaks(self):
        from fixwitness.sql import contract_breaks
        rules = [{"table": "t", "columns": ["id"], "test": "unique"}, {"table": "t", "columns": ["id"], "test": "not_null"},
                 {"table": "t", "columns": ["s"], "test": "accepted_values", "values": ["a"]}]
        self.assertEqual(contract_breaks({"t": "id,s\n1,a\n2,\n"}, rules), set())
        self.assertEqual(contract_breaks({"t": "id,s\n1,a\n1,a\n,b\n"}, rules), {0, 1, 2})

    def test_difference_only_on_broken_contract_is_reviewed(self):
        self._setup(tests=True)
        proof = self.check(manifest="fix.json", base_manifest="base.json", engine="sqlite")
        self.assertEqual(proof["verdict"], "PASS", proof["reasons"])
        self.assertGreater(proof["behavior"]["review_differences"], 0)
        self.assertTrue(any("dbt tests are used as rules" in n for n in proof["notes"]), proof["notes"])
        self._setup(tests=False)
        proof = self.check(manifest="fix.json", base_manifest="base.json", engine="sqlite")
        self.assertEqual(proof["verdict"], "FAIL")


class DoctorTests(TempDirTest):
    def test_doctor_lists_what_would_be_checked_and_what_is_missing(self):
        from fixwitness.doctor import checks, render
        repo = self.repo({"etl/clean.py": "import sys\nprint(open(sys.argv[1]).read(), end='')\n",
                          "etl/data.csv": "id,amount\n1,2\n"})
        os.chdir(repo)
        write(repo / "etl/clean.py", "import sys\nprint(open(sys.argv[1]).read().upper(), end='')\n")
        items = checks(repo)
        text, ready = render(items)
        self.assertIn("will check etl/clean.py as script", text)
        self.assertIn("git base HEAD", text)
        self.assertEqual(ready, not any(i["status"] == "missing" for i in items))
        os.chdir(self.tmp)
        text, ready = render(checks(self.tmp))  # not a repository
        self.assertFalse(ready)
        self.assertIn("a git repository", text)


class ExpectChangeTests(TempDirTest):
    """A bug fix names the output columns it should change; anything else changing is a finding."""

    def _check(self, after_sql: str, expect: list[str]):
        write(self.tmp / "orders.csv", ORDERS)
        write(self.tmp / "customers.csv", CUSTOMERS)
        write(self.tmp / "before.sql", REVENUE)
        write(self.tmp / "after.sql", after_sql)
        return self.check(before=str(self.tmp / "before.sql"), after=str(self.tmp / "after.sql"), engine="sqlite",
                          tables={"orders": str(self.tmp / "orders.csv"), "customers": str(self.tmp / "customers.csv")},
                          expect_change=expect, max_cases=120)

    def test_only_the_expected_column_changes(self):
        proof = self._check(REVENUE.replace("count(*)", "count(o.amount)"), ["orders"])
        self.assertEqual(proof["verdict"], "PASS", proof["reasons"])
        self.assertGreater(proof["behavior"]["expected_change"], 0)
        self.assertTrue(any(c["status"] == "expected-change" for c in proof["cases"]))
        self.assertTrue(any("nothing else changes" in n for n in proof["notes"]))
        self.assertTrue(proof["expected_changes"] and proof["expected_changes"][0]["details"])
        from fixwitness.report import markdown
        self.assertIn("Expected change", markdown(proof))

    def test_something_else_changes_too(self):
        bad = REVENUE.replace("count(*)", "count(o.amount)").replace("sum(o.amount)", "sum(round(o.amount))")
        proof = self._check(bad, ["orders"])
        self.assertEqual(proof["verdict"], "FAIL")
        self.assertTrue(any("changes more than orders" in r for r in proof["reasons"]), proof["reasons"])

    def test_the_expected_change_never_shows(self):
        proof = self._check(REVENUE.replace("count(*)", "count(1)"), ["orders"])
        self.assertEqual(proof["verdict"], "INCONCLUSIVE")
        self.assertTrue(any("did not show" in r for r in proof["reasons"]), proof["reasons"])


class ExerciseUnitTests(unittest.TestCase):
    """Was the changed code reached by any input? Findings only when the fact is certain."""

    def assess(self, before, after, tables, whole=None, renames=None):
        from fixwitness.exercise import assess, profile_inputs
        contents = [t.encode() for t in tables]
        return assess(before, after, whole if whole is not None else before + "\n" + after,
                      profile_inputs(contents), renames)

    ACCOUNTS = "id,account_type,note\n1,Bank,\n2,Expense,\n"

    def test_value_the_change_tests_that_no_input_has(self):
        r = self.assess("select id from a where t = 'x'", "select id from a where t = 'x' and k <> 'Accounts Payable'",
                        [self.ACCOUNTS])
        self.assertFalse(r["exercisable"])
        self.assertEqual([(f["kind"], f["name"]) for f in r["findings"]], [("literal-absent", "accounts payable")])

    def test_value_that_some_input_has_is_exercised(self):
        r = self.assess("select 1 from a", "select 1 from a where t = 'bank'", [self.ACCOUNTS])
        self.assertTrue(r["exercisable"], r)
        self.assertEqual(r["literals_checked"], 1)

    def test_any_input_counts_not_only_the_sample(self):
        r = self.assess("select 1 from a", "select 1 from a where t = 'Gold'", [self.ACCOUNTS, "id,t\n1,Gold\n"])
        self.assertTrue(r["exercisable"], r)

    def test_ranges_and_dates_are_not_values_to_find(self):
        r = self.assess("select 1 from a where d >= '2020-01-01'", "select 1 from a where d >= '2021-06-30'",
                        [self.ACCOUNTS])
        self.assertTrue(r["exercisable"], r)
        self.assertEqual(r["literals_checked"], 0)

    def test_value_the_code_produces_itself_is_not_expected_in_the_data(self):
        whole = "select 'bill' as kind, id from a union all select 'payment', id from p"
        r = self.assess("select id from x", "select id from x where kind = 'bill'", [self.ACCOUNTS], whole=whole)
        self.assertTrue(r["exercisable"], r)

    def test_a_line_that_only_moved_is_not_a_change(self):
        before = "select id from a\nwhere t = 'Accounts Payable'\n  and k = 1"
        after = "select id from a\nwhere k = 1\n  and t = 'Accounts Payable'"
        self.assertEqual(self.assess(before, after, [self.ACCOUNTS])["findings"], [])

    def test_in_lists_like_and_case_are_values(self):
        r = self.assess("select 1 from a", "select 1 from a where t in ('Bank', 'Vault') or t like '%Safe%'",
                        [self.ACCOUNTS])
        self.assertEqual({f["name"] for f in r["findings"]}, {"vault", "%safe%"})

    def test_comments_are_not_code(self):
        r = self.assess("select 1 from a", "select 1 from a -- where t = 'nobody'\n/* and t = 'ghost' */",
                        [self.ACCOUNTS])
        self.assertEqual(r["findings"], [])

    def test_column_that_is_empty_everywhere(self):
        r = self.assess("select id from a", "select id, coalesce(note, 0) from a", [self.ACCOUNTS])
        self.assertEqual([(f["kind"], f["name"]) for f in r["findings"]], [("column-empty", "note")])

    def test_column_empty_in_one_table_but_not_another_is_exercised(self):
        r = self.assess("select id from a", "select id, note from a", [self.ACCOUNTS, "id,note\n1,hello\n"])
        self.assertEqual(r["findings"], [])

    def test_renamed_column_leads_back_to_the_data_column(self):
        r = self.assess("select id from a", "select id, memo from a", [self.ACCOUNTS], renames={"memo": {"note"}})
        self.assertEqual([f["name"] for f in r["findings"]], ["memo"])

    def test_a_name_that_is_not_a_data_column_is_ignored(self):
        r = self.assess("select id from a", "select id, upper(id) as shout from a", [self.ACCOUNTS])
        self.assertEqual(r["findings"], [])

    def test_python_comparisons(self):
        before = "import pandas as pd\ndef f(df):\n    return df\n"
        after = before.replace("return df", "return df[df.kind.isin(['refund', 'bank'])]  # keep")
        r = self.assess(before, after, ["id,kind\n1,Bank\n"])
        self.assertEqual([f["name"] for f in r["findings"]], ["refund"])

    def test_not_data_comparisons_are_not_values(self):
        # a keyword argument, a dbt config() and a rewrite into another language are not predicates on data
        py = "import pandas as pd\ndef f(a, b):\n    return a.merge(b, on='id'%s)\n"
        self.assertEqual(self.assess(py % "", py % ", how='inner'", [self.ACCOUNTS])["findings"], [])
        model = "select id from a%s"
        self.assertEqual(self.assess(model % "", "{{ config(materialized='table') }}\n" + model % "",
                                     [self.ACCOUNTS])["findings"], [])
        shell = "#!/bin/sh\nawk -F, '$2 == \"x\"' \"$1\"\n"
        r = self.assess(shell, "import sys\ndef main():\n    return [l for l in sys.stdin if l == 'x']\n",
                        [self.ACCOUNTS])
        self.assertFalse(r["assessed"])

    def test_filter_above_the_change_that_no_row_satisfies(self):
        before = "with ap as (\n  select * from a\n\n  where t = 'Accounts Payable'\n    and active\n)\nselect * from ap"
        after = before.replace("and active", "and active\n    and not is_sub")
        r = self.assess(before, after, [self.ACCOUNTS])
        self.assertEqual([(f["kind"], f["name"]) for f in r["findings"]], [("guard-absent", "accounts payable")])

    def test_filter_with_or_or_not_equal_proves_nothing(self):
        base = "with ap as (\n  select * from a\n  where %s\n    and active\n)\nselect * from ap"
        for cond in ("t = 'Ghost' or t = 'Bank'", "t <> 'Ghost'", "t not in ('Ghost')"):
            r = self.assess(base % cond, (base % cond).replace("and active", "and active and k"), [self.ACCOUNTS])
            self.assertEqual(r["findings"], [], cond)

    def test_filter_in_another_block_is_not_a_guard(self):
        before = "with x as (select * from a where t = 'Ghost'),\ny as (select * from a where k = 1)\nselect * from y"
        r = self.assess(before, before.replace("k = 1", "k = 2"), [self.ACCOUNTS])
        self.assertEqual(r["findings"], [])

    def test_column_empty_only_counts_in_the_tables_the_code_reads(self):
        other = "id,note\n1,hello\n"
        from fixwitness.exercise import assess, profile_inputs
        from fixwitness.sql import make_bundle
        b = make_bundle({"accts": self.ACCOUNTS.encode(), "other": other.encode()}, {})
        prof = profile_inputs([b])
        args = ("select id from accts", "select id, note from accts", "select id from accts", prof)
        self.assertEqual(assess(*args)["findings"], [])                      # `other` has note
        self.assertEqual(len(assess(*args, tables={"accts"})["findings"]), 1)  # accts alone: empty

    def test_formats_it_cannot_read_make_no_claim(self):
        from fixwitness.exercise import assess, profile_inputs
        self.assertIsNone(profile_inputs([b"\xff\xfe\x00bad"]))
        r = assess("select 1", "select 1 where t = 'x'", "", None)
        self.assertFalse(r["assessed"])
        self.assertIsNone(r["exercisable"])


class ExerciseCheckTests(TempDirTest):
    """A PASS on code no input reaches is INCONCLUSIVE: 'not exercisable with this data'."""
    ACCOUNTS = "id,name,account_type,balance\n1,Cash,Bank,10\n2,Rent,Expense,20\n3,Fees,Expense,30\n"
    BEFORE = "select id, balance from accounts where account_type = 'Bank'\n"
    AFTER = ("select id, balance from accounts where account_type = 'Bank' "
             "and coalesce(name, '') <> 'Accounts Payable'\n")

    def run_sql(self, accounts, after=None, **extra):
        write(self.tmp / "accounts.csv", accounts)
        write(self.tmp / "before.sql", self.BEFORE)
        write(self.tmp / "after.sql", after or self.AFTER)
        return self.check(before=str(self.tmp / "before.sql"), after=str(self.tmp / "after.sql"), engine="sqlite",
                          tables={"accounts": str(self.tmp / "accounts.csv")}, max_cases=80, **extra)

    def test_filter_on_a_value_no_row_has_is_not_exercisable(self):
        proof = self.run_sql(self.ACCOUNTS)
        self.assertEqual(proof["behavior"]["changed"], 0)
        self.assertEqual(proof["verdict"], "INCONCLUSIVE", proof["reasons"])
        self.assertTrue(any("not exercisable with this data" in r for r in proof["reasons"]), proof["reasons"])
        self.assertEqual(proof["confidence"]["score"], 0)
        self.assertEqual([f["kind"] for f in proof["exercise"]["findings"]], ["literal-absent"])
        from fixwitness.report import markdown
        self.assertIn("not exercisable with this data", markdown(proof).lower())  # the answer sentence starts with a capital

    def test_same_change_with_a_row_that_has_the_value_is_caught(self):
        proof = self.run_sql(self.ACCOUNTS + "4,Accounts Payable,Bank,40\n")
        self.assertEqual(proof["verdict"], "FAIL", proof["reasons"])
        self.assertTrue(proof["exercise"]["exercisable"])

    def test_a_change_that_touches_no_value_is_still_a_pass(self):
        proof = self.run_sql(self.ACCOUNTS, after=self.BEFORE.replace("select id,", "select\n  id,"))
        self.assertEqual(proof["verdict"], "PASS", proof["reasons"])
        self.assertEqual(proof["exercise"]["findings"], [])

    def test_a_value_no_row_has_is_given_to_the_column_so_the_change_is_reached(self):
        after = "select id, balance from accounts where account_type = 'Bank' or account_type = 'Voided'\n"
        proof = self.run_sql(self.ACCOUNTS, after=after)
        self.assertEqual(proof["verdict"], "FAIL", proof["reasons"])
        hit = [d for d in proof["differences"] if d["category"] == "precondition"]
        self.assertTrue(hit, proof["differences"])
        self.assertEqual(hit[0]["value"], "Voided")
        self.assertEqual(hit[0]["column"], "accounts.account_type")
        self.assertTrue(any("give it to the column" in n for n in proof["notes"]), proof["notes"])
        self.assertTrue(proof["exercise"]["exercisable"])
        off = self.run_sql(self.ACCOUNTS, after=after, exercise_check=False)
        self.assertEqual(off["verdict"], "PASS")  # what the check was for: nothing reached the change

    def test_two_rows_with_the_tested_value_expose_a_fan_out(self):
        """quickbooks@v0.5.3 in miniature: the buggy query joins every account of a type, so two such accounts
        duplicate each payment; the fix keeps one. One synthesised row shows nothing; two rows do."""
        write(self.tmp / "payments.csv", "id,amount\n1,10\n2,20\n3,30\n")
        write(self.tmp / "accounts.csv", self.ACCOUNTS)
        buggy = ("select p.id, p.amount from payments p join accounts a on a.account_type = 'Accounts Payable'\n")
        fixed = ("select distinct p.id, p.amount from payments p join accounts a on a.account_type = 'Accounts Payable'\n")
        write(self.tmp / "before.sql", fixed)   # a bug arrives: the fixed version is the original
        write(self.tmp / "after.sql", buggy)
        proof = self.check(before=str(self.tmp / "before.sql"), after=str(self.tmp / "after.sql"), engine="sqlite",
                           tables={"payments": str(self.tmp / "payments.csv"), "accounts": str(self.tmp / "accounts.csv")},
                           max_cases=80)
        self.assertEqual(proof["verdict"], "FAIL", proof["reasons"])
        pair = [d for d in proof["differences"] if d["category"] == "precondition-pair"]
        self.assertTrue(pair, [d["category"] for d in proof["differences"]])
        self.assertEqual(pair[0]["column"], "accounts.account_type")

    def test_a_column_empty_in_every_row_is_filled_so_a_flipped_flag_shows(self):
        """quickbooks@v0.9.1 in miniature: `amount` is NULL in every row, so negating it when `flag = 'y'` changes
        nothing on any input built from the sample (no row has an amount AND flag 'y'); with the column filled,
        the flag case reaches the change. The tables as given still run as case 000."""
        write(self.tmp / "t.csv", "id,amount,flag\n1,,n\n2,,n\n3,,n\n")
        write(self.tmp / "before.sql", "select id, amount from t\n")
        write(self.tmp / "after.sql", "select id, case when flag = 'y' then -amount else amount end as amount from t\n")
        kw = dict(before=str(self.tmp / "before.sql"), after=str(self.tmp / "after.sql"), engine="sqlite",
                  tables={"t": str(self.tmp / "t.csv")}, max_cases=120)
        proof = self.check(**kw)
        self.assertEqual(proof["verdict"], "FAIL", proof["reasons"])
        self.assertTrue(any("empty in every row" in n for n in proof["notes"]), proof["notes"])
        self.assertEqual(proof["cases"][0]["status"], "identical")  # case 000: the tables as given
        off = self.check(**kw, exercise_check=False)
        self.assertNotEqual(off["verdict"], "FAIL", off["reasons"])  # nothing reached the change without the fill

    def test_the_check_can_be_turned_off(self):
        proof = self.run_sql(self.ACCOUNTS, exercise_check=False)
        self.assertEqual(proof["verdict"], "PASS", proof["reasons"])
        self.assertFalse(proof["config"]["exercise_check"])

    def test_replay_reproduces_it(self):
        proof = self.run_sql(self.ACCOUNTS)
        self.assertEqual(replay(proof)["verdict"], "INCONCLUSIVE")
        self.assertTrue(replay(proof)["reproduced"])

    def test_script_on_a_csv_sample(self):
        script = ("import csv, sys\nrows = list(csv.reader(open(sys.argv[1], newline='')))\n"
                  "w = csv.writer(open(sys.argv[2], 'w', newline=''))\nw.writerow(rows[0])\n"
                  "for r in rows[1:]:\n    if r[1] %s:\n        w.writerow(r)\n")
        write(self.tmp / "before.py", script % "!= 'void'")
        write(self.tmp / "after.py", script % "not in ('void', 'voided')")
        write(self.tmp / "sample.csv", "id,status\n1,paid\n2,open\n")
        proof = self.check(before=str(self.tmp / "before.py"), after=str(self.tmp / "after.py"),
                           sample=str(self.tmp / "sample.csv"), attacks=False, max_cases=60)
        self.assertEqual(proof["verdict"], "INCONCLUSIVE", proof["reasons"])
        self.assertEqual({f["name"] for f in proof["exercise"]["findings"]}, {"voided"})


class UnstableOriginalTests(TempDirTest):
    """A difference on an input where the original's own output changes from run to run is not the
    change's: it is left out and reported, never failed."""
    SCRIPT = (
        "import csv, random, sys\n"
        "rows = list(csv.reader(open(sys.argv[1], newline='')))\n"
        "w = csv.writer(open(sys.argv[2], 'w', newline=''))\n"
        "w.writerow(rows[0] + ['pick'])\n"
        "for r in rows[1:]:\n"
        "    w.writerow(r + [random.random() if any(v == '' for v in r) else 0])  # a tie broken at random\n"
    )

    def test_original_unstable_on_some_inputs(self):
        write(self.tmp / "before.py", self.SCRIPT)
        write(self.tmp / "after.py", self.SCRIPT.replace("# a tie broken at random", "# same logic"))
        write(self.tmp / "sample.csv", "id,amount\n1,10\n2,20\n")
        proof = self.check(before=str(self.tmp / "before.py"), after=str(self.tmp / "after.py"),
                           sample=str(self.tmp / "sample.csv"), attacks=False, max_cases=80)
        self.assertEqual(proof["verdict"], "PASS", proof["reasons"])
        self.assertGreater(proof["behavior"]["unstable"], 0)
        self.assertTrue(any("run to run" in w for w in proof["warnings"]))


class FocusUnderCapTests(unittest.TestCase):
    def test_changed_column_keeps_its_cases_when_many_tables_compete(self):
        """Many tables and columns, few cases allowed: the column the change touched (quantity, in
        the last table) still gets a zero, a NULL and its other kinds of input."""
        from fixwitness.sql import generate_sql_cases, table_types
        tables = {f"t{i:02d}": ("id," + ",".join(f"c{j}" for j in range(8)) + "\n"
                                + "\n".join(f"{r}," + ",".join(f"v{r}{j}" for j in range(8)) for r in range(1, 4))
                                + "\n").encode() for i in range(12)}
        tables["zz_line_item"] = b"id,amount,quantity\n1,10.5,2\n2,3.0,1\n3,8.25,4\n"
        types = {t: table_types(v) for t, v in tables.items()}
        cases = generate_sql_cases(tables, types, max_cases=60, focus=["zz_line_item.quantity"])
        mine = [c for c in cases if c.column == "zz_line_item.quantity"]
        self.assertTrue(any(c.value == "0" for c in mine), [c.value for c in mine])
        self.assertTrue(any(c.category == "empty" for c in mine))
        self.assertEqual(len(cases), 60)


    def test_many_focused_columns_share_the_cap_and_rank_decides(self):
        """Dozens of focused columns, few cases: every kind of input still gets a turn, and the column
        the change edited (ranked first) keeps its cases although its table comes last."""
        from fixwitness.sql import generate_sql_cases, table_types
        tables = {f"t{i:02d}": ("id," + ",".join(f"c{j}" for j in range(8)) + "\n"
                                + "\n".join(f"{r}," + ",".join(f"{r}{j}" for j in range(8)) for r in range(1, 4))
                                + "\n").encode() for i in range(12)}
        tables["zz_line_item"] = b"id,amount,quantity\n1,10.5,2\n2,3.0,1\n3,8.25,4\n"
        types = {t: table_types(v) for t, v in tables.items()}
        focus = ["zz_line_item.quantity"] + [f"t{i:02d}.c{j}" for i in range(12) for j in range(8)]
        cases = generate_sql_cases(tables, types, max_cases=60, focus=focus)
        mine = [c for c in cases if c.column == "zz_line_item.quantity"]
        self.assertTrue(any(c.value == "0" for c in mine), [c.value for c in mine])
        self.assertTrue(any(c.category == "null-column" for c in mine))
        self.assertEqual(len(cases), 60)

class StructuralFirstTests(TempDirTest):
    def test_null_and_empty_reach_every_column_before_text_variants(self):
        """A column outside the focus (an id renamed in staging) still gets NULL and empty under a small cap:
        count(order_id) vs count(*) differs only when order_id is NULL."""
        from fixwitness.sql import generate_sql_cases, table_types
        tables = {"raw_customers": b"id,first_name,last_name\n1,Ann,Lee\n2,Bo,Kim\n",
                  "raw_orders": b"id,user_id,order_date,status\n1,1,2018-01-01,returned\n2,2,2018-01-02,completed\n",
                  "raw_payments": b"id,order_id,payment_method,amount\n1,1,credit_card,1000\n2,2,coupon,500\n"}
        types = {t: table_types(v) for t, v in tables.items()}
        cases = generate_sql_cases(tables, types, max_cases=40, focus=["raw_customers.first_name"])
        kinds = {c.category for c in cases if c.column == "raw_orders.id"}
        self.assertTrue({"null-column", "empty"} <= kinds, kinds)

class GatedModelTests(TempDirTest):
    def test_variable_that_enables_an_edited_model_is_switched_on(self):
        from fixwitness.dbtmode import gated_vars
        for side, body in (("t0", "select cast(a as int) as a from x"), ("t1", "select nullif(a, '')::int as a from x")):
            write(self.tmp / side / "models" / "stg_chat.sql", "{{ config(enabled=var('using_chat', False)) }}\n" + body)
            write(self.tmp / side / "models" / "same.sql", "{{ config(enabled=var('other', False)) }}\nselect 1")
        for side, body in (("t0", "select 1"), ("t1", "select 2")):  # a list-valued variable is not a switch
            write(self.tmp / side / "models" / "u.sql", "{{ config(enabled=var('sources', []) != []) }}\n" + body)
            write(self.tmp / side / "integration_tests" / "tests" / "t.sql",
                  "{{ config(enabled=var('validation', false)) }}\n" + body)
        self.assertEqual(gated_vars(self.tmp / "t0", self.tmp / "t1"), {"using_chat": True})

    def test_seed_column_order_is_kept_for_headers_with_an_empty_name(self):
        from fixwitness.dbtmode import seed_table
        write(self.tmp / "s.csv", "id,flag,note,\n66,TRUE,x,\n")
        out = seed_table([self.tmp / "s.csv"], self.tmp / "o.csv", ["id", "flag", "note", "field_4"])
        self.assertEqual(out.read_text().splitlines()[0], "id,flag,note,field_4")


class ColumnOrderTests(TempDirTest):
    def test_sql_columns_compared_by_name(self):
        from fixwitness.compare import CompareOptions, compare
        b = b"id,name,total\n1,a,10\n2,b,20\n"
        a = b"name,id,total\na,1,10\nb,2,20\n"
        self.assertEqual(compare(b, a, CompareOptions(columns_by_name=True))[0], "same-data")
        self.assertEqual(compare(b, a, CompareOptions())[0], "changed")  # a file: positions matter
        self.assertEqual(compare(b, b"name,id,total\na,1,10\nb,2,21\n", CompareOptions(columns_by_name=True))[0],
                         "changed")

    def test_reordered_select_passes(self):
        write(self.tmp / "orders.csv", ORDERS)
        write(self.tmp / "customers.csv", CUSTOMERS)
        write(self.tmp / "before.sql", REVENUE)
        write(self.tmp / "after.sql", REVENUE.replace("select c.region, sum(o.amount) as revenue, count(*) as orders",
                                                      "select count(*) as orders, c.region, sum(o.amount) as revenue"))
        proof = self.check(before=str(self.tmp / "before.sql"), after=str(self.tmp / "after.sql"), engine="sqlite",
                           tables={"orders": str(self.tmp / "orders.csv"), "customers": str(self.tmp / "customers.csv")},
                           max_cases=60)
        self.assertEqual(proof["verdict"], "PASS", proof["reasons"])


class TypedColumnTests(TempDirTest):
    """Booleans and timestamps typed by dbt (or a warehouse) are loaded and varied as such."""

    def test_kinds_from_sql_types(self):
        from fixwitness.sql import kind_of
        for sql_type, kind in [("BIGINT", "integer"), ("INTEGER", "integer"), ("HUGEINT", "integer"),
                               ("DOUBLE", "number"), ("DECIMAL(18,3)", "number"), ("BOOLEAN", "boolean"),
                               ("DATE", "date"), ("TIMESTAMP", "timestamp"), ("TIMESTAMP WITH TIME ZONE", "timestamp"),
                               ("VARCHAR", "text"), ("JSON", "text")]:
            self.assertEqual(kind_of(sql_type), kind, sql_type)

    def test_timestamps_as_seeds_write_them(self):
        import datetime as dt
        from fixwitness.sql import SqlError, parse_timestamp
        self.assertEqual(parse_timestamp("2020-06-23 3:58:57"), dt.datetime(2020, 6, 23, 3, 58, 57))
        self.assertEqual(parse_timestamp("2020-03-20 02:32:49.426"), dt.datetime(2020, 3, 20, 2, 32, 49, 426000))
        self.assertEqual(parse_timestamp("2020-03-20T02:32:49Z"), dt.datetime(2020, 3, 20, 2, 32, 49))
        self.assertEqual(parse_timestamp("2020-03-20 02:00:00+02:00"), dt.datetime(2020, 3, 20, 0, 0))
        self.assertEqual(parse_timestamp("2020-03-20"), dt.datetime(2020, 3, 20))
        self.assertEqual(parse_timestamp("2020-09-11 13:26:15.000 "), dt.datetime(2020, 9, 11, 13, 26, 15))
        for bad in ("2020-02-30 00:00:00", "yesterday", "2020-03-20 25:00:00"):
            with self.assertRaises(SqlError):
                parse_timestamp(bad)

    def test_boolean_and_timestamp_cases(self):
        from fixwitness.sql import generate_sql_cases, read_bundle
        t = {"forms": b"id,is_deleted,deleted_at\n1,FALSE,\n2,FALSE,2020-06-23 3:58:57\n"}
        types = {"forms": {"id": "integer", "is_deleted": "boolean", "deleted_at": "timestamp"}}
        cases = generate_sql_cases(t, types, rows=2, max_cases=500)
        flips = [c for c in cases if c.category == "flip"]
        self.assertEqual([c.value for c in flips], ["true"])  # the other value of the row's FALSE
        edges = {c.value for c in cases if c.category == "time-edge"}
        self.assertTrue({"2020-06-23 00:00:00", "2020-06-23 23:59:59.999999", "2020-06-24 00:00:00",
                         "1970-01-01 00:00:00"} <= edges, edges)
        for c in cases:  # every case can be loaded with the columns' types
            tables, _ = read_bundle(c.content)
            for line in tables["forms"].splitlines()[1:]:
                self.assertNotIn(line.split(",")[1].strip().lower(), ("padded", "ünïcødé"))

    def test_seed_types_from_dbt_are_used(self):
        """A model that needs a real boolean (NOT coalesce(flag, false)) runs, because the seed is
        loaded with the type dbt gave it (on SQLite, as 1 and 0)."""
        from fixwitness.sql import TYPES_FILE, kind_of, run_pipeline, make_bundle, read_outputs
        models = self.tmp / "models"
        write(models / "live.sql", 'select id from "forms" where not coalesce(is_deleted, false)\n')
        write(models / "fixwitness_order.txt", "live\n")
        (models / TYPES_FILE).write_text(json.dumps({"adapter": "duckdb",
                                                     "types": {"forms": {"id": "BIGINT", "is_deleted": "BOOLEAN"}}}))
        tables = {"forms": b"id,is_deleted\n1,FALSE\n2,TRUE\n3,\n"}
        types = {"forms": {"id": "integer", "is_deleted": kind_of("BOOLEAN")}}
        out = read_outputs(run_pipeline(models, make_bundle(tables, types), engine="sqlite"))
        self.assertEqual(out["live"].decode().split(), ["id", "1", "3"])
        if importlib.util.find_spec("duckdb") is not None:
            out = read_outputs(run_pipeline(models, make_bundle(tables, types), engine="duckdb"))
            self.assertEqual(out["live"].decode().split(), ["id", "1", "3"])

    @unittest.skipUnless(importlib.util.find_spec("duckdb"), "needs duckdb")
    def test_quoted_seed_header_gets_dbts_name(self):
        """A seed header written "default" in quotes (for warehouses that need it) is the column
        default when dbt does not quote seed columns: the column gets the name dbt stored."""
        import duckdb
        from fixwitness.sql import load_tables
        con = duckdb.connect()
        load_tables(con, "duckdb", {"brand": 'id,"""default"""\n1,TRUE\n'}, {"brand": {"id": "integer", '"default"': "boolean"}},
                    {"brand": {"id": "BIGINT", "default": "BOOLEAN"}})
        self.assertEqual(con.execute('select "default" from brand').fetchall(), [(True,)])

    def test_dbt_errors_say_why(self):
        from fixwitness.dbtmode import error_lines
        log = ("\x1b[0m06:24:50  Running with dbt=1.10.1\n\x1b[0m06:24:51  Encountered an error:\n"
               "Runtime Error\n  Could not convert string 'abc' to INT32 in seed order_data\n"
               "06:24:51  Done. PASS=0 WARN=0 ERROR=1 SKIP=0 TOTAL=1\n")
        self.assertEqual(error_lines(log)[:3], ["Encountered an error:", "Runtime Error",
                                                "Could not convert string 'abc' to INT32 in seed order_data"])


class SqlModeTests(TempDirTest):
    def _check(self, after_sql: str, before_sql: str = REVENUE, **extra):
        write(self.tmp / "orders.csv", ORDERS)
        write(self.tmp / "customers.csv", CUSTOMERS)
        write(self.tmp / "before.sql", before_sql)
        write(self.tmp / "after.sql", after_sql)
        settings = dict(before=str(self.tmp / "before.sql"), after=str(self.tmp / "after.sql"),
                        tables={"orders": str(self.tmp / "orders.csv"), "customers": str(self.tmp / "customers.csv")},
                        engine="sqlite")
        settings.update(extra)
        return self.check(**settings)

    def test_equivalent_refactor_passes(self):
        proof = self._check("""
            with paid as (select customer_id, amount from orders where status = 'paid')
            select c.region, sum(p.amount) as revenue, count(*) as orders
            from paid p join customers c on c.customer_id = p.customer_id
            group by c.region
        """)
        self.assertEqual(proof["verdict"], "PASS", proof["reasons"])
        self.assertFalse(proof["security"]["checked"])
        self.assertEqual(proof["config"]["sql"]["engine"], "sqlite")

    def test_count_column_instead_of_count_star_fails_on_nulls(self):
        proof = self._check(REVENUE.replace("count(*)", "count(o.amount)"), review_unseen=False)
        self.assertEqual(proof["verdict"], "FAIL")
        self.assertIn("empty", {d["category"] for d in proof["differences"]})

    def test_count_column_instead_of_count_star_is_review_when_data_has_no_nulls(self):
        proof = self._check(REVENUE.replace("count(*)", "count(o.amount)"))
        self.assertEqual(proof["verdict"], "REVIEW", proof["reasons"])
        self.assertTrue(proof["config"]["review_unseen"])
        self.assertIn("does not contain", proof["reasons"][0])
        self.assertTrue(all(d["unseen_edge"] for d in proof["differences"]))
        self.assertEqual(proof["behavior"]["unseen_edge_differences"], proof["behavior"]["changed"])

    def test_left_join_keeps_orders_without_a_customer(self):
        proof = self._check(REVENUE.replace("join customers", "left join customers"))
        self.assertEqual(proof["verdict"], "FAIL")

    def test_dbt_model_with_refs(self):
        model = REVENUE.replace("from orders o", "from {{ ref('orders') }} o") \
                       .replace("join customers c", "join {{ ref('customers') }} c")
        proof = self._check("{{ config(materialized='table') }}\n" + model)
        self.assertEqual(proof["verdict"], "PASS", proof["reasons"])

    def test_incident_table_and_replay(self):
        write(self.tmp / "orders_new.csv", ORDERS.replace("amount", "amount_usd"))
        proof = self._check(REVENUE.replace("o.amount", "o.amount_usd"),
                            incident_tables={"orders": str(self.tmp / "orders_new.csv")})
        self.assertEqual(proof["incident"]["status"], "resolved")
        self.assertEqual(proof["verdict"], "FAIL")  # the fix no longer works on the old column name
        from fixwitness.report import write_outputs
        path = write_outputs(proof, self.tmp / "out")
        result = replay(json.loads(path.read_text()))
        self.assertTrue(result["reproduced"], result["problems"])

    @unittest.skipUnless(importlib.util.find_spec("duckdb"), "DuckDB not installed")
    def test_duckdb_engine(self):
        ok = self._check(REVENUE.replace("count(*)", "count(1)"), engine="duckdb")
        self.assertEqual(ok["config"]["sql"]["engine"], "duckdb")
        self.assertEqual(ok["verdict"], "PASS", ok["reasons"])
        bad = self._check(REVENUE.replace("count(*)", "count(o.amount)"), engine="duckdb", review_unseen=False)
        self.assertEqual(bad["verdict"], "FAIL")


STG_ORDERS = "select order_id, customer_id, amount from {{ ref('orders') }} where status = 'paid'\n"
STG_CUSTOMERS = "select customer_id, region from customers\n"
PIPE_REVENUE = """
    -- final model: revenue per region
    select c.region, sum(o.amount) as revenue, count(*) as orders
    from {{ ref('stg_orders') }} o
    join stg_customers c on c.customer_id = o.customer_id
    group by c.region
"""


class ReportTests(TempDirTest):
    """Plain-English findings, the smallest input that shows them, and report.html."""
    _check = SqlModeTests._check

    def test_finding_is_explained_shrunk_and_rendered(self):
        from fixwitness.report import write_outputs
        proof = self._check(REVENUE.replace("count(*)", "count(o.amount)"), review_unseen=False)
        self.assertEqual(proof["verdict"], "FAIL")
        d = next(x for x in proof["differences"] if x["category"] == "empty" and x["column"] == "orders.amount")
        self.assertEqual(d["impact"], "numbers")
        self.assertTrue(d["explanation"].startswith("If an `orders` row has an empty `amount`, `orders` for 'east'"),
                        d["explanation"])
        self.assertTrue(d["shrunk"])
        out = write_outputs(proof, self.tmp / "out").parent
        repro = out / "repro" / d["id"] / "tables" / "orders.csv"
        self.assertEqual(len(repro.read_text().strip().splitlines()), 2, repro.read_text())  # header + one row
        page = (out / "report.html").read_text()
        self.assertIn("Don&#x27;t merge yet", page)
        self.assertIn("Numbers change", page)
        self.assertIn('class="m"', page)  # the changed input cell is marked
        self.assertIn("**Numbers change.** If an `orders` row", (out / "report.md").read_text())

    def test_pass_and_no_shrink(self):
        from fixwitness.report import write_outputs
        ok = self._check(REVENUE.replace("count(*) as orders", "count(1) as orders"))
        self.assertEqual(ok["verdict"], "PASS", ok["reasons"])
        page = (write_outputs(ok, self.tmp / "ok").parent / "report.html").read_text()
        self.assertIn("Safe to merge", page)
        bad = self._check(REVENUE.replace("count(*)", "count(o.amount)"), shrink=False)
        self.assertFalse(any(x["shrunk"] for x in bad["differences"]))

    def test_sentences(self):
        from fixwitness.explain import align, input_phrase
        self.assertEqual(input_phrase("missing-key", "status", "<key left out>", False), "a record has no `status` key")
        self.assertEqual(input_phrase("duplicate-row", "orders", None, True), "an `orders` row appears twice")
        view = align((["region", "n"], [["east", "2"], ["west", "1"]]), (["region", "n"], [["east", "2"]]))
        self.assertEqual([r["state"] for r in view["rows"]], ["both", "original"])
        view = align((["k", "v"], [["a", "1.0"]]), (["k", "v"], [["a", "1"]]))
        self.assertFalse(view["rows"][0]["cells"][1]["changed"])


class PairsAndFocusTests(unittest.TestCase):
    def test_pairs_make_a_later_and_an_earlier_version_of_the_fullest_row(self):
        # linkedin: a filter `click_uri is not null` drops a twin of the sparse row, and a "latest version"
        # filter needs the twin to have a different last_modified_time
        sample = (b"id,last_modified_time,click_uri\n1,2020-07-01 00:32:56,https://a\n"
                  b"2,2020-07-02 00:32:56,\n3,2020-07-03 00:32:56,\n")
        cases = [c for c in generate_cases(sample, rows=3, attacks=False)
                 if c.category == "pairs" and c.column == "last_modified_time"]
        twins = set()
        for c in cases:
            rows = [r.split(",") for r in c.content.decode().strip().splitlines()[1:]]
            for x, y in zip(rows, rows[1:]):
                if x[0] == y[0] and x[1].strip() != y[1].strip() and y[2]:
                    twins.add((x[1], y[1]))
        self.assertEqual(twins, {("2020-07-01 00:32:56", "2020-07-02 00:32:56"),
                                 ("2020-07-01 00:32:56", "2020-06-30 00:32:56")})

    def test_pairs_put_two_rows_of_one_group_together(self):
        cases = generate_cases(ORDERS.encode(), attacks=False)
        pairs = [c for c in cases if c.category == "pairs" and c.column == "amount"]
        self.assertEqual({c.value for c in pairs}, {"0.005 | 0.005", "2.675 | 1.005", "0.1 | 0.2", "-0.5 | 0.5",
                                                    "9007199254740993 | 1"})
        rows = [r.split(",") for r in pairs[1].content.decode().strip().splitlines()[1:]]
        self.assertEqual(len(rows), 4)  # the twin sits next to its row, with the same group columns
        self.assertEqual(rows[1][:2], rows[2][:2])
        reviewed = generate_cases(ORDERS.encode(), attacks=False, review=["duplicate-row"])
        kinds = {c.value: c.kind for c in reviewed if c.category == "pairs" and c.column == "amount"}
        self.assertEqual((kinds["0.005 | 0.005"], kinds["2.675 | 1.005"]), ("review", "valid"))
        reviewed = generate_cases(ORDERS.encode(), attacks=False, review=["duplicate"])  # the twin repeats keys
        self.assertTrue(all(c.kind == "review" for c in reviewed if c.category == "pairs"))

    def test_focus_keeps_the_touched_columns_under_the_cap(self):
        from fixwitness.cases import focus_columns
        before, after = "select count(*) from orders", "select count(amount) from orders"
        self.assertEqual(focus_columns(before, after, ["order_id", "amount", "status"]), ["amount"])
        self.assertEqual(focus_columns(before, after, ["orders.amount", "orders.status"]), ["orders.amount"])
        full = sum(c.column == "amount" for c in generate_cases(ORDERS.encode(), attacks=False))
        focused = generate_cases(ORDERS.encode(), max_cases=120, attacks=False, focus=["amount"])
        plain = generate_cases(ORDERS.encode(), max_cases=120, attacks=False)
        self.assertEqual(sum(c.column == "amount" for c in focused), full)  # every case of the touched column
        self.assertLess(sum(c.column == "amount" for c in plain), full)


class PipelineUnitTests(unittest.TestCase):
    def test_run_order_and_dependencies(self):
        from fixwitness.sql import SqlError, dependencies, run_order
        models = {"revenue": PIPE_REVENUE, "stg_orders": STG_ORDERS, "stg_customers": STG_CUSTOMERS}
        names = set(models) | {"orders", "customers"}
        self.assertEqual(dependencies(PIPE_REVENUE, names, "revenue"), {"stg_orders", "stg_customers"})
        self.assertEqual(dependencies("select 'from stg_orders' as x -- join revenue\nfrom orders", names, "x"),
                         {"orders"})
        self.assertEqual(run_order(models)[-1], "revenue")
        with self.assertRaises(SqlError):
            run_order({"a": "select * from b", "b": "select * from a"})

    def test_named_outputs_compare_per_model(self):
        from fixwitness.compare import CompareOptions, compare, unstable_columns
        from fixwitness.sql import make_outputs
        a = make_outputs({"m1": b"x,y\n1,2\n", "m2": b"k\n1\n"})
        b = make_outputs({"m1": b"x,y\n1,3\n", "m2": b"k\n1\n"})
        st, det = compare(a, b, CompareOptions())
        self.assertEqual(st, "changed")
        self.assertTrue(det and all(d.startswith("m1: ") for d in det), det)
        self.assertEqual(compare(a, b, CompareOptions(ignore_columns={"m1.y"}))[0], "same-data")
        self.assertEqual(compare(a, make_outputs({"m1": b"x,y\n1,2\n"}), CompareOptions())[1],
                         ["m2: only in the original's output"])
        self.assertEqual(unstable_columns(a, b), ({"m1.y"}, None))


class PipelineModeTests(TempDirTest):
    def _models(self, name: str, models: dict[str, str]) -> Path:
        for model, sql in models.items():
            write(self.tmp / name / model, sql)
        return self.tmp / name

    def _check(self, after: dict[str, str], **extra):
        write(self.tmp / "orders.csv", ORDERS)
        write(self.tmp / "customers.csv", CUSTOMERS)
        before = self._models("before", {"staging/stg_orders.sql": STG_ORDERS,
                                         "staging/stg_customers.sql": STG_CUSTOMERS,
                                         "marts/revenue.sql": PIPE_REVENUE})
        settings = dict(before=str(before), after=str(self._models("after", after)), engine="sqlite",
                        tables={"orders": str(self.tmp / "orders.csv"), "customers": str(self.tmp / "customers.csv")})
        settings.update(extra)
        return self.check(**settings)

    def test_refactor_that_splits_a_model_passes(self):
        proof = self._check({"staging/stg_orders.sql": STG_ORDERS.replace("amount from", "amount, status from")
                                                                 .replace("where status = 'paid'", ""),
                             "staging/paid_orders.sql": "select order_id, customer_id, amount from stg_orders "
                                                        "where status = 'paid'\n",
                             "staging/stg_customers.sql": STG_CUSTOMERS,
                             "marts/revenue.sql": PIPE_REVENUE.replace("ref('stg_orders')", "ref('paid_orders')")})
        self.assertEqual(proof["verdict"], "PASS", proof["reasons"])
        self.assertEqual(proof["config"]["sql"]["outputs"], ["revenue"])

    def test_staging_change_is_caught_in_the_final_model(self):
        proof = self._check({"staging/stg_orders.sql": STG_ORDERS.replace("status = 'paid'", "status <> 'refunded'"),
                             "staging/stg_customers.sql": STG_CUSTOMERS, "marts/revenue.sql": PIPE_REVENUE})
        self.assertEqual(proof["verdict"], "FAIL")
        self.assertTrue(all(d.startswith("revenue: ") for x in proof["differences"] for d in x["details"]),
                        proof["differences"][:2])

    def test_all_outputs_reports_a_removed_model(self):
        proof = self._check({"staging/orders_paid.sql": STG_ORDERS,
                             "staging/stg_customers.sql": STG_CUSTOMERS,
                             "marts/revenue.sql": PIPE_REVENUE.replace("ref('stg_orders')", "ref('orders_paid')")},
                            sql_outputs=["all"])
        self.assertEqual(proof["verdict"], "FAIL")
        self.assertIn("stg_orders: only in the original's output", proof["differences"][0]["details"])

    def test_git_mode_on_a_models_folder_and_replay(self):
        repo = self.repo({"models/stg_orders.sql": STG_ORDERS, "models/stg_customers.sql": STG_CUSTOMERS,
                          "models/revenue.sql": PIPE_REVENUE, "data/orders.csv": ORDERS,
                          "data/customers.csv": CUSTOMERS})
        write(repo / "models/stg_orders.sql", STG_ORDERS.replace("select order_id,", "select distinct order_id,"))
        os.chdir(repo)
        proof = self.check(path="models", engine="sqlite",
                           tables={"orders": "data/orders.csv", "customers": "data/customers.csv"})
        self.assertEqual(proof["verdict"], "FAIL")  # DISTINCT drops a repeated order row
        self.assertIn("duplicate-row", {d["category"] for d in proof["differences"]})
        from fixwitness.report import write_outputs
        result = replay(json.loads(write_outputs(proof, self.tmp / "out").read_text()))
        self.assertTrue(result["reproduced"], result["problems"])

    def test_expected_output_for_one_final_model(self):
        write(self.tmp / "orders_new.csv", ORDERS.replace("paid", "PAID"))
        write(self.tmp / "expected.csv", "region,revenue,orders\neast,318.5,3\n")
        proof = self._check({"staging/stg_orders.sql": STG_ORDERS.replace("status = 'paid'", "lower(status) = 'paid'"),
                             "staging/stg_customers.sql": STG_CUSTOMERS, "marts/revenue.sql": PIPE_REVENUE},
                            incident_tables={"orders": str(self.tmp / "orders_new.csv")},
                            incident_expected=str(self.tmp / "expected.csv"), review=["case"])
        self.assertEqual(proof["incident"]["status"], "resolved", proof.get("incident_details"))
        self.assertIn("expected output", proof["incident"]["checks"])


PD_REVENUE = """
    import pandas as pd

    def revenue(orders, customers):
        paid = orders[orders["status"] == "paid"]
        joined = paid.merge(customers, on="customer_id")
        return joined.groupby("region").agg(revenue=("amount", "sum"), orders=("order_id", "size"))
"""
HAS = {m: importlib.util.find_spec(m) is not None for m in ("pandas", "polars", "pyspark")}


@unittest.skipUnless(HAS["pandas"], "pandas not installed")
class FrameUnitTests(unittest.TestCase):
    def test_results_become_csv(self):
        import pandas as pd
        from fixwitness.pyrun import to_csv
        from fixwitness.sql import read_outputs
        df = pd.DataFrame({"region": ["west", "east"], "n": [1, None]})
        self.assertEqual(to_csv(df, False), b"region,n\neast,\nwest,1.0\n")      # unnamed index dropped
        self.assertEqual(to_csv(df.set_index("region")["n"], True), b"region,n\nwest,1.0\neast,\n")
        self.assertEqual(to_csv(3, False), b"value\n3\n")
        named = read_outputs(to_csv({"a": df, "b": df.head(1)}, False))
        self.assertEqual(sorted(named), ["a", "b"])
        self.assertEqual(to_csv(pd.DataFrame({"d": pd.to_datetime(["2024-01-02"])}), False), b"d\n2024-01-02\n")

    def test_library_and_arguments(self):
        from fixwitness.pyrun import FrameError, arguments, detect_library
        self.assertEqual(detect_library("import polars as pl\n"), "polars")
        self.assertEqual(detect_library("from pyspark.sql import functions as F\n"), "pyspark")
        self.assertEqual(detect_library("# import polars\nimport pandas\n"), "pandas")
        self.assertEqual(arguments(lambda orders, customers, top=3: 0, ["customers", "orders"]),
                         ([], ["orders", "customers"]))
        self.assertEqual(arguments(lambda df: 0, ["orders"]), (["orders"], []))
        with self.assertRaises(FrameError):
            arguments(lambda a, b: 0, ["orders", "customers"])


@unittest.skipUnless(HAS["pandas"], "pandas not installed")
class FrameModeTests(TempDirTest):
    def _check(self, after: str, before: str = PD_REVENUE, **extra):
        write(self.tmp / "orders.csv", ORDERS)
        write(self.tmp / "customers.csv", CUSTOMERS)
        write(self.tmp / "before.py", before)
        write(self.tmp / "after.py", after)
        settings = dict(before=str(self.tmp / "before.py"), after=str(self.tmp / "after.py"), function="revenue",
                        tables={"orders": str(self.tmp / "orders.csv"), "customers": str(self.tmp / "customers.csv")},
                        max_cases=80)  # about half a second per run: keep the suite quick
        settings.update(extra)
        return self.check(**settings)

    def test_equivalent_refactor_passes(self):
        proof = self._check("""
            def revenue(orders, customers):
                joined = customers.merge(orders.query("status == 'paid'"), on="customer_id", how="inner")
                out = joined.groupby("region")[["amount"]].sum().rename(columns={"amount": "revenue"})
                out["orders"] = joined.groupby("region").size()
                return out
        """)
        self.assertEqual(proof["verdict"], "PASS", proof["reasons"])
        self.assertEqual(proof["config"]["frame"]["libraries"], ["pandas", "pandas"])
        self.assertFalse(proof["security"]["checked"])

    def test_count_of_a_column_with_missing_values_fails(self):
        proof = self._check(PD_REVENUE.replace('("order_id", "size")', '("amount", "count")'), review_unseen=False)
        self.assertEqual(proof["verdict"], "FAIL")
        self.assertIn("empty", {d["category"] for d in proof["differences"]})

    def test_drop_duplicates_fails_on_a_repeated_row(self):
        proof = self._check(PD_REVENUE.replace('orders["status"] == "paid"]', 'orders["status"] == "paid"].drop_duplicates()'))
        self.assertEqual(proof["verdict"], "FAIL")
        self.assertIn("duplicate-row", {d["category"] for d in proof["differences"]})

    def test_case_insensitive_match_fails(self):
        proof = self._check(PD_REVENUE.replace('orders["status"] == "paid"', 'orders["status"].str.lower() == "paid"'),
                            review_unseen=False)
        self.assertEqual(proof["verdict"], "FAIL")
        self.assertIn("case", {d["category"] for d in proof["differences"]})

    def test_git_mode_and_replay(self):
        repo = self.repo({"etl/revenue.py": PD_REVENUE, "data/orders.csv": ORDERS, "data/customers.csv": CUSTOMERS})
        write(repo / "etl/revenue.py", PD_REVENUE.replace('paid.merge(customers, on="customer_id")',
                                                          'pd.merge(paid, customers, on="customer_id")'))
        os.chdir(repo)
        proof = self.check(path="etl/revenue.py", function="revenue", max_cases=40,
                           tables={"orders": "data/orders.csv", "customers": "data/customers.csv"})
        self.assertEqual(proof["verdict"], "PASS", proof["reasons"])
        from fixwitness.report import write_outputs
        result = replay(json.loads(write_outputs(proof, self.tmp / "out").read_text()))
        self.assertTrue(result["reproduced"], result["problems"])

    def test_warm_server_gives_the_same_results_as_separate_processes(self):
        wrong = PD_REVENUE.replace('("order_id", "size")', '("amount", "count")')
        fast = self._check(wrong, max_cases=40)
        os.environ["FIXWITNESS_NO_SERVER"] = "1"
        try:
            slow = self._check(wrong, max_cases=40)
        finally:
            del os.environ["FIXWITNESS_NO_SERVER"]
        self.assertEqual([(c["id"], c["status"]) for c in fast["cases"]], [(c["id"], c["status"]) for c in slow["cases"]])
        self.assertFalse(any("own process" in w for w in fast["warnings"]), fast["warnings"])

    def test_warm_server_enforces_the_timeout(self):
        t0 = time.time()
        proof = self._check(PD_REVENUE.replace("    paid = ", "    __import__('time').sleep(60)\n    paid = "),
                            max_cases=10, timeout=2)
        self.assertEqual(proof["verdict"], "FAIL")
        self.assertLess(time.time() - t0, 90)  # 10 cases x 2 s, not 10 x 60 s

    @unittest.skipUnless(HAS["polars"], "polars not installed")
    def test_pandas_to_polars_migration(self):
        # A faithful rewrite: null keys match in the join and the null group is dropped, as in pandas.
        polars_ok = """
            import polars as pl

            def revenue(orders, customers):
                return (orders.filter(pl.col("status") == "paid")
                        .join(customers, on="customer_id", how="inner", nulls_equal=True)
                        .group_by("region").agg(pl.col("amount").sum().alias("revenue"), pl.len().alias("orders"))
                        .drop_nulls("region"))
        """
        proof = self._check(polars_ok)
        self.assertEqual(proof["config"]["frame"]["libraries"], ["pandas", "polars"])
        self.assertEqual(proof["verdict"], "PASS", proof["reasons"])
        bad = self._check(polars_ok.replace('pl.len()', 'pl.col("amount").count()'), review_unseen=False)
        self.assertEqual(bad["verdict"], "FAIL")
        null_group = self._check(polars_ok.replace('\n                        .drop_nulls("region"))', ')'), review_unseen=False)
        self.assertEqual(null_group["verdict"], "FAIL")  # polars keeps the null group that pandas drops
        # the sample has no empty amount and no empty region: with the REVIEW rule on, both are REVIEW
        self.assertEqual(self._check(polars_ok.replace('pl.len()', 'pl.col("amount").count()'))["verdict"], "REVIEW")

    @unittest.skipUnless(HAS["pyspark"], "pyspark not installed")
    def test_pyspark_function(self):
        spark = """
            from pyspark.sql import functions as F

            def revenue(orders, customers):
                # as pandas: null keys match, the null group is dropped, an all-null sum is 0
                c = customers.withColumnRenamed("customer_id", "cid")
                joined = orders.where(F.col("status") == "paid").join(c, F.col("customer_id").eqNullSafe(F.col("cid")))
                return (joined.where(F.col("region").isNotNull()).groupBy("region")
                        .agg(F.coalesce(F.sum("amount"), F.lit(0.0)).alias("revenue"), F.count("*").alias("orders")))
        """
        proof = self._check(spark, max_cases=40, timeout=120)
        self.assertEqual(proof["config"]["frame"]["libraries"], ["pandas", "pyspark"])
        self.assertEqual(proof["verdict"], "PASS", proof["reasons"])


EVENTS = (
    '{"id": 1, "user": {"id": "u1", "country": "US"}, "amount": 12.5, "status": "paid", "tags": ["a", "b"]}\n'
    '{"id": 2, "user": {"id": "u2", "country": "DE"}, "amount": 300.75, "status": "paid", "tags": []}\n'
    '{"id": 3, "user": {"id": "u3", "country": "US"}, "amount": 99.99, "status": "refunded", "tags": ["c"]}\n'
)
EVENTS_TOTALS = """
    import json, sys
    totals = {}
    with open(sys.argv[1]) as f:
        for line in f:
            if not line.strip():
                continue
            e = json.loads(line)
            if e.get("status") != "paid":
                continue
            c = e["user"]["country"]
            totals[c] = totals.get(c, 0) + e["amount"]
    with open(sys.argv[2], "w") as out:
        for c in sorted(totals):
            out.write(json.dumps({"country": c, "revenue": round(totals[c], 2)}) + "\\n")
"""


class JsonUnitTests(unittest.TestCase):
    def test_cases_cover_json_paths_and_literals(self):
        from fixwitness.formats import generate_json_cases
        cases = generate_json_cases(EVENTS.encode(), attacks=False)
        by_col = {}
        for c in cases:
            by_col.setdefault(c.column, set()).add(c.category)
        self.assertTrue({"missing-key", "null", "numeric-format", "json-type"} <= by_col["amount"])
        self.assertTrue({"missing-key", "case", "unicode"} <= by_col["user.country"])
        self.assertIn("array", by_col["tags"])
        self.assertIn("schema", by_col[None])
        literal = next(c for c in cases if c.column == "amount" and c.value == "1e3")
        self.assertIn(b'"amount": 1e3', literal.content)
        missing = next(c for c in cases if c.column == "user.country" and c.category == "missing-key")
        self.assertIn(b'"user": {"id": "u2"}', missing.content)

    def test_wrapped_array_keeps_its_wrapper(self):
        from fixwitness.formats import generate_json_cases, parse_json_sample
        sample = json.dumps({"meta": {"page": 1}, "data": [{"a": 1}, {"a": 2}]}).encode()
        for c in generate_json_cases(sample, attacks=False):
            if c.value == "<no records>":
                self.assertEqual(json.loads(c.content), {"meta": {"page": 1}, "data": []})
            elif c.category not in ("file-structure",):
                self.assertEqual(json.loads(c.content)["meta"], {"page": 1})
        from fixwitness.cases import SampleError
        with self.assertRaises(SampleError):
            parse_json_sample(b'{"a": [{"x": 1}], "b": [{"y": 2}]}')

    def test_json_outputs_compare_by_value(self):
        from fixwitness.compare import CompareOptions, compare
        opts = CompareOptions(mode="json")
        self.assertEqual(compare(b'{"a": 1, "b": [1, 2]}', b'{"b": [1, 2], "a": 1.0}', opts)[0], "same-data")
        st, det = compare(b'{"a": 1, "b": {"c": "x"}}\n', b'{"a": 1, "b": {"c": "y"}}\n', opts)
        self.assertEqual((st, det), ("changed", ['b.c: "x" -> "y"']))
        self.assertEqual(compare(b'{"a": true}', b'{"a": 1}', opts)[0], "changed")
        self.assertEqual(compare(b'[{"a": 1}, {"a": 2}]', b'[{"a": 2}, {"a": 1}]',
                                 CompareOptions(mode="json", unordered=True))[0], "same-data")
        self.assertEqual(compare(b'{"t": 1, "v": 2}', b'{"t": 5, "v": 2}',
                                 CompareOptions(mode="json", ignore_columns={"t"}))[0], "same-data")


class JsonModeTests(TempDirTest):
    def _check(self, after: str, before: str = EVENTS_TOTALS, **extra):
        write(self.tmp / "events.jsonl", EVENTS)
        write(self.tmp / "before.py", before)
        write(self.tmp / "after.py", after)
        settings = dict(before=str(self.tmp / "before.py"), after=str(self.tmp / "after.py"),
                        sample=str(self.tmp / "events.jsonl"), attacks=False)
        settings.update(extra)
        return self.check(**settings)

    def test_equivalent_refactor_passes(self):
        proof = self._check("""
            import json, sys
            from collections import defaultdict

            def main(src, dst):
                totals = defaultdict(int)
                with open(src) as f:
                    for e in (json.loads(l) for l in f if l.strip()):
                        if e.get("status") == "paid":
                            totals[e["user"]["country"]] += e["amount"]
                with open(dst, "w") as out:
                    out.writelines(json.dumps({"country": c, "revenue": round(v, 2)}) + "\\n"
                                   for c, v in sorted(totals.items()))

            main(*sys.argv[1:3])
        """)
        self.assertEqual(proof["verdict"], "PASS", proof["reasons"])
        self.assertEqual(proof["config"]["output"], "json")

    def test_strict_key_access_fails_on_a_missing_key(self):
        proof = self._check(EVENTS_TOTALS.replace('e.get("status")', 'e["status"]'))
        self.assertEqual(proof["verdict"], "FAIL")
        self.assertIn(("missing-key", "status"), {(d["category"], d["column"]) for d in proof["differences"]})

    def test_float_conversion_fails_on_a_large_integer(self):
        proof = self._check(EVENTS_TOTALS.replace('+ e["amount"]', '+ float(e["amount"])'))
        self.assertEqual(proof["verdict"], "FAIL")
        self.assertIn("numeric-format", {d["category"] for d in proof["differences"]})

    def test_a_changing_timestamp_key_is_ignored(self):
        stamped = EVENTS_TOTALS.replace('"revenue": round(totals[c], 2)}',
                                        '"revenue": round(totals[c], 2), "run_at": __import__("time").time_ns()}')
        proof = self._check(stamped, before=stamped)
        self.assertEqual(proof["verdict"], "PASS", proof["reasons"])
        self.assertIn("run_at", proof["config"]["auto_ignored_columns"])


SNOWFLAKE_REVENUE = """
    select c.region, sum(iff(o.status = 'paid', o.amount, 0)) as revenue, count(*) as orders
    from analytics.raw.orders o
    join analytics.raw.customers c on c.customer_id = o.customer_id
    group by c.region
"""


@unittest.skipUnless(importlib.util.find_spec("sqlglot"), "sqlglot not installed")
class DialectTests(TempDirTest):
    _check = SqlModeTests._check

    def test_translate_reduces_qualified_names(self):
        from fixwitness.sql import translate
        out = translate("select * from analytics.raw.ORDERS o join `p.d.customers` c using (customer_id)",
                        "bigquery", "duckdb", {"orders", "customers"})
        self.assertNotIn("analytics", out)
        self.assertNotIn("p.d", out)
        self.assertIn("orders", out.lower())

    def test_snowflake_refactor_passes_and_ilike_fails(self):
        ok = self._check("""
            select c.region,
                   sum(case when o.status = 'paid' then o.amount else 0 end) as revenue,
                   count(*) as orders
            from raw.orders as o
            inner join raw.customers as c on o.customer_id = c.customer_id
            group by 1
        """, before_sql=SNOWFLAKE_REVENUE, dialect="snowflake")
        self.assertEqual(ok["verdict"], "PASS", ok["reasons"])
        self.assertEqual(ok["config"]["sql"]["dialect"], "snowflake")
        bad = self._check(SNOWFLAKE_REVENUE.replace("o.status = 'paid'", "o.status ilike 'paid'"),
                          before_sql=SNOWFLAKE_REVENUE, dialect="snowflake", review_unseen=False)
        self.assertEqual(bad["verdict"], "FAIL")
        self.assertIn("case", {d["category"] for d in bad["differences"]})
        review = self._check(SNOWFLAKE_REVENUE.replace("o.status = 'paid'", "o.status ilike 'paid'"),
                             before_sql=SNOWFLAKE_REVENUE, dialect="snowflake")
        self.assertEqual(review["verdict"], "REVIEW", review["reasons"])  # the sample has no case variant of 'paid'

    def test_bigquery_safe_divide(self):
        before = """
            select c.region, safe_divide(sum(o.amount), countif(o.status = 'paid')) as avg_paid
            from `shop.sales.orders` o join `shop.sales.customers` c using (customer_id)
            group by c.region
        """
        ok = self._check(before.replace("safe_divide(sum(o.amount), countif(o.status = 'paid'))",
                                        "sum(o.amount) / nullif(countif(o.status = 'paid'), 0)"),
                         before_sql=before, dialect="bigquery")
        self.assertEqual(ok["verdict"], "PASS", ok["reasons"])

    def test_unknown_dialect_is_refused(self):
        with self.assertRaises(PlanError):
            self._check(REVENUE, dialect="nosuchsql")


PARQUET_FILTER = """
    import sys
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    t = pq.read_table(sys.argv[1])
    paid = t.filter(pc.equal(t["status"], "paid"))
    pq.write_table(paid.select(["order_id", "amount"]), sys.argv[2])
"""


@unittest.skipUnless(importlib.util.find_spec("pyarrow"), "pyarrow not installed")
class ParquetTests(TempDirTest):
    def _check(self, after: str, **extra):
        import datetime
        import pyarrow as pa
        import pyarrow.parquet as pq
        table = pa.table({"order_id": pa.array([1, 2, 3, 4], pa.int64()),
                          "amount": pa.array([12.5, 300.75, 99.99, 5.25], pa.float64()),
                          "status": pa.array(["paid", "paid", "refunded", "paid"], pa.string()),
                          "day": pa.array([datetime.date(2026, 1, d) for d in (3, 4, 5, 6)], pa.date32())})
        pq.write_table(table, self.tmp / "orders.parquet")
        write(self.tmp / "before.py", PARQUET_FILTER)
        write(self.tmp / "after.py", after)
        settings = dict(before=str(self.tmp / "before.py"), after=str(self.tmp / "after.py"),
                        sample=str(self.tmp / "orders.parquet"), attacks=False)
        settings.update(extra)
        return self.check(**settings)

    def test_cases_keep_the_schema(self):
        import pyarrow as pa
        import pyarrow.parquet as pq
        from fixwitness.formats import generate_parquet_cases
        self._check(PARQUET_FILTER)  # writes the sample
        sample = (self.tmp / "orders.parquet").read_bytes()
        cases = generate_parquet_cases(sample)
        self.assertGreater(len(cases), 20)
        schema = pq.read_table(pa.BufferReader(sample)).schema
        for c in cases:  # every column of the sample keeps its type (schema cases add or move columns)
            got = pq.read_table(pa.BufferReader(c.content)).schema
            for field in schema:
                self.assertEqual(got.field(field.name).type, field.type, c.value)
        self.assertIn("null-column", {c.category for c in cases})

    def test_rewrite_in_python_passes(self):
        proof = self._check("""
            import sys
            import pyarrow as pa
            import pyarrow.parquet as pq

            rows = [r for r in pq.read_table(sys.argv[1]).to_pylist() if r["status"] == "paid"]
            out = pa.Table.from_pylist([{"order_id": r["order_id"], "amount": r["amount"]} for r in rows],
                                       schema=pa.schema([("order_id", pa.int64()), ("amount", pa.float64())]))
            pq.write_table(out, sys.argv[2])
        """)
        self.assertEqual(proof["verdict"], "PASS", proof["reasons"])

    def test_case_insensitive_filter_fails(self):
        proof = self._check(PARQUET_FILTER.replace('pc.equal(t["status"], "paid")',
                                                   'pc.equal(pc.utf8_lower(t["status"]), "paid")'))
        self.assertEqual(proof["verdict"], "FAIL")
        self.assertIn("case", {d["category"] for d in proof["differences"]})


class WholeChangeTests(TempDirTest):
    """`fixwitness check` with no file: every changed file, each checked the way that fits it."""

    def _repo(self):
        from pathlib import Path as P
        b = ROOT / "benchmark" / "complex"
        files = {"data/orders.csv": ORDERS, "data/customers.csv": CUSTOMERS,
                 "data/events.jsonl": (b / "C05-jsonl-events" / "events.jsonl").read_text(),
                 "sql/revenue.sql": REVENUE, "jobs/events.py": (b / "C05-jsonl-events" / "original.py").read_text(),
                 "README.md": "# readme\n"}
        if HAS["pandas"]:
            files["etl/revenue.py"] = textwrap.dedent(PD_REVENUE).lstrip()
        repo = self.repo(files)
        P(repo / "sql/revenue.sql").write_text(REVENUE.replace("count(*)", "count(o.amount)"))
        jobs = repo / "jobs/events.py"
        jobs.write_text(jobs.read_text().replace('e.get("status")', 'e["status"]'))
        if HAS["pandas"]:
            etl = repo / "etl/revenue.py"
            etl.write_text(etl.read_text().replace('("order_id", "size")', '("amount", "count")'))
        (repo / "README.md").write_text("# readme, edited\n")
        os.chdir(repo)
        return repo

    def test_items_are_classified_and_tables_found_by_name(self):
        from fixwitness.changes import plan_items
        self._repo()
        items, skipped = plan_items(load_config(None, {}))
        kinds = {i.target: i.kind for i in items}
        self.assertEqual(kinds["sql/revenue.sql"], "sql")
        self.assertEqual(kinds["jobs/events.py"], "script")
        if HAS["pandas"]:
            self.assertEqual(kinds["etl/revenue.py: revenue()"], "dataframe")
        self.assertIn(("README.md", "not code"), skipped)

    def test_every_change_is_checked_with_one_verdict(self):
        from fixwitness.changes import plan_items, run_items
        repo = self._repo()
        cfg = load_config(None, {"engine": "sqlite", "max_cases": 60, "attacks": False, "review_unseen": False})
        items, _ = plan_items(cfg)
        result = run_items(cfg, items, repo / ".fixwitness")
        self.assertEqual(result["verdict"], "FAIL")
        verdicts = {r["target"]: r["verdict"] for r in result["checks"]}
        self.assertEqual(verdicts["sql/revenue.sql"], "FAIL")
        self.assertEqual(verdicts["jobs/events.py"], "FAIL")  # the sample is events.jsonl: the script reads JSON
        if HAS["pandas"]:
            self.assertEqual(verdicts["etl/revenue.py: revenue()"], "FAIL")
        # every difference comes with a reproduction: the input, both outputs, the commands
        sql = next(r for r in result["checks"] if r["target"] == "sql/revenue.sql")
        repro = Path(sql["proof"]).parent / "repro"
        cases = sorted(repro.iterdir())
        self.assertTrue(cases)
        names = {p.name for p in cases[0].iterdir()}
        self.assertTrue({"README.md", "input.json", "original.csv", "fix.csv", "tables"} <= names, names)
        self.assertIn("git worktree add", (cases[0] / "README.md").read_text())

    def test_mcp_prove_change(self):
        from fixwitness.mcp_server import handle
        self._repo()
        reply = handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                        "params": {"name": "prove_change", "arguments": {"attacks": False, "max_cases": 30,
                                                                          "engine": "sqlite"}}})
        result = reply["result"]["structuredContent"]
        self.assertEqual(result["verdict"], "FAIL")
        self.assertIn("sql/revenue.sql", {c["target"] for c in result["checks"]})
        self.assertIn({"path": "README.md", "why": "not code"}, result["not_checked"])

    def test_accept_marks_a_difference_as_intended(self):
        repo = self._repo()
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
        r = subprocess.run([sys.executable, "-m", "fixwitness", "accept", "--target", "jobs/events.py",
                            "--category", "missing-key", "--column", "status", "--note", "status is required now"],
                           capture_output=True, text=True, env=env, cwd=repo)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('category = "missing-key"', (repo / "fixwitness.toml").read_text())
        r = subprocess.run([sys.executable, "-m", "fixwitness", "check", "jobs/events.py", "--no-attacks",
                            "--max-cases", "60"], capture_output=True, text=True, env=env, cwd=repo)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("marked as intended", r.stdout)

    def test_ui_server(self):
        import threading
        import urllib.request
        from http.server import ThreadingHTTPServer
        from fixwitness.ui import Handler, State
        repo = self._repo()
        state = State(repo)
        server = ThreadingHTTPServer(("127.0.0.1", 0), type("H", (Handler,), {"state": state}))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        try:
            with self.assertRaises(urllib.error.HTTPError):  # no token, no access
                urllib.request.urlopen(base + "/api/plan")
            plan = json.load(urllib.request.urlopen(f"{base}/api/plan?t={state.token}"))
            self.assertIn("sql/revenue.sql", [i["target"] for i in plan["items"]])
            req = urllib.request.Request(base + "/api/accept", method="POST",
                                         data=json.dumps({"category": "case", "column": "orders.status"}).encode(),
                                         headers={"X-Fixwitness-Token": state.token})
            self.assertEqual(json.load(urllib.request.urlopen(req))["accepted"]["category"], "case")
            self.assertIn("[[accept]]", (repo / "fixwitness.toml").read_text())
        finally:
            server.shutdown()
            server.server_close()

    def test_adapter_claims_a_new_kind_of_file(self):
        from fixwitness.changes import plan_items, run_items
        repo = self._repo()
        write(repo / "jobs" / "clean.etl", "import csv, sys\nrows = list(csv.reader(open(sys.argv[1])))\n"
              "csv.writer(open(sys.argv[2], 'w', newline='')).writerows(rows)\n")
        write(repo / "tools" / "fw_adapters.py", textwrap.dedent("""
            class EtlJob:
                name = "etl job"
                def claims(self, path, root):
                    return path.suffix == ".etl"
                def settings(self, path, root):
                    return {"run": "python3 {script} {input} {output}", "sample": "data/orders.csv",
                            "attacks": False, "allow_any_command": True}
        """))
        git(repo, "add", ".")
        git(repo, "commit", "-q", "-m", "etl job")
        write(repo / "jobs" / "clean.etl", (repo / "jobs" / "clean.etl").read_text().replace(
            "writerows(rows)", "writerows(r for r in rows if r[2] != '')"))
        os.environ["FIXWITNESS_ADAPTERS"] = "tools/fw_adapters.py:EtlJob"
        try:
            cfg = load_config(None, {"review_unseen": False})
            items, _ = plan_items(cfg)
            item = next(i for i in items if i.target == "jobs/clean.etl")
            self.assertEqual(item.kind, "etl job")
            self.assertNotIn("allow_any_command", item.overrides)
            result = run_items(cfg, [item])
            self.assertEqual(result["checks"][0]["verdict"], "FAIL")  # rows with an empty amount are dropped
        finally:
            del os.environ["FIXWITNESS_ADAPTERS"]

    def test_proofs_match_the_published_schema(self):
        try:
            import jsonschema
        except ImportError:
            self.skipTest("jsonschema not installed")
        from fixwitness.report import write_outputs
        schema = json.loads((ROOT / "docs" / "proof.schema.json").read_text())
        repo = self._repo()
        proof = self.check(path="sql/revenue.sql", engine="sqlite", max_cases=30,
                           tables={"orders": "data/orders.csv", "customers": "data/customers.csv"})
        record = json.loads(write_outputs(proof, repo / "out").read_text())
        jsonschema.validate(record, schema)
        self.assertTrue(record["$schema"].endswith("docs/proof.schema.json"))

    def test_cli_with_no_file(self):
        self._repo()
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
        r = subprocess.run([sys.executable, "-m", "fixwitness", "check", "--dry-run"], capture_output=True,
                           text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("sql/revenue.sql", r.stdout)
        self.assertIn("README.md: not code", r.stdout)


class DbtManifestTests(TempDirTest):
    """A dbt project checked from manifests (what dbt compile writes): relation names, the graph,
    seeds as tables, and the models downstream of the change."""

    def _manifests(self):
        R = lambda n: f'"memory"."main"."{n}"'  # noqa: E731

        def node(kind, name, code=None, deps=(), mat="table", path=None):
            n = {"resource_type": kind, "name": name, "package_name": "shop", "language": "sql",
                 "original_file_path": path or f"models/{name}.sql", "relation_name": R(name),
                 "config": {"materialized": mat}, "depends_on": {"nodes": list(deps)}}
            if code is not None:
                n["compiled_code"] = code
            return n

        def manifest(stg, rev):
            return {"metadata": {"adapter_type": "duckdb", "project_name": "shop"}, "sources": {}, "nodes": {
                "seed.shop.raw_orders": node("seed", "raw_orders", path="seeds/raw_orders.csv"),
                "seed.shop.raw_customers": node("seed", "raw_customers", path="seeds/raw_customers.csv"),
                "model.shop.stg_orders": node("model", "stg_orders", stg, ["seed.shop.raw_orders"], "view"),
                "model.shop.paid": node("model", "paid", None, ["model.shop.stg_orders"], "ephemeral"),
                "model.shop.stg_customers": node("model", "stg_customers",
                                                 f"select customer_id, region from {R('raw_customers')}",
                                                 ["seed.shop.raw_customers"]),
                "model.shop.revenue": node("model", "revenue", rev, ["model.shop.paid", "model.shop.stg_customers"])}}

        stg = f"select order_id, customer_id, amount, status from {R('raw_orders')}"
        # The CTE `orders` has the name of a column: dbt's graph, not the SQL, gives the order.
        rev = (f"with __dbt__cte__paid as (select * from {R('stg_orders')} where status = 'paid'), "
               f"orders as (select * from __dbt__cte__paid) "
               f"select c.region, sum(o.amount) as revenue, count(*) as orders "
               f"from orders o join {R('stg_customers')} c using (customer_id) group by c.region")
        write(self.tmp / "dbt_project.yml", "name: shop\nprofile: shop\n")
        write(self.tmp / "seeds/raw_orders.csv", ORDERS)
        write(self.tmp / "seeds/raw_customers.csv", CUSTOMERS)
        for name, (a, b) in {"base": (stg, rev), "ok": (stg, rev.replace("count(*)", "count(1)")),
                             "bad": (stg.replace("status from", "lower(status) as status from"), rev)}.items():
            (self.tmp / f"{name}.json").write_text(json.dumps(manifest(a, b)))
        os.chdir(self.tmp)

    def test_change_in_staging_is_judged_on_the_mart(self):
        self._manifests()
        bad = self.check(manifest="bad.json", base_manifest="base.json", engine="sqlite")
        self.assertEqual(bad["verdict"], "FAIL")
        self.assertEqual(bad["inputs"]["dbt"]["changed_models"], ["stg_orders"])
        self.assertEqual(bad["inputs"]["dbt"]["compared"], ["revenue", "stg_orders"])
        self.assertIn("case", {d["category"] for d in bad["differences"]})
        ok = self.check(manifest="ok.json", base_manifest="base.json", engine="sqlite")
        self.assertEqual(ok["verdict"], "PASS", ok["reasons"])
        from fixwitness.report import write_outputs
        result = replay(json.loads(write_outputs(ok, self.tmp / "out").read_text()))
        self.assertTrue(result["reproduced"], result["problems"])

    def test_change_only_a_staging_table_shows_fails(self):
        """The mart never reads `status` values, but the staging table stores them: that is a difference."""
        self._manifests()
        base = json.loads((self.tmp / "base.json").read_text())
        code = base["nodes"]["model.shop.stg_orders"]["compiled_code"]
        base["nodes"]["model.shop.stg_orders"]["compiled_code"] = code.replace("amount,", "amount * 1000 as amount_ms, amount,")
        (self.tmp / "extra.json").write_text(json.dumps(base))
        base["nodes"]["model.shop.stg_orders"]["compiled_code"] = code.replace("amount,", "amount as amount_ms, amount,")
        (self.tmp / "units.json").write_text(json.dumps(base))
        report = self.check(manifest="extra.json", base_manifest="units.json", engine="sqlite")
        self.assertEqual(report["verdict"], "FAIL", report["reasons"])
        self.assertIn("stg_orders", report["inputs"]["dbt"]["compared"])

    def test_no_change_is_reported(self):
        self._manifests()
        with self.assertRaises(PlanError):
            self.check(manifest="base.json", base_manifest="base.json", engine="sqlite")

    def test_package_through_its_integration_tests(self):
        """A dbt package's sources read the integration tests' seeds; only what the outputs read runs."""
        from fixwitness.dbtmode import runnable_project, source_schema
        R = lambda n: f'"fixwitness"."pkg_tests"."{n}"'  # noqa: E731

        def manifest(stg):
            seed = lambda n: {"resource_type": "seed", "name": n, "package_name": "pkg_tests",  # noqa: E731
                              "original_file_path": f"seeds/{n}.csv", "relation_name": R(n), "schema": "pkg_tests"}
            model = lambda n, code, deps: {"resource_type": "model", "name": n, "package_name": "pkg",  # noqa: E731
                                           "language": "sql", "relation_name": R(n), "compiled_code": code,
                                           "config": {"materialized": "table"}, "depends_on": {"nodes": deps}}
            return {"metadata": {"adapter_type": "duckdb", "project_name": "pkg_tests"},
                    "sources": {"source.pkg.raw.orders": {"source_name": "raw", "name": "orders",
                                                          "identifier": "orders", "schema": "pkg_tests",
                                                          "relation_name": R("orders")}},
                    "nodes": {"seed.pkg_tests.orders": seed("orders"), "seed.pkg_tests.unused": seed("unused"),
                              "model.pkg.stg": model("stg", stg, ["source.pkg.raw.orders"]),
                              "model.pkg.rev": model("rev", f"select status, sum(amount) as total from {R('stg')} "
                                                            f"group by status", ["model.pkg.stg"]),
                              # Not read by the compared model: never built (it would fail if it were).
                              "model.pkg.broken": model("broken", "select * from no_such_table", [])}}

        write(self.tmp / "pkg/dbt_project.yml", "name: pkg\n")
        write(self.tmp / "pkg/models/stg.sql", "select 1\n")
        write(self.tmp / "pkg/integration_tests/dbt_project.yml", "name: pkg_tests\nprofile: x\n")
        write(self.tmp / "pkg/integration_tests/packages.yml", "packages:\n  - local: ../\n")
        write(self.tmp / "pkg/integration_tests/seeds/orders.csv", ORDERS)
        write(self.tmp / "pkg/integration_tests/seeds/unused.csv", "a,b\n1,2\n")
        tests = self.tmp / "pkg/integration_tests"
        self.assertEqual(runnable_project(self.tmp / "pkg"), tests)
        self.assertEqual(runnable_project(tests), tests)
        stg = f"select order_id, amount, status from {R('orders')}"
        for name, sql in {"base": stg, "ok": stg.replace("select order_id", "select  order_id "),
                          "bad": stg.replace("status from", "lower(status) as status from")}.items():
            (tests / f"{name}.json").write_text(json.dumps(manifest(sql)))
        self.assertEqual(source_schema(tests / "base.json"), "pkg_tests")
        os.chdir(tests)
        bad = self.check(manifest="bad.json", base_manifest="base.json", engine="sqlite")
        self.assertEqual(bad["verdict"], "FAIL")
        self.assertEqual(sorted(bad["inputs"]["tables"]), ["orders"])  # the unused seed is left out
        ok = self.check(manifest="ok.json", base_manifest="base.json", engine="sqlite")
        self.assertEqual(ok["verdict"], "PASS", ok["reasons"])


@unittest.skipUnless(os.environ.get("FIXWITNESS_DBT_PROJECT") and shutil.which("dbt"),
                     "needs dbt-core + dbt-duckdb and FIXWITNESS_DBT_PROJECT (a jaffle_shop checkout)")
class DbtProjectTests(TempDirTest):
    """dbt-labs' jaffle_shop, compiled by dbt itself: its orders model uses a Jinja loop."""

    def _project(self):
        src = Path(os.environ["FIXWITNESS_DBT_PROJECT"])
        repo = self.tmp / "repo"
        shutil.copytree(src, repo, ignore=shutil.ignore_patterns(".git", "target", "logs", "dbt_packages"))
        git(repo, "init", "-q")
        git(repo, "add", ".")
        git(repo, "commit", "-q", "-m", "original")
        os.chdir(repo)
        return repo

    def test_wrong_and_correct_changes(self):
        """min -> max on order_date: jaffle_shop's own schema.yml declares order_id not_null, so a
        wrong change that only shows through a NULL order_id (count(order_id) vs count(*)) is exactly
        the input the project's contract excludes, and fixwitness correctly reviews it instead of
        failing (DbtContractTests covers that). min/max differs on the sample data itself, with no
        contract in the way: jaffle_shop has repeat customers with orders on different dates."""
        repo = self._project()
        customers = repo / "models" / "customers.sql"
        original = customers.read_text()
        self.assertIn("min(order_date) as first_order", original)
        customers.write_text(original.replace("min(order_date) as first_order", "max(order_date) as first_order"))
        bad = self.check(path="models", max_cases=120)
        self.assertEqual(bad["verdict"], "FAIL", bad["reasons"])
        self.assertIn("customers", bad["inputs"]["dbt"]["changed_models"])
        customers.write_text(original.replace("final", "result"))
        ok = self.check(path="models", max_cases=120)
        self.assertEqual(ok["verdict"], "PASS", ok["reasons"])

    @unittest.skipUnless(os.environ.get("FIXWITNESS_TEST_POSTGRES") and importlib.util.find_spec("dbt.adapters.postgres"),
                         "needs a Postgres server and dbt-postgres (CI)")
    def test_compiled_and_run_in_postgres(self):
        """--warehouse: dbt compiles with the warehouse's own adapter, in a private schema that is
        dropped afterwards, and both versions run there."""
        import psycopg
        from fixwitness.warehouse import parse_url
        url = os.environ["FIXWITNESS_TEST_POSTGRES"]
        repo = self._project()
        customers = repo / "models" / "customers.sql"
        original = customers.read_text()
        customers.write_text(original.replace("min(order_date) as first_order", "max(order_date) as first_order"))
        bad = self.check(path="models", max_cases=40, warehouse=url)
        self.assertEqual(bad["verdict"], "FAIL", bad["reasons"])
        self.assertTrue(any("dbt-postgres adapter" in n for n in bad["notes"]), bad["notes"])
        self.assertEqual(bad["inputs"]["dbt"]["adapter"], "postgres")
        customers.write_text(original.replace("final", "result"))
        ok = self.check(path="models", max_cases=40, warehouse=url)
        self.assertEqual(ok["verdict"], "PASS", ok["reasons"])
        i = parse_url(url)
        with psycopg.connect(host=i["host"], port=i["port"], user=i["user"], dbname=i["path"]) as con:
            left = con.execute("select count(*) from information_schema.schemata where schema_name like 'fw_%'").fetchone()[0]
        self.assertEqual(left, 0)


class RobustnessFindingsTests(TempDirTest):
    """A data change that only crashes on malformed text (" 42 ", 2_500) is a robustness finding, not a failure."""
    HEAD = """
        import csv, re, sys
        rows = list(csv.reader(open(sys.argv[1], newline="")))
        w = csv.writer(open(sys.argv[2], "w", newline=""))
        w.writerow(["total"])
        vals = []
        for r in rows[1:]:
            v = r[0]
    """
    def run_pair(self, after_parse, **settings):
        tail = """
            vals.append(%s)
        w.writerow([sum(vals)])
        """
        write(self.tmp / "before.py", self.HEAD + tail % "float(v)")
        write(self.tmp / "after.py", self.HEAD + tail % after_parse)
        write(self.tmp / "sample.csv", "amount\n1\n2\n3\n4\n")
        os.chdir(self.tmp)
        return self.check(before="before.py", after="after.py", sample="sample.csv", attacks=False, **settings)

    STRICT_PARSE = "float(v) if re.fullmatch(r'-?[0-9]+([.][0-9]+)?', v) else int('x')"

    def test_a_crash_on_malformed_text_is_reported_but_does_not_fail(self):
        result = self.run_pair(self.STRICT_PARSE)
        self.assertEqual(result["verdict"], "PASS")
        self.assertGreater(result["behavior"]["review_differences"], 0)

    def test_a_crash_on_an_ordinary_value_of_a_numeric_column_still_fails(self):
        """stripe@v0.14.1: quantity = 0 made the fixed query divide by zero. Zero is a number, not malformed text."""
        result = self.run_pair("float(v) if float(v) != 0 else 1 / 0")  # crashes on the number 0 only
        self.assertEqual(result["verdict"], "FAIL")
        failing = [d for d in result["differences"] if d["kind"] == "valid"]
        self.assertTrue(any(d["value"] == "0" for d in failing), failing)

    def test_fits_column(self):
        from fixwitness.core import _fits_column
        self.assertTrue(_fits_column("integer", "0"))
        self.assertTrue(_fits_column("number", "0.005 | 0.005"))
        self.assertTrue(_fits_column("number", "-3"))
        self.assertFalse(_fits_column("integer", "1.0"))      # a decimal in an integer column
        self.assertFalse(_fits_column("number", " 42 "))      # padded
        self.assertFalse(_fits_column("number", "2_500"))
        self.assertFalse(_fits_column("number", "+7"))
        self.assertFalse(_fits_column("text", "0"))
        self.assertFalse(_fits_column(None, "0"))

    def test_strict_robustness_makes_it_a_failure(self):
        result = self.run_pair(self.STRICT_PARSE, strict_robustness=True)
        self.assertEqual(result["verdict"], "FAIL")

    def test_a_changed_value_still_fails(self):
        result = self.run_pair("float(v) * 1.5")
        self.assertEqual(result["verdict"], "FAIL")

    def test_the_same_number_written_differently_is_not_a_difference(self):
        from fixwitness.compare import CompareOptions, compare
        o = CompareOptions(mode="csv", numeric_forms=True)
        same = lambda x, y: compare(f"x\n{x}\n".encode(), f"x\n{y}\n".encode(), o)[0] != "changed"
        self.assertTrue(same("1", "1.0"))
        self.assertTrue(same("1e+30", "1e30"))
        self.assertTrue(same("-0.0", "0.0"))
        # but a lost digit, a different value and a code with leading zeros are still differences
        self.assertFalse(same("12345678901234567890", "12345678901234567891"))
        self.assertFalse(same("999999999999999999999999999999", "1e30"))
        self.assertFalse(same("1", "1.5"))
        self.assertFalse(same("007", "7"))
        self.assertEqual(compare(b"x\n1\n", b"x\n1.0\n", CompareOptions(mode="csv"))[0], "changed")  # the default

    def test_the_migration_profile_sets_its_options_and_yields_to_the_user(self):
        cfg = load_config(None, {"profile": "migration", "before": "a.py", "after": "b.py"})
        self.assertTrue(cfg.same_numbers)
        self.assertIn("whitespace", cfg.review)
        own = load_config(None, {"profile": "migration", "review": "case", "before": "a.py", "after": "b.py"})
        self.assertEqual(own.review, ["case"])
        with self.assertRaises(ConfigError):
            load_config(None, {"profile": "nope", "before": "a.py", "after": "b.py"})

    def test_the_sign_of_a_zero_is_not_a_difference(self):
        from fixwitness.compare import CompareOptions, compare
        self.assertEqual(compare(b"x\n0.0\n", b"x\n-0.0\n", CompareOptions(mode="csv"))[0], "same-data")
        self.assertEqual(compare(b"x\n0.0\n", b"x\n0.5\n", CompareOptions(mode="csv"))[0], "changed")


class RegressionCheckTests(unittest.TestCase):
    """Regression tests."""

    def test_reports_a_changed_outcome_and_a_missing_candidate(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("check_regression", ROOT / "benchmark" / "realrepo" / "check_regression.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        expected = [{"id": "a", "expected": "FAIL", "why": "catch"}, {"id": "b", "expected": "PASS", "why": "guard"},
                    {"id": "c", "expected": "PASS", "why": "guard"}]
        results = [{"id": "a", "outcome": "PASS", "detail": ""}, {"id": "b", "outcome": "PASS", "detail": ""}]
        problems = mod.check(results, expected)
        self.assertEqual(len(problems), 2)
        self.assertIn("a: PASS instead of FAIL", problems[0])
        self.assertIn("c: did not run", problems[1])
        self.assertEqual(mod.check([{"id": "a", "outcome": "FAIL"}, {"id": "b", "outcome": "PASS"},
                                    {"id": "c", "outcome": "PASS"}], expected), [])

    def test_the_expected_file_is_well_formed(self):
        import csv
        rows = list(csv.DictReader((ROOT / "benchmark" / "realrepo" / "regression.csv").open(encoding="utf-8")))
        self.assertGreaterEqual(len(rows), 10)
        self.assertTrue(all(r["expected"] in ("PASS", "FAIL") and r["id"] and r["why"] for r in rows))
        self.assertEqual(len({r["id"] for r in rows}), len(rows))


class ReportAnswerTests(TempDirTest):
    """The first lines of a result are the answer: what is wrong, one example, how to reproduce it."""

    def result(self):
        write(self.tmp / "sample.csv", "id,amount\n1,10\n2,\n3,30\n")
        body = """
            import csv, sys
            rows = list(csv.DictReader(open(sys.argv[1], newline="")))
            n = %s
            w = csv.writer(open(sys.argv[2], "w", newline=""))
            w.writerow(["n"])
            w.writerow([n])
        """
        write(self.tmp / "before.py", body % "len(rows)")
        write(self.tmp / "after.py", body % "len([r for r in rows if r['amount']])")
        os.chdir(self.tmp)
        return self.check(before="before.py", after="after.py", sample="sample.csv", attacks=False)

    def test_a_changed_value_is_said_as_a_changed_value(self):
        proof = self.result()
        self.assertEqual(proof["verdict"], "FAIL")
        text = " ".join(d.get("explanation") or "" for d in proof["differences"])
        self.assertIn("`n` changes from 3 to 2", text)        # not "1 row instead of 1; a new row appears"
        self.assertNotIn("a new row", text)

    def test_the_report_starts_with_the_answer(self):
        from fixwitness.report import markdown
        text = markdown(self.result(), "out/proof.json")
        head = text.split("\n\n")[:4]
        self.assertTrue(head[0].startswith("## fixwitness: FAIL"))
        self.assertIn("The fix changes output on", head[1])
        self.assertTrue(head[2].startswith("For example:"), head)
        self.assertIn("fixwitness replay out/proof.json", text)
        self.assertNotIn("Security | not checked", text)       # no row for a check nobody asked for
        self.assertNotIn("**Why:**", text)                      # the first reason is the answer; it is not repeated


class AutoMigrationProfileTests(TempDirTest):
    """Two sides that import different DataFrame libraries are a migration: the profile applies by itself."""
    BODY = """
        import csv, sys
        rows = list(csv.DictReader(open(sys.argv[1], newline="")))
        total = sum(float(r["amount"]) for r in rows if r["amount"])
        w = csv.writer(open(sys.argv[2], "w", newline=""))
        w.writerow(["total"])
        w.writerow([%s])
    """

    def run_pair(self, before_lib, after_lib, **settings):
        # the library import sits in a branch that never runs, so neither library has to be installed
        body = textwrap.dedent(self.BODY).lstrip()
        write(self.tmp / "before.py", f"if False:\n    import {before_lib}\n" + body % "int(total)")
        write(self.tmp / "after.py", f"if False:\n    import {after_lib}\n" + body % "float(total)")
        write(self.tmp / "sample.csv", "amount\n1\n2\n3\n")
        os.chdir(self.tmp)
        return self.check(before="before.py", after="after.py", sample="sample.csv", attacks=False, **settings)

    def test_pandas_to_polars_applies_the_migration_profile(self):
        proof = self.run_pair("pandas", "polars")
        self.assertEqual(proof["verdict"], "PASS", proof["reasons"])  # "6" and "6.0" are the same number
        self.assertTrue(any("migration profile is applied" in n for n in proof["notes"]), proof["notes"])
        from fixwitness.report import markdown
        self.assertIn("migration profile is applied", markdown(proof))  # also in the terminal report, not only the HTML

    def test_the_same_library_on_both_sides_is_not_a_migration(self):
        proof = self.run_pair("pandas", "pandas")
        self.assertEqual(proof["verdict"], "FAIL", proof["reasons"])  # an int turning into a float is a change
        self.assertFalse(any("migration profile" in n for n in proof["notes"]))

    def test_a_migration_proof_replays(self):
        """The proof records the profile's settings (numbers by value, the review categories) and the user's `none`,
        so a replay compares the same way the original run did. It used to say NOT REPRODUCED."""
        from fixwitness.core import replay
        for settings in ({}, {"profile": "none"}, {"same_numbers": True}):
            proof = self.run_pair("pandas", "polars", **settings)
            self.assertTrue(replay(proof)["reproduced"], (settings, proof["verdict"], replay(proof)))

    def test_profile_none_turns_it_off(self):
        proof = self.run_pair("pandas", "polars", profile="none")
        self.assertEqual(proof["verdict"], "FAIL", proof["reasons"])


class RollingWindowRowsTests(TempDirTest):
    """Code that needs N rows writes nothing for fewer, so a 3-row case compared empty with empty."""
    SCRIPT = """
        import csv, sys
        rows = list(csv.reader(open(sys.argv[1], newline="")))
        head, data = rows[0], [float(r[0]) for r in rows[1:]]
        w = csv.writer(open(sys.argv[2], "w", newline=""))
        w.writerow(["rolling"])
        for i in range(4, len(data)):          # a rolling sum over 5 rows: nothing for fewer
            w.writerow([sum(data[i - 4:i + 1]) * %s])
    """

    def run_pair(self, factor):
        write(self.tmp / "before.py", self.SCRIPT % "1")
        write(self.tmp / "after.py", self.SCRIPT % factor)
        write(self.tmp / "sample.csv", "price\n" + "".join(f"{100 + i}\n" for i in range(20)))
        os.chdir(self.tmp)
        return self.check(before="before.py", after="after.py", sample="sample.csv", attacks=False)

    def test_a_change_is_seen_when_the_window_needs_more_than_three_rows(self):
        result = self.run_pair("1.01")
        self.assertEqual(result["verdict"], "FAIL")
        self.assertGreater(result["behavior"]["changed"], 10)
        self.assertTrue(any("first 5 rows" in w for w in result["warnings"]), result["warnings"])

    def test_an_unchanged_rolling_function_still_passes(self):
        result = self.run_pair("1")
        self.assertEqual(result["verdict"], "PASS")
        self.assertEqual(result["behavior"]["changed"], 0)


@unittest.skipUnless(os.environ.get("FIXWITNESS_TEST_POSTGRES"),
                     "needs a Postgres server: FIXWITNESS_TEST_POSTGRES=postgres://USER@HOST:PORT/DB (CI)")
class WarehouseTests(TempDirTest):
    """Both versions run in a real Postgres server, each run in its own schema."""
    _sql_check = SqlModeTests._check

    def _check(self, after_sql, **extra):
        return self._sql_check(after_sql, warehouse=os.environ["FIXWITNESS_TEST_POSTGRES"], max_cases=40, **extra)

    def test_wrong_and_correct_changes_in_postgres(self):
        ok = self._check(REVENUE.replace("count(*) as orders", "count(1) as orders"))
        self.assertEqual(ok["verdict"], "PASS", ok["reasons"])
        self.assertEqual(ok["inputs"]["engine"], "warehouse")
        bad = self._check(REVENUE.replace("count(*)", "count(o.amount)"), review_unseen=False)
        self.assertEqual(bad["verdict"], "FAIL")
        self.assertIn("null-column", {d["category"] for d in bad["differences"]})

    def test_postgres_semantics(self):
        # DISTINCT ON exists in Postgres (not SQLite), and Postgres sorts NULLs first in DESC order:
        # the original picks an empty amount where max() skips it. Only the warehouse shows this.
        before = "select distinct on (customer_id) customer_id, amount from orders order by customer_id, amount desc"
        after = "select customer_id, max(amount) as amount from orders group by customer_id"
        proof = self._sql_check(after, before_sql=before, warehouse=os.environ["FIXWITNESS_TEST_POSTGRES"],
                                max_cases=40, review_unseen=False)
        self.assertEqual(proof["verdict"], "FAIL", proof["reasons"])

    def test_leftover_schemas_are_dropped(self):
        import psycopg
        from fixwitness.warehouse import parse_url
        self._check(REVENUE)
        i = parse_url(os.environ["FIXWITNESS_TEST_POSTGRES"])
        with psycopg.connect(host=i["host"], port=i["port"], user=i["user"], dbname=i["path"]) as con:
            left = con.execute("select count(*) from information_schema.schemata where schema_name like 'fw_%'").fetchone()[0]
        self.assertEqual(left, 0)



class WarehouseUnitTests(unittest.TestCase):
    def test_urls(self):
        from fixwitness.warehouse import ident, parse_url
        with self.assertRaises(ConfigError):
            load_config(None, {"warehouse": "postgres://u:secret@localhost/db"})  # recorded in the proof
        with self.assertRaises(ConfigError):
            load_config(None, {"warehouse": "mysql://u@localhost/db"})
        sf = parse_url("snowflake://me@xy12345/ANALYTICS?warehouse=WH&role=DEV")
        self.assertEqual((sf["host"], sf["path"], sf["query"]["warehouse"]), ("xy12345", "ANALYTICS", "WH"))
        self.assertEqual((ident("order_id", "snowflake"), ident("Order ID", "postgres")), ("order_id", '"Order ID"'))


class SetupTests(TempDirTest):
    def test_setup_merges_and_never_overwrites(self):
        from unittest import mock
        from fixwitness.setup import setup
        root = self.tmp
        write(root / ".mcp.json", '{"mcpServers": {"other": {"command": "x"}}}')
        write(root / "etl" / "job.py", "import pandas as pd\n")
        out = setup("claude", root, instructions=True)
        data = json.loads((root / ".mcp.json").read_text())
        self.assertEqual(set(data["mcpServers"]), {"other", "fixwitness"})
        self.assertIn("prove_change", (root / "CLAUDE.md").read_text())
        self.assertIn("already has", setup("claude", root)[0])
        setup("vscode", root)
        self.assertEqual(json.loads((root / ".vscode" / "mcp.json").read_text())["servers"]["fixwitness"]["type"], "stdio")
        setup("github", root)
        wf = (root / ".github" / "workflows" / "fixwitness.yml").read_text()
        self.assertIn("install: duckdb,pandas", wf)
        self.assertIn("pull-requests: write", wf)
        write(root / ".pre-commit-config.yaml", "repos:\n  - repo: https://github.com/psf/black\n    rev: 24.1.0\n")
        with mock.patch("fixwitness.setup._latest_commit", return_value="a" * 40):
            setup("pre-commit", root)
        text = (root / ".pre-commit-config.yaml").read_text()
        self.assertIn("psf/black", text)
        self.assertIn("id: fixwitness", text)
        self.assertTrue(out)

    def test_pre_commit_pins_a_commit_not_a_missing_tag(self):
        from unittest import mock
        from fixwitness.setup import setup
        sha = "0123456789abcdef0123456789abcdef01234567"
        with mock.patch("fixwitness.setup._latest_commit", return_value=sha):
            setup("pre-commit", self.tmp)
        text = (self.tmp / ".pre-commit-config.yaml").read_text()
        self.assertTrue(text.startswith("repos:\n  - repo: https://github.com/batrarishab14/fixwitness\n"), text)
        self.assertIn(f"rev: {sha}  #", text)
        self.assertIn("pre-commit autoupdate --bleeding-edge", text)
        self.assertNotIn("rev: v", text)
        other = self.tmp / "offline"
        other.mkdir()
        with mock.patch("fixwitness.setup._latest_commit", return_value=None):
            setup("pre-commit", other)
        self.assertIn("rev: main  #", (other / ".pre-commit-config.yaml").read_text())

    def test_pre_commit_hook_entries_parse(self):
        from fixwitness.cli import build_parser
        hooks = (ROOT / ".pre-commit-hooks.yaml").read_text()
        entries = [line.split("entry:", 1)[1].split() for line in hooks.splitlines() if line.strip().startswith("entry:")]
        ids = [line.split("id:", 1)[1].strip() for line in hooks.splitlines() if line.startswith("- id:")]
        self.assertEqual(ids, ["fixwitness", "fixwitness-fast"])
        for entry in entries:
            self.assertEqual(entry[0], "fixwitness")
            args = build_parser().parse_args(entry[1:])
            self.assertTrue(args.no_attacks)


class CliAndMcpTests(TempDirTest):
    def run_cli(self, *args, cwd=None, stdin=None):
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
        return subprocess.run([sys.executable, "-m", "fixwitness", *args], cwd=cwd or self.tmp, env=env,
                              input=stdin, capture_output=True, text=True, timeout=300)

    def test_init_then_check(self):
        repo = self.repo({"etl/clean.py": GitModeTests.BEFORE, "etl/sample.csv": SAMPLE})
        write(repo / "etl/clean.py", GitModeTests.SAFE)
        r = self.run_cli("init", "etl/clean.py", "--columns", "amount", cwd=repo)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('path = "etl/clean.py"', (repo / "fixwitness.toml").read_text())
        r = self.run_cli("check", cwd=repo)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("PASS", r.stdout)
        self.assertEqual((repo / ".fixwitness" / ".gitignore").read_text(), "*\n")  # reports stay out of git add -A
        self.assertEqual(self.run_cli("check", "--dry-run", cwd=repo).returncode, 0)

    def test_command_line_paths_are_relative_to_current_folder(self):
        shutil.copytree(EXAMPLES, self.tmp / "examples")
        r = self.run_cli("check", "--config", "examples/pipeline_repair/fixwitness.toml",
                         "--after", "examples/pipeline_repair/load_payments_repair_naive.py")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("Incident resolved", r.stdout)

    def test_mcp_session(self):
        repo = self.repo({"etl/clean.py": GitModeTests.BEFORE, "etl/sample.csv": SAMPLE})
        write(repo / "etl/clean.py", GitModeTests.BEFORE.replace("eval(", "float("))
        messages = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "prove_fix", "arguments": {"path": "etl/clean.py", "columns": ["amount"]}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
             "params": {"name": "prove_fix", "arguments": {"path": "etl/clean.py", "run_command": "curl {script} {input}"}}},
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
             "params": {"name": "prove_fix", "arguments": {"path": "etl/clean.py", "dry_run": True}}},
            {"jsonrpc": "2.0", "id": 6, "method": "no/such/method"},
        ]
        r = self.run_cli("mcp", cwd=repo, stdin="\n".join(json.dumps(m) for m in messages) + "\n")
        replies = [json.loads(line) for line in r.stdout.splitlines()]
        self.assertEqual([x["id"] for x in replies], [1, 2, 3, 4, 5, 6], r.stderr)
        self.assertEqual(replies[0]["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual({t["name"] for t in replies[1]["result"]["tools"]}, {"prove_fix", "prove_change", "verify_change", "check_upgrade", "check_edit", "check_edits", "replay_proof"})
        call = replies[2]["result"]
        self.assertFalse(call["isError"], call)
        self.assertEqual(call["structuredContent"]["verdict"], "FAIL")
        self.assertTrue(call["structuredContent"]["differences"])
        self.assertTrue(Path(call["structuredContent"]["proof_path"]).is_file())
        self.assertTrue(replies[3]["result"]["isError"], "disallowed program must be refused")
        self.assertIn("mode", replies[4]["result"]["structuredContent"])
        self.assertEqual(replies[5]["error"]["code"], -32601)



class ScriptServerTest(TempDirTest):
    """Python scripts that import pandas run forked from one warm interpreter; the results must not change."""

    SAMPLE = "id,region,amount\n1,east,10\n2,west,\n3,east,7\n4,west,3\n"

    def setUp(self):
        super().setUp()
        try:
            import pandas  # noqa: F401
        except ImportError:
            self.skipTest("pandas not installed")

    def _both(self, before: str, after: str, run: str, **extra):
        write(self.tmp / "s.csv", self.SAMPLE)
        write(self.tmp / "b.py", before)
        write(self.tmp / "a.py", after)
        args = dict(before=str(self.tmp / "b.py"), after=str(self.tmp / "a.py"), sample=str(self.tmp / "s.csv"),
                    run=run, attacks=False, max_cases=30, output="csv", **extra)
        fast = self.check(**args)
        os.environ["FIXWITNESS_NO_SERVER"] = "1"
        try:
            slow = self.check(**args)
        finally:
            del os.environ["FIXWITNESS_NO_SERVER"]
        self.assertEqual([(c["id"], c["status"]) for c in fast["cases"]], [(c["id"], c["status"]) for c in slow["cases"]])
        self.assertEqual(fast["verdict"], slow["verdict"])
        return fast

    def _fast_used(self, proof):
        return any(n.startswith("fast runs:") for n in proof["notes"])

    def test_stdin_crash_and_exit_codes_match(self):
        before = """
            import sys
            import pandas as pd
            df = pd.read_csv(sys.stdin)
            print(df.groupby("region")["amount"].sum().to_csv())
        """
        after = """
            import sys
            import pandas as pd
            df = pd.read_csv(sys.stdin)
            if df["amount"].isna().all():
                sys.exit(3)
            if (df["amount"] < 0).any():
                raise ValueError("negative")
            print(df.groupby("region")["amount"].count().to_csv())
        """
        proof = self._both(before, after, "python3 {script} < {input}")
        self.assertTrue(self._fast_used(proof), proof["notes"])
        self.assertEqual(proof["verdict"], "FAIL")

    def test_output_file_and_sibling_module(self):
        write(self.tmp / "helper.py", "def total(df):\n    return df.groupby('region', as_index=False)['amount'].sum()\n")
        script = """
            import sys
            import pandas as pd
            from helper import total
            if __name__ == "__main__":
                total(pd.read_csv(sys.argv[1])).to_csv(sys.argv[2], index=False)
        """
        proof = self._both(script, script.replace("from helper import total", "from helper import total  # same"),
                           "python3 {script} {input} {output}")
        self.assertTrue(self._fast_used(proof), proof["notes"])
        self.assertEqual(proof["verdict"], "PASS", proof["reasons"])

    def test_timeout_is_enforced(self):
        before = "import sys\nimport pandas as pd\nprint(pd.read_csv(sys.argv[1]).shape[0])\n"
        after = before.replace("print(", "import time\nif len(open(sys.argv[1]).read()) > 0: time.sleep(60)\nprint(")
        t0 = time.time()
        write(self.tmp / "s.csv", self.SAMPLE)
        write(self.tmp / "b.py", before)
        write(self.tmp / "a.py", after)
        proof = self.check(before=str(self.tmp / "b.py"), after=str(self.tmp / "a.py"), sample=str(self.tmp / "s.csv"),
                           attacks=False, max_cases=10, timeout=2, output="csv")
        self.assertLess(time.time() - t0, 60)
        self.assertNotEqual(proof["verdict"], "PASS")

if __name__ == "__main__":
    unittest.main()


class AfterDialectTest(TempDirTest):
    """--after-dialect: the original and the rewrite are read in their own warehouse's SQL (a migration)."""

    def setUp(self):
        super().setUp()
        try:
            import duckdb  # noqa: F401
            import sqlglot  # noqa: F401
        except ImportError:
            self.skipTest("duckdb and sqlglot needed")

    def _check(self, after_file: str):
        ex = Path(__file__).resolve().parent.parent / "examples" / "migration_dialect"
        for f in ("tickets.csv", "sla_snowflake.sql", after_file):
            shutil.copy(ex / f, self.tmp / f)
        os.chdir(self.tmp)
        return self.check(before="sla_snowflake.sql", after=after_file, tables={"tickets": "tickets.csv"},
                          dialect="snowflake", after_dialect="databricks", max_cases=60)

    def test_kept_argument_order_is_caught(self):
        proof = self._check("sla_databricks.sql")
        self.assertEqual(proof["verdict"], "FAIL")
        self.assertEqual(proof["config"]["sql"]["after_dialect"], "databricks")

    def test_correct_rewrite_passes(self):
        proof = self._check("sla_databricks_correct.sql")
        self.assertEqual(proof["verdict"], "PASS", proof["reasons"])


class DbtUpgradeTest(TempDirTest):
    """--dbt-upgrade: one project, two package sets. The installs and dbt builds are replaced by fakes here
    (no network, no dbt); a real upgrade is exercised by hand (see the README), not by this test."""

    def setUp(self):
        super().setUp()
        try:
            import duckdb  # noqa: F401
        except ImportError:
            self.skipTest("duckdb needed")
        self.proj = self.tmp / "proj"
        write(self.proj / "dbt_project.yml", "name: demo\nprofile: demo\n")
        write(self.proj / "seeds/orders.csv", "order_id,amount\n1,10\n2,25\n3,7\n")

    def _manifest(self, out: Path, sql: str) -> Path:
        node = {"resource_type": "model", "name": "totals", "compiled_code": sql, "original_file_path": "models/totals.sql",
                "depends_on": {"nodes": ["seed.demo.orders"]}, "config": {"materialized": "view"},
                "relation_name": '"x"."main"."totals"'}
        seed = {"resource_type": "seed", "name": "orders", "original_file_path": "seeds/orders.csv",
                "package_name": "demo", "relation_name": '"x"."main"."orders"'}
        path = out / "target" / "manifest.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"metadata": {"adapter_type": "duckdb", "project_name": "demo"},
                                    "nodes": {"model.demo.totals": node, "seed.demo.orders": seed}}))
        return path

    def _run(self, new_sql: str):
        from unittest import mock
        from fixwitness.upgrade import UpgradeEnv
        envs = []
        for name, ver in (("old", "1.8.9"), ("new", "1.11.17")):
            root = self.tmp / name
            (root / "bin").mkdir(parents=True)
            # a wrapper, not a symlink: a symlink to a virtualenv's python loses the virtualenv (and its libraries)
            wrapper = root / "bin" / "python"
            wrapper.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
            wrapper.chmod(0o755)
            envs.append(UpgradeEnv([f"dbt-core=={ver}"], root, {"dbt-core": ver, "duckdb": "9.9.9"}))
        sql = {0: 'select count(*) as n, sum(amount) as total from "orders"', 1: new_sql}
        calls = []

        def fake_compile(project, out, **kw):
            i = len(calls)
            calls.append((project, kw.get("dbt_bin")))
            return self._manifest(out, sql[i])

        with mock.patch("fixwitness.upgrade.prepare", side_effect=envs), \
                mock.patch("fixwitness.dbtmode.compile_project", side_effect=fake_compile):
            os.chdir(self.tmp)
            proof = self.check(path=str(self.proj), dbt_upgrade=["dbt-core==1.8.9", "dbt-core==1.11.17"], max_cases=40)
        self.assertEqual([c[1] for c in calls], [envs[0].bin, envs[1].bin])  # each side built by its own dbt
        return proof, envs

    def test_same_numbers_pass_and_report_names_both_versions(self):
        from fixwitness.report import markdown
        proof, envs = self._run('select count(*) as n, sum(amount) as total from "orders"')
        self.assertEqual(proof["verdict"], "PASS", proof["reasons"])
        up = proof["inputs"]["dbt_upgrade"]
        self.assertEqual(up["original"]["installed"]["dbt-core"], "1.8.9")
        self.assertEqual(up["new"]["installed"]["dbt-core"], "1.11.17")
        text = markdown(proof)
        self.assertIn("dbt-core 1.8.9", text)
        self.assertIn("dbt-core 1.11.17", text)
        # each side runs with its own environment's Python
        self.assertIn(str(envs[0].python), proof["config"]["run"])
        self.assertIn(str(envs[1].python), proof["config"]["run_after"])

    def test_a_fake_difference_between_versions_fails(self):
        """A harmless injected difference (the 'new version' rounds the sum up): the mechanism must catch it.
        This is not a real dbt change."""
        proof, _ = self._run('select count(*) as n, sum(amount) + 1 as total from "orders"')
        self.assertEqual(proof["verdict"], "FAIL")
        self.assertTrue(any(d.get("column") == "total" or "total" in json.dumps(d) for d in proof["differences"]))

    def test_requirements_are_validated(self):
        from fixwitness.upgrade import UpgradeError, parse_requirements
        self.assertEqual(parse_requirements("dbt-core==1.8.9, dbt-duckdb==1.8.4"), ["dbt-core==1.8.9", "dbt-duckdb==1.8.4"])
        self.assertEqual(parse_requirements("dbt_core==1.8.9 duckdb==1.1.3"), ["dbt_core==1.8.9", "duckdb==1.1.3"])
        for bad in ("dbt-duckdb==1.8.4", "dbt-core==1.8.9,-e /tmp/x", "dbt-core @ https://example.com/x.whl"):
            with self.assertRaises(UpgradeError):
                parse_requirements(bad)

    def test_config_needs_two_sets_and_no_other_target(self):
        with self.assertRaises(ConfigError):
            load_config(None, {"dbt_upgrade": ["dbt-core==1.8.9"]}).validate()
        with self.assertRaises(ConfigError):
            load_config(None, {"dbt_upgrade": ["a", "b"], "manifest": "m.json", "base_manifest": "b.json"}).validate()

    def test_a_missing_install_is_a_plain_error(self):
        from unittest import mock
        from fixwitness.upgrade import UpgradeError
        os.chdir(self.tmp)
        with mock.patch("fixwitness.upgrade.prepare", side_effect=UpgradeError("pip could not install x")):
            with self.assertRaises(PlanError) as cm:
                self.check(path=str(self.proj), dbt_upgrade=["dbt-core==1.8.9", "dbt-core==1.11.17"])
        self.assertIn("pip could not install", str(cm.exception))

    def test_a_date_that_becomes_a_timestamp_is_a_difference(self):
        """DuckDB 2.0 date_trunc on a DATE gives a TIMESTAMP: '2024-01-01' vs '2024-01-01 00:00:00' must count."""
        proof, _ = self._run('select count(*) as n, sum(amount) as total, '
                             "timestamp '2024-01-01 00:00:00' as d from \"orders\"")
        self.assertEqual(proof["verdict"], "FAIL")

    def test_each_side_gets_its_own_python_path_with_only_fixwitness(self):
        """An installed fixwitness lives in the host's site-packages; as PYTHONPATH that would put the host's
        duckdb ahead of each environment's own and make every upgrade look identical."""
        from unittest import mock
        from fixwitness.plan import build_plan
        _, envs = self._run('select count(*) as n, sum(amount) as total from "orders"')
        with mock.patch("fixwitness.upgrade.prepare", side_effect=envs), \
                mock.patch("fixwitness.dbtmode.compile_project",
                           side_effect=lambda project, out, **kw: self._manifest(
                               out, 'select count(*) as n, sum(amount) as total from "orders"')):
            plan = build_plan(load_config(None, {"path": str(self.proj), "max_cases": 40,
                                                 "dbt_upgrade": ["dbt-core==1.8.9", "dbt-core==1.11.17"]}))
            for inv in (plan.invocation, plan.after_invocation):
                folder = Path(inv.env["PYTHONPATH"])
                self.assertEqual([p.name for p in folder.iterdir()], ["fixwitness"])
            self.assertEqual(plan.sql["engine"], "duckdb")

    def test_no_host_duckdb_is_a_clear_message(self):
        from unittest import mock
        os.chdir(self.tmp)
        with mock.patch("fixwitness.sql.have_duckdb", return_value=False):
            with self.assertRaises(PlanError) as cm:
                self.check(path=str(self.proj), dbt_upgrade=["dbt-core==1.8.9", "dbt-core==1.11.17"])
        self.assertIn("pip install duckdb", str(cm.exception))
