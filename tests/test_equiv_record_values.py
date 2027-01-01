"""Plain-value inputs that reach the code: records with differing keys, text the code names, unreached lines."""
import textwrap

from fixwitness.equiv import values


def run(tmp_path, old: str, new: str, kinds: list) -> dict:
    sides = []
    for side, source in (("before", old), ("after", new)):
        file = tmp_path / f"{side}.py"   # the changed lines are read from the file
        file.write_text(textwrap.dedent(source), encoding="utf-8")
        scope: dict = {}
        exec(compile(file.read_text(encoding="utf-8"), str(file), "exec"), scope)
        sides.append(scope["f"])
    return values.compare(*sides, kinds, 0)


def test_records_with_differing_keys_are_tried(tmp_path):
    old = "def f(rows):\n    return [{k: r.get(k) for k in rows[0]} for r in rows]\n"
    new = "def f(rows):\n    return [{k: r.get(k) for r2 in rows for k in r2} for r in rows]\n"
    assert run(tmp_path, old, new, [("list",)])["verdict"] == "FAIL"


def test_text_the_code_looks_for_is_tried(tmp_path):
    old = 'def f(cmd):\n    return cmd.split()[1] if cmd.split()[:1] == ["cargo"] and len(cmd.split()) > 1 else None\n'
    new = 'TOOL = "cargo"\n\ndef f(cmd):\n    parts = cmd.split()\n    return parts[-1] if parts[:1] == [TOOL] and len(parts) > 1 else None\n'
    same = 'TOOL = "cargo"\n\ndef f(cmd):\n    parts = cmd.split()\n    return parts[1] if parts[:1] == [TOOL] and len(parts) > 1 else None\n'
    assert run(tmp_path, old, same, [("str",)])["verdict"] == "PASS"
    assert run(tmp_path, old.replace("[1] if", "[0] if"), new, [("str",)])["verdict"] == "FAIL"


def test_a_changed_line_that_never_ran_is_not_same(tmp_path):
    old = "def f(x):\n    y = len(x)\n    if x == chr(10**6):\n        return 1\n    return y\n"
    new = "def f(x):\n    y = len(x) + 0\n    if x == chr(10**6):\n        return 2\n    return y\n"
    result = run(tmp_path, old, new, [("str",)])
    assert result["verdict"] == "INCONCLUSIVE" and "never ran" in result["reason"], result
