"""The database servers `verify --engine` can run on: SQL Server, MySQL, Oracle and Db2.

fixwitness starts the server itself in a throwaway Docker container and removes it afterwards, so the SQL under
test cannot reach a real database. `--engine-url` uses a server that is already running instead. Every run creates
its own database (schema, for Oracle) and drops it at the end, and on a server given by URL the scripts run under a
new login that can touch nothing else. Db2 logins cannot be limited this way, so Db2 takes no URL.
"""
from __future__ import annotations

import contextlib
import os
import secrets
import socket
import subprocess
import time
from urllib.parse import unquote, urlparse


class Unavailable(Exception):
    """No server can be started or reached here."""


class Engine:
    """One database connection, inside a database of its own."""

    name = ""
    driver = ""
    image = ""
    port = 0
    mark = "%s"                      # parameter marker of the driver

    def __init__(self, host: str, port: int, user: str, password: str, database: str | None = None):
        self.host, self.port, self.user, self.password = host, port, user, password
        self.database = database
        self.space = "fw_" + secrets.token_hex(4)
        self.admin: tuple[str, str] | None = None     # the login in the URL, while the scripts run under a limited one

    def limit(self) -> None:
        """From here on, log in as a new account that can touch only this run's database."""
        if self.admin:
            return
        password = "Fw1_" + secrets.token_hex(12)
        con = self.connect()
        try:
            user = self.make_login(con.cursor(), password)
        finally:
            con.close()
        self.admin, self.user, self.password = (self.user, self.password), user, password

    def unlimit(self) -> str | None:
        """Log in with the login of the URL again. Returns the limited account, to be dropped with `forget`."""
        if not self.admin:
            return None
        user, (self.user, self.password), self.admin = self.user, self.admin, None
        return user

    def forget(self, user: str) -> None:
        with contextlib.suppress(Exception):
            con = self.connect()
            self.drop_login(con.cursor(), user)
            con.close()

    def make_login(self, cur, password: str) -> str:
        raise Unavailable(f"--engine-url cannot be used with {self.name}: a login cannot be limited to the test schema "
                          "from here, so the scripts could write elsewhere. Leave --engine-url out and fixwitness "
                          "starts a throwaway server of its own")

    def drop_login(self, cur, user: str) -> None:
        pass

    # -- the parts that differ between servers ---------------------------------------------------------------------
    def connect(self):
        raise NotImplementedError

    def create_space(self) -> None:
        raise NotImplementedError

    def drop_space(self) -> None:
        raise NotImplementedError

    def tables(self, cur) -> list[str]:
        raise NotImplementedError

    def columns(self, cur, table: str) -> list[tuple[str, str, bool, int | None]]:
        """(name, type, nullable, character length) in column order."""
        raise NotImplementedError

    def quote(self, name: str) -> str:
        return '"' + name.replace('"', '""') + '"'

    def drop_table(self, cur, table: str) -> None:
        cur.execute(f"DROP TABLE {self.quote(table)}")

    @staticmethod
    def server_env(password: str) -> dict[str, str]:
        raise NotImplementedError

    run_flags: tuple[str, ...] = ()


class SqlServer(Engine):
    name, driver, port = "sqlserver", "pymssql", 1433
    image = "mcr.microsoft.com/mssql/server:2022-latest"
    user_name = "sa"

    @staticmethod
    def server_env(password):
        return {"ACCEPT_EULA": "Y", "MSSQL_SA_PASSWORD": password}

    def make_login(self, cur, password):
        user = self.space
        cur.execute(f"CREATE LOGIN {user} WITH PASSWORD = '{password}', CHECK_POLICY = OFF")
        cur.execute(f"CREATE USER {user} FOR LOGIN {user}; ALTER ROLE db_owner ADD MEMBER {user}")
        return user

    def drop_login(self, cur, user):
        cur.execute(f"DROP LOGIN {user}")

    def connect(self):
        import pymssql
        con = pymssql.connect(server=self.host, port=str(self.port), user=self.user, password=self.password,
                              database=self.space if self.database else "master", autocommit=True, timeout=30,
                              login_timeout=10)
        cur = con.cursor()
        cur.execute("SET ANSI_NULLS ON; SET QUOTED_IDENTIFIER ON; SET ANSI_WARNINGS ON; SET ARITHABORT ON; "
                    "SET ANSI_PADDING ON; SET CONCAT_NULL_YIELDS_NULL ON; SET ANSI_NULL_DFLT_ON ON")
        return con

    def create_space(self):
        con = self.connect()
        con.cursor().execute(f"CREATE DATABASE {self.space}")
        con.close()
        self.database = self.space

    def drop_space(self):
        self.database = None
        con = self.connect()
        cur = con.cursor()
        cur.execute(f"ALTER DATABASE {self.space} SET SINGLE_USER WITH ROLLBACK IMMEDIATE; DROP DATABASE {self.space}")
        con.close()

    def tables(self, cur):
        cur.execute("SELECT s.name + '.' + t.name FROM sys.tables t JOIN sys.schemas s ON s.schema_id = t.schema_id")
        return [r[0].removeprefix("dbo.") for r in cur.fetchall()]

    def columns(self, cur, table):
        schema, _, name = table.rpartition(".")
        cur.execute("SELECT COLUMN_NAME, DATA_TYPE, IS_NULLABLE, CHARACTER_MAXIMUM_LENGTH, NUMERIC_PRECISION, "
                    "NUMERIC_SCALE FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s "
                    "ORDER BY ORDINAL_POSITION", (schema or "dbo", name))
        return [(r[0], _with_size(r[1], r[3], r[4], r[5]), r[2] == "YES", r[3]) for r in cur.fetchall()]

    def quote(self, name):
        return ".".join("[" + p.replace("]", "]]") + "]" for p in name.split("."))


class MySql(Engine):
    name, driver, port = "mysql", "pymysql", 3306
    image = "mysql:8.4"
    user_name = "root"

    @staticmethod
    def server_env(password):
        return {"MYSQL_ROOT_PASSWORD": password}

    def make_login(self, cur, password):
        user = self.space
        cur.execute(f"CREATE USER '{user}'@'%' IDENTIFIED BY '{password}'")
        database = self.space.replace("_", "\\_")          # `_` is a wildcard in a grant
        cur.execute(f"GRANT ALL PRIVILEGES ON `{database}`.* TO '{user}'@'%'")
        return user

    def drop_login(self, cur, user):
        cur.execute(f"DROP USER '{user}'@'%'")

    def connect(self):
        import pymysql
        from pymysql.constants import CLIENT
        # under another DELIMITER one piece may hold several statements, as the mysql client sends it
        return pymysql.connect(host=self.host, port=self.port, user=self.user, password=self.password,
                               database=self.database, autocommit=True, read_timeout=30, connect_timeout=10,
                               client_flag=CLIENT.MULTI_STATEMENTS)

    def create_space(self):
        con = self.connect()
        con.cursor().execute(f"CREATE DATABASE {self.space}")
        con.close()
        self.database = self.space

    def drop_space(self):
        con = self.connect()
        con.cursor().execute(f"DROP DATABASE {self.space}")
        con.close()

    def tables(self, cur):
        cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = database()")
        return [r[0] for r in cur.fetchall()]

    def columns(self, cur, table):
        cur.execute("SELECT column_name, column_type, is_nullable, character_maximum_length FROM "
                    "information_schema.columns WHERE table_schema = database() AND table_name = %s "
                    "ORDER BY ordinal_position", (table,))
        return [(r[0], r[1], r[2] == "YES", r[3]) for r in cur.fetchall()]

    def quote(self, name):
        return ".".join("`" + p.replace("`", "``") + "`" for p in name.split("."))


class Oracle(Engine):
    name, driver, port, mark = "oracle", "oracledb", 1521, ":{}"
    image = "gvenzl/oracle-free:23-slim-faststart"
    user_name = "system"

    @staticmethod
    def server_env(password):
        return {"ORACLE_PASSWORD": password}

    def make_login(self, cur, password):
        cur.execute(f'ALTER USER {self.space} IDENTIFIED BY "{password}"')
        cur.execute(f"GRANT CREATE SESSION, CREATE TABLE, CREATE VIEW, CREATE SEQUENCE, CREATE PROCEDURE, "
                    f"CREATE TRIGGER, CREATE TYPE, CREATE SYNONYM, CREATE MATERIALIZED VIEW TO {self.space}")
        return self.space

    def connect(self):
        import oracledb
        con = oracledb.connect(user=self.user, password=self.password, dsn=f"{self.host}:{self.port}/FREEPDB1")
        con.autocommit = True
        con.call_timeout = 30000
        if self.database:
            con.cursor().execute(f"ALTER SESSION SET CURRENT_SCHEMA = {self.space}")
        return con

    def create_space(self):
        con = self.connect()
        cur = con.cursor()
        cur.execute(f'CREATE USER {self.space} IDENTIFIED BY "{secrets.token_hex(8)}Aa1" QUOTA UNLIMITED ON USERS')
        con.close()
        self.database = self.space

    def drop_space(self):
        self.database = None
        con = self.connect()
        con.cursor().execute(f"DROP USER {self.space} CASCADE")
        con.close()

    def tables(self, cur):
        cur.execute("SELECT table_name FROM all_tables WHERE owner = :1", (self.space.upper(),))
        return [r[0] for r in cur.fetchall()]

    def columns(self, cur, table):
        cur.execute("SELECT column_name, data_type, nullable, char_length, data_precision, data_scale FROM "
                    "all_tab_columns WHERE owner = :1 AND table_name = :2 ORDER BY column_id",
                    (self.space.upper(), table))
        return [(r[0], _with_size(r[1], r[3] or None, r[4], r[5]), r[2] == "Y", r[3] or None) for r in cur.fetchall()]

    def drop_table(self, cur, table):
        cur.execute(f"DROP TABLE {self.quote(table)} CASCADE CONSTRAINTS PURGE")


class Db2(Engine):
    name, driver, port, mark = "db2", "ibm_db", 50000, "?"
    image = "icr.io/db2_community/db2:latest"
    user_name = "db2inst1"
    run_flags = ("--cap-add", "IPC_LOCK", "--cap-add", "IPC_OWNER")

    @staticmethod
    def server_env(password):
        return {"LICENSE": "accept", "DB2INST1_PASSWORD": password, "DBNAME": "testdb", "ARCHIVE_LOGS": "false",
                "AUTOCONFIG": "false"}

    def connect(self):
        import ibm_db_dbi
        con = ibm_db_dbi.connect(f"DATABASE=testdb;HOSTNAME={self.host};PORT={self.port};PROTOCOL=TCPIP;"
                                 f"UID={self.user};PWD={self.password};", "", "")
        con.set_autocommit(True)
        if self.database:
            con.cursor().execute(f"SET SCHEMA {self.space}")
        return con

    def create_space(self):
        con = self.connect()
        con.cursor().execute(f"CREATE SCHEMA {self.space}")
        con.close()
        self.database = self.space

    def drop_space(self):
        con = self.connect()
        cur = con.cursor()
        cur.execute("SELECT viewname FROM syscat.views WHERE viewschema = ?", (self.space.upper(),))
        for (view,) in cur.fetchall():
            with contextlib.suppress(Exception):
                cur.execute(f"DROP VIEW {self.quote(view)}")
        for t in self.tables(cur):
            self.drop_table(cur, t)
        self.database = None
        cur.execute(f"DROP SCHEMA {self.space} RESTRICT")
        con.close()

    def tables(self, cur):
        cur.execute("SELECT tabname FROM syscat.tables WHERE tabschema = ? AND type = 'T'", (self.space.upper(),))
        return [r[0] for r in cur.fetchall()]

    def columns(self, cur, table):
        cur.execute("SELECT colname, typename, nulls, length, scale FROM syscat.columns WHERE tabschema = ? AND "
                    "tabname = ? ORDER BY colno", (self.space.upper(), table))
        out = []
        for name, kind, nulls, length, scale in cur.fetchall():
            chars = length if "CHAR" in kind else None
            out.append((name, _with_size(kind, chars, length, scale), nulls == "Y", chars))
        return out


ENGINES = {c.name: c for c in (SqlServer, MySql, Oracle, Db2)}

TSQL = ("tsql", "mssql", "sqlserver")


def engine_for(dialect: str | None, url: str | None = None) -> tuple[str, str] | None:
    """(engine, url) to run a T-SQL check on, when a SQL Server is available: one given by --engine-url, or by
    FIXWITNESS_ENGINE_URL. DuckDB has not been measured against T-SQL, so without one there is no verdict.
    A server is never started here: starting one accepts the image's licence terms."""
    url = url or os.environ.get("FIXWITNESS_ENGINE_URL")
    if (dialect or "").lower() in TSQL and url and urlparse(url).scheme in TSQL:
        return "sqlserver", url
    return None


def _with_size(kind: str, chars, precision, scale) -> str:
    kind = str(kind).lower()
    if chars is not None and "text" not in kind and "lob" not in kind:
        return f"{kind}({'max' if chars == -1 else chars})"
    if kind in ("decimal", "numeric", "number") and precision is not None:
        return f"{kind}({precision},{scale or 0})"
    return kind


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _docker(*args: str, timeout: int = 900) -> str:
    try:
        r = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Unavailable(f"docker could not be run: {exc}") from exc
    if r.returncode != 0:
        raise Unavailable(f"docker {args[0]} failed: {r.stderr.strip()[-300:]}")
    return r.stdout.strip()


@contextlib.contextmanager
def server(name: str, url: str | None = None, start_timeout: int = 600, cls: type[Engine] | None = None,
           image: str | None = None):
    """Yield an Engine inside a new database on the server at `url`, or on a new throwaway container."""
    cls = cls or ENGINES[name]
    try:
        __import__(cls.driver)
    except ImportError as exc:
        raise Unavailable(f"--engine {name} needs the {cls.driver} package: pip install {cls.driver}") from exc
    container = None
    try:
        if url:
            u = urlparse(url)
            host, port = u.hostname or "127.0.0.1", u.port or cls.port
            user = unquote(u.username or cls.user_name)
            password = unquote(u.password or "") or os.environ.get("FIXWITNESS_ENGINE_PASSWORD", "")
        else:
            host, port, user = "127.0.0.1", _free_port(), cls.user_name
            password = "Fw1_" + secrets.token_hex(12)
            container = "fixwitness-" + secrets.token_hex(6)
            env = [a for k, v in cls.server_env(password).items() for a in ("-e", f"{k}={v}")]
            _docker("run", "-d", "--rm", "--name", container, "-p", f"127.0.0.1:{port}:{cls.port}",
                    *cls.run_flags, *env, image or cls.image)
        engine = cls(host, port, user, password)
        deadline = time.monotonic() + (start_timeout if container else 20)
        while True:
            try:
                engine.connect().close()
                engine.create_space()
                break
            except Exception as exc:
                if time.monotonic() > deadline:
                    raise Unavailable(f"could not reach the {name} server: {str(exc)[:200]}") from exc
                time.sleep(3)
        try:
            if url:                               # a server of the user's: keep the scripts out of everything else
                try:
                    engine.limit()
                except Unavailable:
                    raise
                except Exception as exc:
                    raise Unavailable("the login in --engine-url cannot create an account limited to the test "
                                      f"database, so nothing was run: {str(exc)[:200]}") from exc
            yield engine
        finally:
            login = engine.unlimit()
            with contextlib.suppress(Exception):
                engine.drop_space()
            if login:
                engine.forget(login)
    finally:
        if container:
            with contextlib.suppress(Exception):
                _docker("rm", "-f", "-v", container, timeout=120)   # -v: or the data volume stays on disk
