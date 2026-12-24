"""Did the generated inputs run the lines the edit changed? A PASS about lines no input executed says nothing about them.

Python front only, same-stack pairs: the changed lines are the lines of the old function that a diff removes or replaces and the
lines of the new function it adds or replaces; only executable lines count (not docstrings, comments, blank lines). Every input run
is traced, each side separately."""
from __future__ import annotations

import difflib
import inspect
import sys
import types


def _exec_lines(code: types.CodeType) -> set[int]:
    out = {ln for _, _, ln in code.co_lines() if ln}
    for c in code.co_consts:
        if isinstance(c, types.CodeType):
            out |= _exec_lines(c)
    return out


def _span(fn):
    try:
        lines, start = inspect.getsourcelines(fn)
        return lines, start, inspect.getsourcefile(fn) or fn.__code__.co_filename
    except (OSError, TypeError):
        return None


def changed_lines(old_fn, new_fn) -> tuple[dict, dict] | None:
    """({file: lines}, {file: lines}) of changed executable lines for the old and the new function, or None."""
    so, sn = _span(old_fn), _span(new_fn)
    if so is None or sn is None or not hasattr(old_fn, "__code__") or not hasattr(new_fn, "__code__"):
        return None
    lo = [x.strip() for x in so[0]]
    ln = [x.strip() for x in sn[0]]
    old, new = set(), set()
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, lo, ln, autojunk=False).get_opcodes():
        if tag in ("replace", "delete"):
            old |= set(range(so[1] + i1, so[1] + i2))
        if tag in ("replace", "insert"):
            new |= set(range(sn[1] + j1, sn[1] + j2))
    return ({so[2]: old & _exec_lines(old_fn.__code__)}, {sn[2]: new & _exec_lines(new_fn.__code__)})


class Tracer:
    """Records executed (file, line) per side while `side` is set, only inside the two functions' line ranges."""

    def __init__(self, old_fn, new_fn):
        self.ranges = {}
        for fn in (old_fn, new_fn):
            sp = _span(fn)
            if sp is not None:
                self.ranges.setdefault(sp[2], []).append((sp[1], sp[1] + len(sp[0])))
        self.side = None
        self.seen = {"old": set(), "new": set()}
        self._prev = None

    def _global(self, frame, event, arg):
        spans = self.ranges.get(frame.f_code.co_filename)
        if spans is None or self.side is None or not any(a <= frame.f_lineno <= b for a, b in spans):
            return None
        # the `def` line itself never raises a line event, but a call runs it: a changed signature or default counts as run
        self.seen[self.side].add((frame.f_code.co_filename, frame.f_code.co_firstlineno))
        return self._local

    def _local(self, frame, event, arg):
        if event == "line" and self.side is not None:
            self.seen[self.side].add((frame.f_code.co_filename, frame.f_lineno))
        return self._local

    def __enter__(self):
        self._prev = sys.gettrace()
        sys.settrace(self._global)
        return self

    def __exit__(self, *exc):
        sys.settrace(self._prev)
        return False


def report(tracer: Tracer, changed: tuple[dict, dict]) -> dict:
    out = {}
    for side, lines in (("old", changed[0]), ("new", changed[1])):
        want = {(f, ln) for f, ls in lines.items() for ln in ls}
        out[side] = {"changed": len(want), "ran": len(want & tracer.seen[side])}
    return out
