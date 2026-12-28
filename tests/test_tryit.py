import json
import subprocess

from fixwitness import tryit
from fixwitness.equiv.values import canon


def _git(root, *args):
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com", *args], check=True,
                   capture_output=True)


def _repo(tmp_path, files):
    _git(tmp_path, "init", "-q")
    for i, commit in enumerate(files):
        for name, text in commit.items():
            path = tmp_path / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        _git(tmp_path, "add", "-A")
        _git(tmp_path, "commit", "-qm", f"c{i}")
    return tmp_path


def test_candidates_skip_tests_and_group_dbt_models(tmp_path):
    root = _repo(tmp_path, [
        {"p/dbt_project.yml": "name: p\n", "p/models/a.sql": "select 1\n", "p/models/b.sql": "select 1\n",
         "q.sql": "select 1\n", "tests/t.sql": "select 1\n", "tool.py": "print(1)\n"},
        {"p/models/a.sql": "select 2\n", "p/models/b.sql": "select 2\n", "q.sql": "select 2\n",
         "tests/t.sql": "select 2\n", "tool.py": "print(2)\n"},
    ])
    got = [(c["kind"], c["path"]) for c in tryit.candidates(root)]
    assert got == [("dbt", "p"), ("sql", "q.sql")]


def test_dependencies_and_what_may_be_installed(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "mylib"\ndependencies = ["pandas>=2"]\n[project.optional-dependencies]\nx = ["pyyaml"]\n')
    assert tryit.declared_dependencies(tmp_path) == ["pandas>=2"]
    ask = lambda module: tryit.missing_requirement(tmp_path, f"No module named '{module}'")
    assert ask("yaml") == "pyyaml"
    assert ask("mylib._core") == "mylib"
    assert ask("pyspark") == "pyspark"
    assert ask("some_unknown_package") is None


def test_dbt_profile_needing_unset_variables_is_replaced(tmp_path):
    (tmp_path / "dbt_project.yml").write_text("name: p\nprofile: shop\n")
    (tmp_path / "profiles.yml").write_text("shop:\n  outputs:\n    dev:\n      type: snowflake\n"
                                           "      account: \"{{ env_var('NOT_SET_HERE') }}\"\n")
    env = {}
    requirements, _ = tryit.dbt_setup(tmp_path, env, tmp_path / "scratch")
    assert requirements == ["dbt-core", "dbt-duckdb"]
    assert env["DBT_PROFILES_DIR"] == str(tmp_path / "scratch")


def test_a_same_that_ran_nothing_is_not_an_answer():
    assert tryit.read_result("sql", {"status": "SAME", "reason": "only comments"})["status"] == "VACUOUS"
    assert tryit.read_result("dbt", {"answer": "same", "models": []})["status"] == "VACUOUS"
    assert tryit.read_result("sql", {"status": "SAME", "inputs": 5})["status"] == "SAME"
    assert tryit.read_result("python", {"status": "SAME", "functions": {"f": "SAME"}})["status"] == "SAME"


def test_first_answer_is_found_behind_an_empty_change(tmp_path, capsys):
    pytest = __import__("pytest")
    pytest.importorskip("duckdb")
    pytest.importorskip("sqlglot")
    schema = "create table orders (id integer, amount integer);\n"
    root = _repo(tmp_path, [
        {"schema.sql": schema, "n.sql": "select count(*) as n from orders\n"},
        {"n.sql": "select count(amount) as n from orders\n"},
        {"n.sql": "-- rows with an amount\nselect count(amount) as n from orders\n"},
    ])
    assert tryit.run(str(root), budget=200) == 1
    out = capsys.readouterr().out
    assert "DIFFERENT" in out and "nothing that changes results" in out
    assert not (root / ".fixwitness").exists()


def test_no_answer_says_why_and_what_to_do(tmp_path, capsys):
    root = _repo(tmp_path, [{"a.sql": "select {{ x }}\n"}, {"a.sql": "select {{ y }}\n"}])
    assert tryit.run(str(root), budget=100) == 2
    out = capsys.readouterr().out
    assert "NO ANSWER" in out and "This is not a pass" in out and "To fix:" in out


def test_numpy_scalars_compare_by_value():
    np = __import__("pytest").importorskip("numpy")
    assert canon(np.False_) == canon(False)
    assert canon(np.int64(3)) == canon(3)
    assert canon(np.bool_(True)) != canon(False)


def test_attributes_set_in_another_order_are_the_same_object():
    from fixwitness.equiv.values import describe

    class Model:
        def __init__(self, first, **values):
            for name in sorted(values, reverse=first):
                setattr(self, name, values[name])

    a, b = Model(False, x=1, y=2), Model(True, x=1, y=2)
    assert canon(a) == canon(b) and describe(a) == describe(b)
    assert describe(a) != describe(Model(False, x=1, y=3))


def test_rounding_in_the_last_digits_is_named_as_such():
    old = {"columns": ["__variant", "__row"], "rows": [[0, "(1, -98.88272815178692)"]]}
    new = {"columns": ["__variant", "__row"], "rows": [[0, "(1, -98.88272815178675)"]]}
    a, b = tryit.differing_rows(old, new)
    assert (a, b) == ("(1, -98.88272815178692)", "(1, -98.88272815178675)")
    assert tryit.only_rounding(a, b)
    assert not tryit.only_rounding("(1, 2.0)", "(2, 2.0)")
    assert not tryit.only_rounding("(1.5,)", "(1.6,)")


def test_setup_py_extras_are_optional(tmp_path):
    (tmp_path / "setup.py").write_text("from setuptools import setup\nDEPS = ['numpy']\n"
                                       "setup(install_requires=DEPS, extras_require={'doc': ['jinja2==2.10']})\n")
    assert tryit.declared_dependencies(tmp_path) == ["numpy"]
    assert "jinja2==2.10" in tryit.declared_dependencies(tmp_path, optional=True)


def test_inputs_come_from_the_projects_tests_when_they_cannot_be_generated(tmp_path, capsys):
    __import__("pytest").importorskip("duckdb")
    code = ("class Money:\n    def __init__(self, amount, rate):\n        self.amount, self.rate = amount, rate\n\n"
            "    def total(self):\n        return self.amount * self.rate\n")
    test = "from money import Money\n\n\ndef test_total():\n    assert Money(2, 3).total()\n"
    root = _repo(tmp_path, [{"money.py": code + "# select a from b\n", "tests/test_money.py": test},
                            {"money.py": code.replace("*", "+") + "# select a from b\n"}])
    assert tryit.run(str(root), budget=200) == 1
    assert "inputs taken from your project's tests" in capsys.readouterr().out


def test_a_failed_install_is_tried_again_on_the_next_run(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    monkeypatch.setenv("PIP_NO_INDEX", "1")
    deadline = tryit.time.monotonic() + 120
    python, failed = tryit.environment(["no-such-package-xyz"], deadline, lambda line: None)
    assert failed == ["no-such-package-xyz"] and not list(tmp_path.rglob("done.json"))
