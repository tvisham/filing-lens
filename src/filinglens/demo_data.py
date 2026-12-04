"""Data for the public demo: API snapshots and the one-command database seed.

`filinglens demo snapshot` runs the real company endpoint in-process for every company and
stores each response in `api_snapshots`. The demo API serves those, so it never calls SEC and
never parses SEC's largest JSON files on a 0.1-CPU instance.

`filinglens demo seed` copies the local database (already ingested and classified for free)
into the demo database (Neon):

1. migrate the local database (so it has `api_snapshots`) and rebuild the snapshots;
2. `pg_dump` it (custom format) with the PostgreSQL client bundled with `pgserver`;
3. restore that dump into a local *staging* database without the `audit_log` rows, scrub it
   (`review_queue.reviewer`), and scan every text, JSON and array column for the operator's
   SEC User-Agent, its name words, any email address and local file paths; any match aborts
   before the demo database is touched;
4. dump staging, `CREATE EXTENSION IF NOT EXISTS vector` on the target, then `pg_restore --clean`
   in one transaction, skipping the extension's own entries (a hosted database's role may not
   own the extension, and the target creates it itself);
5. compare row counts (staging vs target) and report the size against Neon's free limit.

Connection details go to the PostgreSQL tools as `PG*` environment variables, never as
command-line arguments, so passwords don't show up in process listings.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, delete, text
from sqlalchemy.engine import make_url

COMPANY_PATH = "/api/companies/{ticker}"
NEON_FREE_STORAGE_BYTES = 1024**3  # Neon Free: 1 GB per project (checked 2026-12-03)
DUMP_FILE = Path("data/demo-seed.dump")  # local, unscrubbed (data/ is gitignored)
STAGING_DUMP_FILE = Path("data/demo-seed-scrubbed.dump")
TABLES = (
    "companies",
    "filings",
    "financial_facts",
    "cadence_snapshots",
    "agent_runs",
    "risk_sections",
    "chunks",
    "risk_factors",
    "risk_diffs",
    "eval_runs",
    "eval_results",
    "review_queue",
    "audit_log",
    "prices",
    "api_snapshots",
    "alembic_version",
)


# -- snapshots -----------------------------------------------------------------------------


def company_path(ticker: str) -> str:
    return COMPANY_PATH.format(ticker=ticker.upper())


def change_path(ticker: str, latest_factor_id: int) -> str:
    return f"{company_path(ticker)}/changes/{latest_factor_id}"


def changed_factor_ids(company_body: Mapping[str, Any]) -> list[int]:
    """Latest-year ids of the changed pairs a company page lists (each has a sentence diff)."""
    changes = (company_body.get("changes") or {}).get("changes") or []
    return [
        c["latest"]["factor_id"]
        for c in changes
        if c.get("status") == "changed" and c.get("prior") and c.get("latest")
    ]


def build_snapshots(get: Callable[[str], Any], tickers: Iterable[str]) -> dict[str, dict[str, Any]]:
    """`get(path)` returns an HTTP response (a TestClient over the *live*, non-demo app).
    Stores each company page and the sentence diff of every changed pair it lists.
    Any failure stops the build, so the demo never ships a partial snapshot."""
    bodies: dict[str, dict[str, Any]] = {}

    def fetch(path: str) -> dict[str, Any]:
        response = get(path)
        if response.status_code != 200:
            raise RuntimeError(f"{path} returned {response.status_code}: {response.text[:300]}")
        body: dict[str, Any] = response.json()
        bodies[path] = body
        return body

    for ticker in tickers:
        company = fetch(company_path(ticker))
        for factor_id in changed_factor_ids(company):
            fetch(change_path(ticker, factor_id))
    return bodies


def store_snapshots(engine: Engine, bodies: Mapping[str, dict[str, Any]]) -> None:
    """Replace every snapshot in one transaction (no mix of old and new)."""
    from filinglens.db.models import ApiSnapshot
    from filinglens.db.session import session_scope

    with session_scope(engine) as session:
        session.execute(delete(ApiSnapshot))
        session.add_all(ApiSnapshot(path=path, body=body) for path, body in bodies.items())


# -- PostgreSQL client tools ---------------------------------------------------------------


def pg_tool(name: str) -> str:
    """The bundled client (pgserver, PostgreSQL 16) or one on PATH."""
    try:
        import pgserver

        bundled = Path(pgserver.__file__).parent / "pginstall" / "bin"
        for candidate in (bundled / f"{name}.exe", bundled / name):
            if candidate.exists():
                return str(candidate)
    except ImportError:
        pass
    found = shutil.which(name)
    if found is None:
        raise RuntimeError(f"{name} not found: `uv sync --extra localdb`, or install the PostgreSQL client")
    return found


def libpq_env(url: str) -> dict[str, str]:
    """Connection settings for libpq tools as PG* variables (no password on the command line)."""
    u = make_url(url)
    if not (u.host and u.database):
        raise ValueError("the database URL needs a host and a database name")
    env = {"PGHOST": u.host, "PGPORT": str(u.port or 5432), "PGDATABASE": u.database}
    if u.username:
        env["PGUSER"] = u.username
    if u.password:
        env["PGPASSWORD"] = str(u.password)
    for param, var in (("sslmode", "PGSSLMODE"), ("channel_binding", "PGCHANNELBINDING")):
        value = u.query.get(param)
        if isinstance(value, str):
            env[var] = value
    return env


def describe(url: str) -> str:
    """host/database, for messages (never the password)."""
    u = make_url(url)
    return f"{u.host}/{u.database}"


def same_database(a: str, b: str) -> bool:
    ua, ub = make_url(a), make_url(b)
    return (ua.host, ua.port or 5432, ua.database) == (ub.host, ub.port or 5432, ub.database)


def _data_of(line: str) -> str | None:
    """The table a `TABLE DATA public <table> <owner>` TOC line loads, else None."""
    marker = " TABLE DATA public "
    if marker not in line:
        return None
    rest = line.split(marker, 1)[1].split()
    return rest[0] if rest else None


def restore_list(toc: str, exclude_data: Iterable[str] = ()) -> str:
    """pg_restore's table of contents without the extension entries (`EXTENSION`, and the
    `COMMENT` on it, which only the extension's owner may set) and without the rows of
    `exclude_data` (their tables, indexes and triggers are kept)."""
    skip = set(exclude_data)
    return "".join(
        line
        for line in toc.splitlines(keepends=True)
        if " EXTENSION " not in line and _data_of(line) not in skip
    )


def _run(args: list[str], env: Mapping[str, str]) -> str:
    result = subprocess.run(  # fixed tool paths, list args, no shell
        args, env={**os.environ, **env}, capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        raise RuntimeError(f"{Path(args[0]).name} failed:\n{result.stderr.strip()[-2000:]}")
    return result.stdout


def dump(source_url: str, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    _run(
        [pg_tool("pg_dump"), "--format=custom", "--no-owner", "--no-privileges", f"--file={out}"],
        libpq_env(source_url),
    )


def restore(dump_file: Path, target_url: str, *, exclude_data: Iterable[str] = ()) -> None:
    """Restore `dump_file` into `target_url` in one transaction (all or nothing).

    The bundled `pg_restore` (pgserver) is built without SSL, and hosted databases such as
    Neon require it. So `pg_restore` only converts the dump to a plain SQL file (no
    connection), and psycopg, whose bundled libpq has SSL, loads that file."""
    toc = _run([pg_tool("pg_restore"), "--list", str(dump_file)], {})
    listing = dump_file.with_suffix(".list")
    listing.write_text(restore_list(toc, exclude_data), encoding="utf-8")
    sql_file = dump_file.with_suffix(".sql")
    _run(
        [
            pg_tool("pg_restore"),
            "--clean",
            "--if-exists",
            "--no-owner",
            "--no-privileges",
            f"--use-list={listing}",
            f"--file={sql_file}",
            str(dump_file),
        ],
        {},
    )
    try:
        load_plain_sql(target_url, sql_file)
    finally:
        sql_file.unlink(missing_ok=True)


_BACKSLASH = chr(92)
COPY_END = _BACKSLASH + "."  # the line that ends a COPY block's data


def plain_sql_steps(lines: Iterable[str]) -> Iterator[tuple[str, str | list[str]]]:
    """Split `pg_restore --file` output into ("sql", statements) and ("copy", data lines)
    steps. COPY statements are paired with their data lines; psql meta-commands (lines
    starting with a backslash, e.g. `restrict`) are skipped."""
    sql: list[str] = []
    it = iter(lines)
    for line in it:
        head = line.rstrip()
        if head.startswith("COPY ") and head.endswith(" FROM stdin;"):
            if "".join(sql).strip():
                yield "sql", "".join(sql)
            sql = []
            data: list[str] = []
            for row in it:
                if row.rstrip(chr(13) + chr(10)) == COPY_END:
                    break
                data.append(row)
            yield "copy:" + head[:-1], data
        elif line.startswith(_BACKSLASH):
            continue
        else:
            sql.append(line)
    if "".join(sql).strip():
        yield "sql", "".join(sql)


def load_plain_sql(target_url: str, sql_file: Path) -> None:
    """Run a plain SQL dump through psycopg in a single transaction."""
    import psycopg

    conninfo = make_url(target_url).set(drivername="postgresql").render_as_string(hide_password=False)
    with (
        psycopg.connect(conninfo) as conn,  # one transaction: commits on success, rolls back on error
        conn.cursor() as cur,
        sql_file.open(encoding="utf-8", newline="") as fh,
    ):
        try:
            for kind, payload in plain_sql_steps(fh):
                if kind == "sql":
                    assert isinstance(payload, str)
                    cur.execute(payload.encode("utf-8"))  # several statements, no parameters
                else:
                    with cur.copy(kind.removeprefix("copy:").encode("utf-8")) as copy:
                        for row in payload:
                            copy.write(row)
        except psycopg.Error as exc:  # the message names the statement, never the password
            raise RuntimeError(f"restore into {describe(target_url)} failed (rolled back): {exc}") from exc


# -- verification --------------------------------------------------------------------------


@dataclass(frozen=True)
class SeedCheck:
    counts: dict[str, tuple[int, int]]  # table -> (source rows, target rows)
    target_bytes: int

    @property
    def mismatched(self) -> list[str]:
        return [t for t, (a, b) in self.counts.items() if a != b]

    @property
    def share_of_free_storage(self) -> float:
        return self.target_bytes / NEON_FREE_STORAGE_BYTES


def row_counts(engine: Engine, tables: Iterable[str] = TABLES) -> dict[str, int]:
    with engine.connect() as conn:
        return {t: int(conn.execute(text(f'SELECT count(*) FROM "{t}"')).scalar_one()) for t in tables}


def database_bytes(engine: Engine) -> int:
    with engine.connect() as conn:
        return int(conn.execute(text("SELECT pg_database_size(current_database())")).scalar_one())


def check(source: Engine, target: Engine) -> SeedCheck:
    a, b = row_counts(source), row_counts(target)
    return SeedCheck({t: (a[t], b[t]) for t in TABLES}, database_bytes(target))


def ensure_vector_extension(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))


# -- privacy guard -------------------------------------------------------------------------
#
# The demo database is public. The seed restores the local dump into a local *staging*
# database first, scrubs it there, scans every text column, and only dumps staging to the
# demo database when the scan is clean. So the demo database never holds unscrubbed data,
# not even between a restore and a cleanup.

STAGING_DATABASE = "local:filinglens_seed_staging"
EXCLUDED_DATA = ("audit_log",)  # no endpoint reads it, and it is append-only (can't be scrubbed)
SCRUB_SQL = ("UPDATE review_queue SET reviewer = NULL WHERE reviewer IS NOT NULL",)
_BS = chr(92)  # a backslash
PATH_MARKERS = ("c:" + _BS, "c:/", _BS + "users" + _BS, "/users/", "/home/", "appdata", _BS + "downloads")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+([.][A-Za-z0-9-]+)*[.][A-Za-z]{2,}")
_NOT_NAMES = {
    "filinglens",
    "your",
    "name",
    "email",
    "contact",
    "admin",
    "the",
    "and",
    "app",
    "bot",
    "inc",
    "llc",
}


@dataclass(frozen=True)
class PrivacyFinding:
    where: str  # table.column
    kind: str  # user agent | email address | name | local path
    sample: str  # context with the match masked

    def __str__(self) -> str:
        return f"{self.where}: {self.kind}: ...{self.sample}..."


@dataclass(frozen=True)
class PrivacyNeedles:
    user_agent: str
    names: tuple[str, ...]

    @classmethod
    def from_user_agent(cls, user_agent: str) -> PrivacyNeedles:
        """The SEC User-Agent holds the operator's name and email; both must stay private."""
        # Words outside the address, plus the letter runs of each address's local part
        # (`jane.doe42@` -> jane, doe); never the domain, whose words ("outlook") are common.
        local_parts = " ".join(m.group().split("@")[0] for m in EMAIL.finditer(user_agent))
        words = re.findall("[A-Za-z]{3,}", EMAIL.sub(" ", user_agent) + " " + local_parts)
        names = tuple(dict.fromkeys(w.lower() for w in words if w.lower() not in _NOT_NAMES))
        return cls(user_agent.strip().lower(), names)


def _mask(value: str, start: int, end: int) -> str:
    return (value[max(0, start - 30) : start] + "<MATCH>" + value[end : end + 30]).replace(chr(10), " ")


def scan_text(where: str, value: str, needles: PrivacyNeedles) -> list[PrivacyFinding]:
    low = value.lower()
    found: list[PrivacyFinding] = []
    if needles.user_agent and (i := low.find(needles.user_agent)) >= 0:
        found.append(PrivacyFinding(where, "user agent", _mask(value, i, i + len(needles.user_agent))))
    for m in EMAIL.finditer(value):  # any address, including the user agent's
        found.append(PrivacyFinding(where, "email address", _mask(value, m.start(), m.end())))
    for name in needles.names:
        for m in re.finditer("(?<![a-z])" + re.escape(name) + "(?![a-z])", low):
            found.append(PrivacyFinding(where, "name", _mask(value, m.start(), m.end())))
    for marker in PATH_MARKERS:
        if (i := low.find(marker)) >= 0:
            found.append(PrivacyFinding(where, "local path", _mask(value, i, i + len(marker))))
    return found


def text_columns(engine: Engine) -> list[tuple[str, str]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT table_name, column_name FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name <> 'alembic_version' "
                "AND data_type IN ('text', 'character varying', 'jsonb', 'json', 'ARRAY') ORDER BY 1, 2"
            )
        ).all()
    return [(t, c) for t, c in rows]


def scan_database(engine: Engine, needles: PrivacyNeedles) -> list[PrivacyFinding]:
    """Every text, JSON and array column of every table, as text."""
    found: list[PrivacyFinding] = []
    with engine.connect() as conn:
        for table, column in text_columns(engine):  # names come from the catalog, not input
            values = conn.execute(
                text(f'SELECT "{column}"::text FROM "{table}" WHERE "{column}" IS NOT NULL')
            )
            for (value,) in values:
                found.extend(scan_text(f"{table}.{column}", value, needles))
    return found


def scrub(engine: Engine) -> None:
    with engine.begin() as conn:
        for sql in SCRUB_SQL:
            conn.execute(text(sql))
