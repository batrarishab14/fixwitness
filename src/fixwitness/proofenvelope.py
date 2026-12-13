"""One additive `envelope` block on every proof/record fixwitness writes, and one `replay` dispatcher.

The envelope is a single new top-level key, `envelope`, so it can never collide with or change an existing key
(`verdict`, `status`, `proof_id`, `digest` ... keep their meaning, and proof.schema.json readers ignore it).
CLI, Action and MCP fill it from the same code, so the shared keys are identical for the same evidence; only
`tool` (which entry point wrote it) differs.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
from pathlib import Path

ENVELOPE_VERSION = "fixwitness-envelope/1"
ENVELOPE_KEYS = ("schema_version", "tool", "status", "verdict", "target", "replay", "digest")
PARITY_KEYS = tuple(k for k in ENVELOPE_KEYS if k != "tool")  # identical across CLI, Action and MCP
OPTIONAL_KEYS = ("caveat", "assumed_constraints")  # present only on a PASS that rests on declared constraints; also identical across entry points

_VERDICT = {"PASS": "PASS", "EQUIVALENT": "PASS", "SAME": "PASS", "FAIL": "FAIL", "DIFFERENT": "FAIL",
            "DIFFERS": "FAIL", "FAIL_DIVERGENCE": "FAIL", "ORDER_DIVERGENCE": "FAIL", "REVIEW": "REVIEW", "ILLEGAL_INPUT": "REVIEW"}

_entry_override: list[str] = []


@contextlib.contextmanager
def entry(name: str):
    """Mark the entry point (`mcp`) for everything written inside the block."""
    _entry_override.append(name)
    try:
        yield
    finally:
        _entry_override.pop()


def current_tool() -> str:
    return _entry_override[-1] if _entry_override else (os.environ.get("FIXWITNESS_ENTRY") or "cli")


def normalize_verdict(raw) -> str:
    """PASS, FAIL, REVIEW or INCONCLUSIVE. Anything unknown is INCONCLUSIVE, never PASS."""
    return _VERDICT.get(str(raw or "").strip().upper(), "INCONCLUSIVE")


def _digest(rec: dict) -> str:
    if isinstance(rec.get("proof_id"), str):
        return rec["proof_id"]
    inner = rec.get("record") if isinstance(rec.get("record"), dict) else rec
    p = inner.get("proof")
    if isinstance(p, dict) and isinstance(p.get("digest"), str):
        return p["digest"]
    if isinstance(rec.get("inputs_digest"), str) and rec.get("format"):
        return rec["inputs_digest"]
    core = {k: v for k, v in rec.items() if k not in ("envelope", "record_path", "replay", "proof_path")}
    return hashlib.sha256(json.dumps(core, sort_keys=True, separators=(",", ":"), default=repr).encode()).hexdigest()


def _target(rec: dict) -> str:
    for k in ("target", "path"):
        if rec.get(k):
            return str(rec[k])
    inp = rec.get("inputs") if isinstance(rec.get("inputs"), dict) else {}
    if inp.get("target"):
        return str(inp["target"])
    ch = inp.get("changed")
    if isinstance(ch, list) and ch and isinstance(ch[0], dict) and ch[0].get("path"):
        return str(ch[0]["path"])
    if isinstance(rec.get("old"), dict) and isinstance(rec.get("new"), dict):
        return "sql-equiv"
    return ""


def build(record: dict, *, target: str | None = None, proof_path: str | Path | None = None,
          replay_cmd: str | None = None) -> dict:
    status = record.get("status")
    verdict = normalize_verdict(record.get("verdict") or status)
    if record.get("order_divergence") or status == "ORDER_DIVERGENCE":
        verdict, status = "FAIL", "ORDER_DIVERGENCE"
    status = str(status or record.get("reason_code") or verdict)
    cmd = replay_cmd or (f"fixwitness replay {proof_path}" if proof_path else "")
    env = {"schema_version": ENVELOPE_VERSION, "tool": current_tool(), "status": status, "verdict": verdict,
           "target": target if target is not None else _target(record), "replay": cmd, "digest": _digest(record)}
    if verdict == "PASS" and record.get("caveat"):   # a PASS that is only true while the declared constraints hold
        env["caveat"] = record["caveat"]
        env["assumed_constraints"] = list(record.get("assumed_constraints") or [])
    return env


def add(record: dict, **kw) -> dict:
    """A copy of `record` with the `envelope` key added. Nothing else changes."""
    out = dict(record)
    out["envelope"] = build(record, **kw)
    return out


def dispatch_replay(proof: dict, allow_any_command: bool | None = None) -> dict:
    """Replay any proof fixwitness writes: core proof.json, equiv-record/1, or a sql-equiv record.

    Always returns {reproduced, verdict, original_proof_id, problems}."""
    from fixwitness.equiv.engine import RECORD_FORMAT
    inner = proof.get("record") if isinstance(proof.get("record"), dict) else None
    if proof.get("format") == RECORD_FORMAT or (inner and inner.get("format") == RECORD_FORMAT):
        from fixwitness.equiv.engine import replay_record
        rec = proof if proof.get("format") == RECORD_FORMAT else inner
        res = replay_record(rec)
        return {"reproduced": bool(res["reproduced"]), "verdict": res.get("verdict") or proof.get("verdict", ""),
                "original_proof_id": _digest(proof), "problems": list(res.get("problems") or [])}
    from fixwitness import sqlequiv
    if proof.get("format") == sqlequiv.PROOF_FORMAT:
        ok, msg = sqlequiv.replay_proof(proof)
        return {"reproduced": bool(ok), "verdict": str(proof.get("verdict", "")),
                "original_proof_id": _digest(proof), "problems": [] if ok else [msg]}
    from fixwitness.core import replay
    if "proof_id" not in proof:
        return {"reproduced": False, "verdict": "", "original_proof_id": "",
                "problems": ["not a fixwitness proof (no proof_id, and not an equiv or sql-equiv record)"]}
    return replay(proof, allow_any_command=allow_any_command)
