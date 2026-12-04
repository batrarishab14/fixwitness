"""What the runner isolates, and nothing more: memory limit, environment allowlist, work directory."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from fixwitness.runner import Invocation, Side, run_side

TEMPLATE = f"{sys.executable} {{script}} {{input}}"
SECRETS = {"AWS_ACCESS_KEY_ID": "AKIAFAKE", "GITHUB_TOKEN": "ghp_fake", "SNOWFLAKE_PASSWORD": "sf_fake",
           "DATABRICKS_TOKEN": "dapi_fake", "OPENAI_API_KEY": "sk-fake"}


def _run(script_text, case_dir, **kw):
    script = Path(case_dir) / "script.py"
    script.write_text(script_text)
    inv = Invocation(template=TEMPLATE, allow_any=True, **kw)
    return run_side(inv, Side("original", None, script), Path(case_dir) / "case", b"a\n1\n")


class EnvironmentAllowlist(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old = {k: os.environ.get(k) for k in SECRETS}
        os.environ.update(SECRETS)
        self.addCleanup(self._restore)

    def _restore(self):
        for k, v in self.old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_secrets_do_not_reach_the_script_unless_named(self):
        r = _run("import os,json;print(json.dumps(dict(os.environ)))", self.tmp.name)
        env = json.loads(r.stdout)
        for name in SECRETS:
            self.assertNotIn(name, env)
        self.assertEqual(sorted(env), sorted(k for k in env if k in {
            "PATH", "HOME", "TMPDIR", "LANG", "LC_ALL", "PYTHONDONTWRITEBYTECODE", "PYTHONHASHSEED", "TZ"}
            | {"LC_CTYPE"}), "only allowlisted variables (python may add LC_CTYPE)")

    def test_named_variable_is_passed_others_still_not(self):
        r = _run("import os,json;print(json.dumps(dict(os.environ)))", self.tmp.name, pass_env=["OPENAI_API_KEY"])
        env = json.loads(r.stdout)
        self.assertEqual(env["OPENAI_API_KEY"], "sk-fake")
        for name in set(SECRETS) - {"OPENAI_API_KEY"}:
            self.assertNotIn(name, env)


class WorkDirectory(unittest.TestCase):
    def test_home_tmpdir_cwd_are_the_case_directory_and_repo_is_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path.cwd()
            before = set(os.listdir(repo))
            r = _run("import os,json;open('stray.txt','w').write('x');"
                     "print(json.dumps([os.environ['HOME'],os.environ['TMPDIR'],os.getcwd()]))", tmp)
            home, tmpdir, cwd = json.loads(r.stdout)
            work = str((Path(tmp) / "case" / "w").resolve())
            self.assertEqual({os.path.realpath(home), os.path.realpath(tmpdir), os.path.realpath(cwd)}, {work})
            self.assertTrue((Path(work) / "stray.txt").exists())
            self.assertEqual(set(os.listdir(repo)), before)
            self.assertFalse((repo / "stray.txt").exists())


@unittest.skipIf(sys.platform == "win32", "memory limit is Linux and macOS only")
class MemoryLimit(unittest.TestCase):
    ALLOC = "x = bytearray(600*1024*1024); print('allocated')"

    def test_script_over_the_limit_fails_with_a_clear_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = _run(self.ALLOC, tmp, max_memory_mb=300)
            self.assertNotEqual(r.exit_code, 0)
            self.assertIn(b"MemoryError", r.stderr)
            self.assertIn("ran out of memory under the 300 MB limit", r.error or "")

    def test_same_script_passes_without_a_limit_and_under_a_big_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            for kw in ({}, {"max_memory_mb": 4000}):
                r = _run(self.ALLOC, tmp, **kw)
                self.assertEqual((r.exit_code, r.error), (0, None), kw)

    def test_default_is_off(self):
        self.assertEqual(Invocation(template="x").max_memory_mb, 0)

    def test_limit_does_not_leak_into_the_parent(self):
        import resource
        soft = resource.getrlimit(resource.RLIMIT_AS)[0]
        with tempfile.TemporaryDirectory() as tmp:
            _run("print(1)", tmp, max_memory_mb=300)
        self.assertEqual(resource.getrlimit(resource.RLIMIT_AS)[0], soft)

    def test_config_and_cli_option(self):
        from fixwitness.config import ConfigError, load_config
        self.assertEqual(load_config(None, {"max_memory_mb": 512}).max_memory_mb, 512)
        # loading a config does not change what later checks in the same process use
        self.assertEqual(Invocation(template="x").max_memory_mb, 0)
        with self.assertRaises(ConfigError):
            load_config(None, {"max_memory_mb": -1})
        from fixwitness.cli import build_parser
        self.assertEqual(build_parser().parse_args(["check", "--max-memory-mb", "256"]).max_memory_mb, 256)

    def test_limit_reaches_the_runs_and_the_replay(self):
        from fixwitness.config import load_config
        from fixwitness.core import run_check
        from fixwitness import runner
        seen = []
        real = runner.run_side

        def spy(inv, *a, **kw):
            seen.append(inv.max_memory_mb)
            return real(inv, *a, **kw)

        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            (t / "s.py").write_text("import sys\nopen(sys.argv[2], 'w').write(open(sys.argv[1]).read())\n")
            (t / "d.csv").write_text("a\n1\n2\n")
            cfg = load_config(None, {"before": str(t / "s.py"), "after": str(t / "s.py"), "sample": str(t / "d.csv"),
                                     "max_memory_mb": 2048, "max_cases": 10})
            runner.run_side = spy
            try:
                import fixwitness.core as core_mod
                saved = getattr(core_mod, "run_side", None)
                if saved is not None:
                    core_mod.run_side = spy
                proof = run_check(cfg)
            finally:
                runner.run_side = real
                if saved is not None:
                    core_mod.run_side = saved
        self.assertEqual(proof["replay"]["settings"]["max_memory_mb"], 2048)
        self.assertTrue(seen and set(seen) == {2048}, seen)


if __name__ == "__main__":
    unittest.main()
