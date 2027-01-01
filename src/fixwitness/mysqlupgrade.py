"""`fixwitness upgrade mysql`: the same script on an old and a new MySQL server, on the same generated rows.

Two throwaway servers are started, both get the tables in `--schema` with one character set and collation (an upgrade
keeps the collation of existing tables), each keeps its own default sql_mode, and every input is loaded on both.
A difference is reported only when each server repeats its own answer and the old one does not depend on the order
the rows were stored in. "Same" needs enough inputs on which the old output varied; anything less is no verdict.
"""
from __future__ import annotations

import datetime as dt
import itertools
import json
import re
import time
import warnings

from fixwitness import engineverify as ev
from fixwitness import serverdb
from fixwitness import upgradehints, upgradevalues

CHARSET, COLLATION = "utf8mb4", "utf8mb4_general_ci"
CLOCK = 1735689600                   # both servers see the same NOW()
_UNREPEATABLE = re.compile(r"(?i)\b(rand|uuid|uuid_short|sysdate)\s*\(")
_INFRASTRUCTURE = re.compile(r"^\(?(20\d\d\d?|1205|3024)\b|timed out|Lost connection|gone away|statement timeout|"
                             r"server closed the connection", re.I)
_WIDTH = re.compile(r"\b(tinyint|smallint|mediumint|int|bigint)\(\d+\)")
_PLAIN = ("a", "b", "A", " a", "1", "")          # the shared generator's filler strings
_WIDE = ("é", "Zoë", "ß", "日本", "ñu")            # characters that are longer than one byte
_RANGE = {"tinyint": 127, "smallint": 32767, "mediumint": 8388607, "int": 2147483647, "bigint": 2 ** 62}


class MySqlSide(serverdb.MySql):
    """MySql with the character set, collation and clock pinned, and integer display widths dropped."""

    def connect(self):
        con = super().connect()
        cur = con.cursor()
        cur.execute(f"SET NAMES {CHARSET} COLLATE {COLLATION}")
        cur.execute(f"SET timestamp = {CLOCK}")
        return con

    def create_space(self):
        con = serverdb.MySql.connect(self)
        con.cursor().execute(f"CREATE DATABASE {self.space} CHARACTER SET {CHARSET} COLLATE {COLLATION}")
        con.close()
        self.database = self.space

    def columns(self, cur, table):
        return [(n, _WIDTH.sub(r"\1", t), null, size) for n, t, null, size in super().columns(cur, table)]


class Runner(ev.Runner):
    """Results as the server prints them, not rounded."""

    def _rows(self, rows) -> list:
        out = [tuple(ev.printed(v) for v in r) for r in rows]
        return out if self.ordered else sorted(out)


class Values(ev.Values):
    """Also respects the column types MySQL enforces: signed ranges, UNSIGNED, ENUM, SET and JSON."""

    def __init__(self, old, new, dialect, seed):
        super().__init__(old, new, dialect, seed)
        self.script = old

    def make(self, column, kind, nullable, length):
        base = kind.split("(")[0].split()[0]
        if base in upgradevalues.GEOMETRY:
            if nullable and self.rnd.random() < (0.02 if self.dense else self.nulls):
                return None
            return upgradevalues.geometry(base, self.script, "mysql", self.rnd.randrange(12))
        if upgradevalues.parsed_as_geometry(self.script, column) and ("char" in base or "text" in base):
            texts = upgradevalues.well_known_texts(self.script)
            return self.rnd.choice(texts[::2])           # points, which every geometry function takes
        if base in ("enum", "set", "json"):
            if nullable and self.rnd.random() < (0.02 if self.dense else self.nulls):
                return None
            if base == "json":
                return self.rnd.choice(['{"a": 1}', '{"a": "b"}', "[1, 2]", "[]", "{}"])
            return self.rnd.choice(re.findall(r"'((?:[^']|'')*)'", kind)).replace("''", "'")
        unsigned = " unsigned" in kind
        value = super().make(column, kind.replace(" unsigned", "").replace(" zerofill", ""), nullable, length)
        if isinstance(value, str) and value in _PLAIN and self.rnd.random() < 0.3:
            value = self.rnd.choice(_WIDE)[: length if length and length > 0 else None]
        if isinstance(value, (int, float)):
            top = _RANGE.get(base)
            if top is not None:
                value = max(min(value, top), -top)
            if unsigned:
                value = abs(value)
        return value


def unique_keys(runner: ev.Runner) -> dict[str, list[list[int]]]:
    """{table: column positions of each primary or unique key}."""
    con = runner.engine.connect()
    cur = con.cursor()
    keys: dict[str, list[list[int]]] = {}
    for table, cols in runner.tables.items():
        cur.execute("SELECT index_name, column_name FROM information_schema.statistics WHERE table_schema = database() "
                    "AND table_name = %s AND non_unique = 0 ORDER BY index_name, seq_in_index", (table,))
        found: dict[str, list[int]] = {}
        names = [c[0] for c in cols]
        for index, column in cur.fetchall():
            found.setdefault(index, []).append(names.index(column))
        keys[table] = list(found.values())
    con.close()
    return keys


def respect_keys(data: dict, keys: dict, tables: dict, renumber: bool = True) -> dict:
    """Rows a primary or unique key would accept: a one-column integer key counts up, other repeats are dropped."""
    out = {}
    for table, rows in data.items():
        rows = [list(r) for r in rows]
        for key in keys.get(table, []):
            if renumber and len(key) == 1 and tables[table][key[0]][1].split()[0] in _RANGE:
                for n, row in enumerate(rows):
                    row[key[0]] = n + 1
                continue
            seen, kept = set(), []
            for row in rows:
                part = tuple(v.lower().rstrip() if isinstance(v, str) else v for v in (row[i] for i in key))
                if None in part or part not in seen:
                    seen.add(part)
                    kept.append(row)
            rows = kept
        out[table] = [tuple(r) for r in rows]
    return out


def order_shape(script: str) -> tuple[list[str] | None, bool]:
    """(names of the ORDER BY output columns of the last query, or None without ORDER BY; whether it groups)."""
    import sqlglot
    from sqlglot import exp
    try:
        tree = [t for t in sqlglot.parse(script, read="mysql") if isinstance(t, exp.Query)][-1]
    except Exception:
        bare = ev._NOISE.sub(" ", script).lower()
        return ([] if re.search(r"\border\s+by\b", bare) else None), bool(re.search(r"\bgroup\s+by\b", bare))
    order = tree.args.get("order")
    names = None
    if order is not None:
        names = [o.this.name.lower() for o in order.expressions if isinstance(o.this, exp.Column)]
    return names, any(s.args.get("group") for s in tree.find_all(exp.Select))


def _unordered(result: tuple):
    if result[0] != "ok":
        return result[0]
    return [(label, [c[0] for c in cols], sorted(rows)) for label, cols, rows in result[1]]


_CATALOG = re.compile(r"(?i)\b(information_schema|performance_schema)\b")


def _same_database(result: tuple, name: str) -> tuple:
    """Each server's throwaway database has its own name, which a catalog query can return."""
    if result[0] != "ok":
        return result
    return "ok", [(label, cols, [tuple(c.replace(name, "db") for c in row) for row in rows])
                  for label, cols, rows in result[1]]


def order_probe(script: str, dialect: str) -> tuple[str, int] | None:
    """(the script with the ORDER BY expressions of its last query also selected, how many were added), for an order
    that the selected columns do not show. None when they show it, or when it cannot be added."""
    import sqlglot
    from sqlglot import exp
    try:
        trees = sqlglot.parse(script, read=dialect)
        tree = trees[-1]
        order = tree.args.get("order") if isinstance(tree, exp.Select) else None
        if order is None or tree.args.get("distinct"):
            return None
        shown = {s.alias_or_name.lower() for s in tree.expressions}
        keys = [o.this for o in order.expressions]
        if all(isinstance(k, exp.Column) and k.name.lower() in shown for k in keys):
            return None
        added = []
        for i, key in enumerate(keys):
            if isinstance(key, exp.Literal) and not key.is_string:
                key = tree.expressions[int(key.this) - 1].unalias()
            added.append(exp.alias_(key.copy(), f"fixwitness_key_{i}"))
        probe = tree.copy()
        probe.set("expressions", probe.expressions + added)
        statements = [t.sql(dialect=dialect) for t in trees[:-1]] + [probe.sql(dialect=dialect)]
        return ";\n".join(statements) + ";", len(added)
    except Exception:
        return None


def _rounded(result: tuple):
    """The rows with long numbers cut to 12 digits."""
    def cut(c):
        if not re.fullmatch(r"-?\d+\.\d+(e[+-]?\d+)?", c):
            return c
        return f"{float(c):.12g}"

    if result[0] != "ok":
        return result
    return [(label, [c[0] for c in cols], [tuple(cut(c) for c in r) for r in rows]) for label, cols, rows in result[1]]


def _order_keys(result: tuple, names: list[str]):
    """The sequence of ORDER BY values, which a change in the order of ties leaves alone."""
    out = []
    for _, cols, rows in result[1]:
        at = [i for name in names for i, c in enumerate(cols) if c[0] == name]
        out.append([tuple(r[i] for i in at) for r in rows])
    return out


class _Stop(Exception):
    def __init__(self, status: str, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


class Flavor:
    """What compare() needs to know about one kind of server."""

    name = "MySQL"
    dialect = "mysql"
    caveat = ("This does not show the upgrade is safe: in tests on known breaking changes, this check missed as many "
              "as 6 in 10")
    pool = staticmethod(upgradevalues.pool)
    ties = True                     # the default collation makes values that differ in case or accent equal

    def split(self, script: str) -> list[str]:
        return ev.split_script(script, self.dialect)

    def agreed(self, old: ev.Runner, new: ev.Runner, data: dict) -> dict:
        """The rows both servers accept. An old version may take a row that the new one's constraints refuse, and
        comparing different rows would prove nothing."""
        if not old.constrained:
            return data
        first, second = old.load(data), new.load(data)
        return {t: [r for r in rows if r in second[t]] for t, rows in first.items()}

    def create(self, runner: ev.Runner, schema_text: str, script: str, version: str) -> None:
        runner.constrained = bool(re.search(r"(?i)\breferences\b|\bcheck\s*\(", ev._NOISE.sub(" ", schema_text)))
        runner.create(ev.split_script(schema_text, self.dialect), ev._creates(script))
        if runner.failed:
            raise _Stop("NEEDS_SCHEMA",
                        f"a table in --schema cannot be created on {self.name} {version}: {runner.failed[0]}")

    def keys(self, runner: ev.Runner) -> dict:
        return unique_keys(runner)

    def order_shape(self, script: str) -> tuple[list[str] | None, bool]:
        return order_shape(script)

    def version(self, runner) -> tuple[int, ...]:
        con = runner.engine.connect()
        cur = con.cursor()
        cur.execute("SELECT VERSION()")
        found = upgradehints.version_tuple(str(cur.fetchone()[0]))
        con.close()
        return found

    def datasets(self, tables, values, count):
        return ev.datasets(tables, values, count)

    def values(self, script: str, seed: int, runner: ev.Runner) -> ev.Values:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", FutureWarning)    # a script's REGEXP literal is tried as a Python pattern
            return Values(script, script, self.dialect, seed)

    def steady(self, runners: tuple, pair, data: dict, result: tuple) -> bool:
        """Whether the two answers hold up under another way of running the same statement."""
        return True

    def repro(self, runner: ev.Runner, data: dict, script: str, schema_text: str, before: str, after: str) -> str:
        return _repro(runner, data, script, before, after)


def compare(old: ev.Runner, new: ev.Runner, script: str, schema_text: str, before: str, after: str,
            max_inputs: int = 40, seed: int = 1337, budget_s: int = 900, flavor: Flavor | None = None) -> dict:
    """The verdict for one script. `old` and `new` are ordered Runners on the two servers."""
    flavor = flavor or Flavor()
    name = flavor.name
    deadline = time.monotonic() + budget_s
    pieces = flavor.split(script)
    for runner, version in ((old, before), (new, after)):
        flavor.create(runner, schema_text, script, version)
        runner.read_tables(script)
    # a query on the catalog names no table, yet what it returns comes from the tables --schema creates
    catalog = not old.tables and bool(_CATALOG.search(ev._NOISE.sub(" ", script)))
    if catalog:
        for runner in (old, new):
            runner.read_tables(schema_text)
    if not old.tables or set(old.tables) != set(new.tables):
        raise _Stop("NEEDS_SCHEMA", "--schema does not define the tables the script reads, on both versions")
    tables = old.tables
    keys = flavor.keys(old)
    ordered_by, grouped = flavor.order_shape(script)
    values = flavor.values(script, seed, old)

    def once(runner, data):
        result = runner.run(pieces, data)
        if result[0] == "err" and _INFRASTRUCTURE.search(result[1]):
            raise _Stop("UNSURE", f"a server did not answer: {result[1]}")
        return _same_database(result, runner.engine.space) if catalog else result

    def pair(data):
        return once(old, data), once(new, data)

    probe = order_probe(script, flavor.dialect)

    def untied(data):
        """True when no two rows of the answer share their ORDER BY values, so their order is the query's own."""
        for runner in (old, new):
            result = runner.run(flavor.split(probe[0]), data)
            if result[0] != "ok" or not result[1]:
                return False
            keys_of = [tuple(c.lower().rstrip() for c in row[-probe[1]:]) for row in result[1][-1][2]]
            if len(set(keys_of)) != len(keys_of):
                return False
        return True

    def kind(a, b, data):
        """None, "values" or "order"."""
        if _unordered(a) != _unordered(b):
            return "values"
        if a[0] != "ok" or ev._values_only(a) == ev._values_only(b):
            return None
        if probe:
            return "order" if untied(data) else None
        if ordered_by is not None:
            return "order" if ordered_by and _order_keys(a, ordered_by) != _order_keys(b, ordered_by) else None
        return "order" if grouped else None

    def stable(data, a, b, found):
        """The difference is still there on a second run, with the rows reversed and under other query plans."""
        back = {t: r[::-1] for t, r in data.items()}
        again, reverse = pair(data), pair(back)[0]
        survives = _unordered(reverse) == _unordered(a) if found == "values" else kind(a, reverse, data) is None
        return again == (a, b) and survives and flavor.steady((old, new), pair, data, (a, b))

    def report(label, data, a, b, found, total, note="", renumber=True):
        def differs(d):
            d = respect_keys(d, keys, tables, renumber)
            x, y = pair(d)
            return "load" not in (x[0], y[0]) and x[0] == a[0] and y[0] == b[0] and kind(x, y, d) == found

        small = respect_keys(ev._shrink(differs, data), keys, tables, renumber)
        x, y = pair(small)
        if kind(x, y, small) != found:
            small, (x, y) = data, (a, b)
        if a[0] == "err":
            detail = f"the script fails on {name} {before} and runs on {after}: {a[1]}"
        elif b[0] == "err":
            detail = f"the script fails on {name} {after}: {b[1]}"
        elif found == "order":
            detail = f"{name} {after} returns the same rows in a different order"
            if grouped and ordered_by is None:
                detail += " (GROUP BY without ORDER BY no longer sorts)"
        else:
            detail = f"{name} {after} returns different rows"
            if _rounded(x) == _rounded(y):
                detail += " (only the printed digits of a number differ)"
        if note:
            detail += f" ({note})"
        shown = {t: (", ".join(c[0] for c in tables[t]) + "\n" +
                     ("\n".join(", ".join(ev.cell(v) for v in r) for r in small[t][:12]) or "(no rows)"))
                 for t in small}
        return ev._result("different", "FAIL_DIVERGENCE", detail, inputs_run=total,
                          counterexample={"label": label, "tables": shown, "old_result": _show(x),
                                          "new_result": _show(y)},
                          repro_sql=flavor.repro(old, small, script, schema_text, before, after))

    ran_ok, total, seen, failures, load_error, unstable = 0, 0, set(), {}, "", 0
    bases: dict = {}                    # inputs that gave output, a small and a larger one, to put listed values in
    for label, raw in flavor.datasets(tables, values, max_inputs):
        if time.monotonic() > deadline:
            break
        data = flavor.agreed(old, new, respect_keys(raw, keys, tables))
        a, b = pair(data)
        if "load" in (a[0], b[0]):
            if a[0] != b[0]:
                raise _Stop("UNSURE", f"the same rows load on one version only: {(a if a[0] == 'load' else b)[1]}")
            load_error = a[1]
            continue
        total += 1
        if a[0] == "err" and b[0] == "err":
            failures[a[1]] = failures.get(a[1], 0) + 1
            if total >= 6 and not ran_ok:
                break
            continue
        found = kind(a, b, data)
        if found:
            if not stable(data, a, b, found):
                unstable += 1
                continue
            return report(label, data, a, b, found, total)
        if a[0] == "ok":
            ran_ok += 1
            seen.add(repr(_unordered(a)))
            sizes = sorted(len(r) for r in data.values())
            if sizes and sizes[0] and any(rows for _, _, rows in a[1]):
                size = "small" if sizes[-1] <= 5 else "large"
                bases.setdefault(size, data)

    if not bases:                       # nothing gave output: listed values may be what makes the script reach a row
        bases = {n: respect_keys(d, keys, tables)
                 for n, (_, d) in enumerate(ev.datasets(tables, values, 12)[-2:])}
    touched = upgradehints.touched(upgradehints.load(flavor.dialect), script, tables, keys,
                                   flavor.version(old), flavor.version(new))
    tried = 0
    rows = list(bases.values())
    built = itertools.chain(upgradehints.segments(script, tables, rows), upgradehints.small_powers(script, tables, rows),
                            upgradehints.hashes(script, tables, rows),
                            upgradehints.fractions(script, tables, keys, rows),
                            upgradehints.column_patterns(script, tables, rows))
    extra = ((None, note, data) for note, data in built)
    edges = ((None, note, data) for note, data in
             upgradevalues.derived(script, tables, keys, rows, flavor.dialect, flavor.pool))
    retry: list = []                    # a group of values a server refused, one row at a time

    def each(items):
        for item in items:
            yield item
            while retry:
                yield retry.pop(0)

    for change, note, raw in each(itertools.chain(extra, upgradehints.inputs(touched, tables, list(bases.values())),
                                                  edges)):
        if time.monotonic() > deadline:
            break
        data = flavor.agreed(old, new, respect_keys(raw, keys, tables, renumber=False))
        held = _held(old, data)
        edge = note.startswith("edge values")
        if held is None or held != _held(new, data):    # both servers must hold the same rows, or nothing is compared
            if edge:
                retry += _singles(note, raw, bases)
            continue
        a, b = pair(data)
        if "load" in (a[0], b[0]) or (a[0] == "err" and b[0] == "err"):
            continue
        tried += 1
        found = kind(a, b, data)
        if edge and found == "order":
            found = None                # unusual text sorts differently with each server image's collation library
        if (found and edge and flavor.ties and a[0] == b[0] == "ok"
                and upgradevalues.folded(a[1]) == upgradevalues.folded(b[1])):
            found = None                # which of two equal values is shown is not a change
        if a[0] == "ok":                # listed values count as reaching the script, as random rows do
            ran_ok += 1
            seen.add(repr(_unordered(a)))
        if found and stable(data, a, b, found):
            label = f"{change.id}: {change.what}" if change else ""
            return report(label, data, a, b, found, total + tried, note, renumber=False)

    changes = upgradehints.listed(touched)
    total += tried
    why = None
    if not ran_ok:
        reason = max(failures, key=failures.get) if failures else load_error or "no input could be loaded"
        why = f"the script ran on neither version: {reason}"
    elif unstable:
        why = "a difference appeared that depends on the order rows are stored in, so it proves nothing"
    elif not catalog and (ran_ok < ev.MIN_BOTH_OK or len(seen) < ev.MIN_DISTINCT):   # rows do not change the catalog
        why = (f"the generated rows did not reach enough of the script ({ran_ok} runs, {len(seen)} "
               "different outputs)")
    if why:
        return ev._result("unverified", "UNSURE", why, changes=changes)
    # never a success: the rows that break may not have been generated, so a caller must not read this as safe
    return ev._result("unverified", "UNSURE", f"could not confirm: no difference between {name} {before} and {after} on "
                      f"{total} generated inputs. {flavor.caveat}", inputs_run=total, changes=changes)


def _parsed(cell):
    if isinstance(cell, str) and cell[:1] in "'{[":
        try:
            return json.loads(cell.strip("'"))
        except ValueError:
            pass
    return cell


def _singles(note: str, data: dict, bases: dict) -> list:
    """The rows of a refused group, each alone, in the table whose rows were built."""
    changed = [t for t, rows in data.items() if all(rows != base.get(t) for base in bases.values())]
    if len(changed) != 1 or len(data[changed[0]]) < 2:
        return []
    return [(None, note, {**data, changed[0]: [row]}) for row in data[changed[0]]]


def _held(runner: ev.Runner, data: dict):
    """The rows the server holds after loading `data`, or None when it refuses them."""
    try:
        runner.load(data)
        con = runner.engine.connect()
        cur = con.cursor()
        # types are spelled per version, and so is a whole number in a JSON document (10 or 10.0)
        rows = {t: [[_parsed(cell) for cell in row] for row in runner._snapshot(cur, t)[1]] for t in runner.tables}
        con.close()
    except Exception:
        return None
    return rows


def _show(result: tuple) -> str:
    if result[0] == "err":
        return "error: " + result[1]
    return "\n".join(f"{', '.join(c[0] for c in cols)}\n" + ("\n".join(", ".join(r) for r in rows[:12]) or "(no rows)")
                     for _, cols, rows in result[1])


def _repro(runner: ev.Runner, data: dict, script: str, before: str, after: str) -> str:
    lines = [f"-- fixwitness: run on an empty database of MySQL {before} and of {after}",
             f"SET NAMES {CHARSET} COLLATE {COLLATION};", f"SET timestamp = {CLOCK};"]
    for table, cols in runner.tables.items():
        defs = ", ".join(f"`{c}` {k}{'' if null else ' NOT NULL'}" for c, k, null, _ in cols)
        lines.append(f"CREATE TABLE `{table}` ({defs}) CHARACTER SET {CHARSET} COLLATE {COLLATION};")
        for row in data.get(table, []):
            lines.append(f"INSERT INTO `{table}` VALUES ({', '.join(_literal(v) for v in row)});")
    return "\n".join(lines + ["", script.strip(), ""])


def _literal(value) -> str:
    if isinstance(value, str):
        value = value.replace("\\", "\\\\")
    return ev._literal(value.isoformat(" ") if isinstance(value, dt.datetime) else value, "mysql")


def check(script: str, schema_text: str, before: str = "5.7", after: str = "8.4", max_inputs: int = 40,
          seed: int = 1337, urls: tuple[str | None, str | None] = (None, None)) -> dict:
    """Start the two servers, compare, remove them. A server given by URL must be a throwaway one."""
    try:
        refused = ev._REFUSED.search(ev._NOISE.sub(" ", script + "\n" + schema_text))
        if refused:
            return ev._result("unverified", "UNSURE", f"nothing was run: {refused.group(0).upper()} is not run")
        random_call = _UNREPEATABLE.search(ev._NOISE.sub(" ", script))
        if random_call:
            return ev._result("unverified", "UNSURE", f"nothing was run: {random_call.group(1)}() changes between runs")
        with serverdb.server("mysql", urls[0], cls=MySqlSide, image=f"mysql:{before}") as first, \
                serverdb.server("mysql", urls[1], cls=MySqlSide, image=f"mysql:{after}") as second:
            return compare(Runner(first, True), Runner(second, True), script, schema_text, before, after,
                           max_inputs, seed)
    except _Stop as stop:
        return ev._result("unverified", stop.status, stop.detail)
    except serverdb.Unavailable as exc:
        return ev._result("error", "UNSURE", f"nothing was run: {exc}")


EXIT = {"different": 1, "unverified": 2, "error": 2}


def render(res: dict, before: str, after: str, stack: str = "mysql", name: str = "MySQL") -> str:
    word = {"different": "FAIL", "unverified": "UNVERIFIED", "error": "ERROR"}[res["verdict"]]
    lines = [f"fixwitness upgrade {stack} {before} -> {after}: {word}", res["detail"]]
    if res.get("changes"):
        lines += ["", "Changed between these versions in what the script uses, and not shown by the rows tried:"]
        lines += [f"  {c['version']}: {c['description']}" for c in res["changes"][:8]]
        if len(res["changes"]) > 8:
            lines.append(f"  and {len(res['changes']) - 8} more")
    example = res.get("counterexample")
    if example:
        for table, body in example["tables"].items():
            lines += ["", f"table {table}:", *("  " + line for line in body.splitlines())]
        for title, key in ((f"{name} {before}:", "old_result"), (f"{name} {after}:", "new_result")):
            lines += ["", title, *("  " + line for line in example[key].splitlines())]
    return "\n".join(lines)
