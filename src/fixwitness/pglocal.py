"""A throwaway Postgres server that fixwitness creates, uses and deletes (`verify --postgres-local`).

No user-supplied server is ever contacted, so the SQL under test cannot reach a real database: the cluster is made
with initdb in a private temporary directory, listens on a Unix socket only, and the queries run as a role that is
not a superuser. PG* environment variables (PGHOSTADDR, PGSERVICE, PGOPTIONS, ...) are removed while it is in use,
and a random marker written into the new cluster is checked before anything runs.
"""
from __future__ import annotations

import contextlib
import glob
import os
import secrets
import shutil
import subprocess
import tempfile
from pathlib import Path

_ROLE, _ADMIN, _DB = "fw_query", "fw_admin", "fw"


class Unavailable(Exception):
    """No local Postgres can be started here."""


def find_bin() -> Path:
    given = os.environ.get("FW_PG_BIN")
    found = shutil.which("pg_ctl")
    places = [given] if given else ([os.path.dirname(found)] if found else []) + sorted(
        glob.glob("/usr/lib/postgresql/*/bin") + glob.glob("/usr/pgsql-*/bin")
        + glob.glob("/opt/homebrew/opt/postgresql*/bin") + glob.glob("/usr/local/opt/postgresql*/bin"), reverse=True)
    for p in places:
        if p and (Path(p) / "initdb").exists() and (Path(p) / "pg_ctl").exists():
            return Path(p)
    raise Unavailable("no local Postgres found (initdb and pg_ctl): install it, or point FW_PG_BIN at its bin directory")


def _server_user() -> dict:
    """initdb refuses to run as root; drop to an unprivileged account for the server only."""
    if not hasattr(os, "geteuid") or os.geteuid() != 0:
        return {}
    import pwd
    for name in ("postgres", "nobody"):
        try:
            pw = pwd.getpwnam(name)
        except KeyError:
            continue
        return {"user": pw.pw_uid, "group": pw.pw_gid, "extra_groups": []}
    raise Unavailable("running as root and no postgres or nobody account to run the server as")


@contextlib.contextmanager
def cluster(extensions: tuple = ()):
    """Yield an open psycopg connection, as the restricted role, to a new server that is deleted afterwards."""
    try:
        import psycopg
    except ImportError as exc:
        raise Unavailable("--postgres-local needs psycopg: pip install 'psycopg[binary]'") from exc
    bindir, who = find_bin(), _server_user()
    saved = {k: os.environ.pop(k) for k in list(os.environ) if k.startswith("PG")}
    root = Path(tempfile.mkdtemp(prefix="fwpg-"))
    data, started = root / "data", False
    try:
        if who:
            os.chown(root, who["user"], who["group"])

        def run(*cmd):
            r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, timeout=120, cwd=root,
                               env={"PATH": os.environ.get("PATH", ""), "LC_ALL": "C", "TZ": "UTC"}, **who)
            if r.returncode != 0:
                raise Unavailable(f"could not start a local Postgres: {(r.stderr or r.stdout).strip()[-300:]}")

        run(bindir / "initdb", "-D", data, "-U", _ADMIN, "-A", "trust", "-E", "UTF8", "--locale=C")
        opts = f"-c listen_addresses='' -c unix_socket_directories='{root}' -c unix_socket_permissions=0700 " \
               "-c timezone=UTC -c fsync=off -c temp_file_limit=1GB"
        started = True
        run(bindir / "pg_ctl", "-D", data, "-l", root / "log", "-o", opts, "-w", "start")
        token = secrets.token_hex(16)
        with psycopg.connect(host=str(root), user=_ADMIN, dbname="postgres", autocommit=True) as admin:
            admin.execute(f"CREATE ROLE {_ROLE} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION")
            admin.execute(f"CREATE DATABASE {_DB}")
        with psycopg.connect(host=str(root), user=_ADMIN, dbname=_DB, autocommit=True) as admin:
            admin.execute(f"GRANT CREATE, TEMPORARY ON DATABASE {_DB} TO {_ROLE}")
            admin.execute(f"GRANT CREATE ON SCHEMA public TO {_ROLE}")
            admin.execute("CREATE SCHEMA fw_marker")
            admin.execute("CREATE TABLE fw_marker.token (t text)")
            admin.execute("INSERT INTO fw_marker.token VALUES (%s)", (token,))
            admin.execute(f"GRANT USAGE ON SCHEMA fw_marker TO {_ROLE}")
            admin.execute(f"GRANT SELECT ON fw_marker.token TO {_ROLE}")
        with psycopg.connect(host=str(root), user=_ADMIN, dbname=_DB, autocommit=True) as admin:
            for name in extensions:
                if admin.execute("SELECT 1 FROM pg_available_extensions WHERE name = %s", (name,)).fetchone():
                    admin.execute(f'CREATE EXTENSION IF NOT EXISTS "{name}"')
        con = psycopg.connect(host=str(root), user=_ROLE, dbname=_DB)
        try:
            if con.execute("SELECT t FROM fw_marker.token").fetchone() != (token,):
                raise Unavailable("the server reached is not the one just created")
            con.execute("SET statement_timeout TO '10s'")
            con.execute("SET lock_timeout TO '5s'")
            con.commit()
            yield con
        finally:
            con.close()
    finally:
        if started:
            with contextlib.suppress(Exception):
                subprocess.run([str(bindir / "pg_ctl"), "-D", str(data), "-m", "immediate", "-w", "stop"],
                               capture_output=True, timeout=60, cwd=root, **who)
        shutil.rmtree(root, ignore_errors=True)
        os.environ.update(saved)
