"""Data for the public demo: API snapshots and the one-command database seed.

`filinglens demo snapshot` runs the real company endpoint in-process for every company and
stores each response in `api_snapshots`. The demo API serves those, so it never calls SEC and
never parses SEC's largest JSON files on a 0.1-CPU instance.

`filinglens demo seed` copies the local database (already ingested and classified for free)
into the demo database (Neon):

1. migrate the local database (so it has `api_snapshots`) and rebuild the snapshots;
2. `pg_dump` it (custom format) with the PostgreSQL client bundled with `pgserver`;
3. `CREATE EXTENSION IF NOT EXISTS vector` on the target, then `pg_restore --clean` the dump
   in one transaction, skipping the extension's own entries (a hosted database's role may not
   own the extension, and the target creates it itself);
4. compare row counts table by table and report the database size against Neon's free limit.

Connection details go to the PostgreSQL tools as `PG*` environment variables, never as
command-line arguments, so passwords don't show up in process listings.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, delete, text
from sqlalchemy.engine import make_url

COMPANY_PATH = "/api/companies/{ticker}"
NEON_FREE_STORAGE_BYTES = 1024**3  # Neon Free: 1 GB per project (checked 2026-12-03)
DUMP_FILE = Path("data/demo-seed.dump")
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


def build_snapshots(get: Callable[[str], Any], tickers: Iterable[str]) -> dict[str, dict[str, Any]]:
    """`get(path)` returns an HTTP response (a TestClient over the *live*, non-demo app).
    Any failure stops the build, so the demo never ships a partial snapshot."""
    bodies: dict[str, dict[str, Any]] = {}
    for ticker in tickers:
        path = company_path(ticker)
        response = get(path)
        if response.status_code != 200:
            raise RuntimeError(f"{path} returned {response.status_code}: {response.text[:300]}")
        bodies[path] = response.json()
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


def restore_list(toc: str) -> str:
    """pg_restore's table of contents without the extension entries (`EXTENSION`, and the
    `COMMENT` on it, which only the extension's owner may set)."""
    return "".join(line for line in toc.splitlines(keepends=True) if " EXTENSION " not in line)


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


def restore(dump_file: Path, target_url: str) -> None:
    env = libpq_env(target_url)
    toc = _run([pg_tool("pg_restore"), "--list", str(dump_file)], env)
    listing = dump_file.with_suffix(".list")
    listing.write_text(restore_list(toc), encoding="utf-8")
    _run(
        [
            pg_tool("pg_restore"),
            "--clean",
            "--if-exists",
            "--no-owner",
            "--no-privileges",
            "--single-transaction",  # all or nothing
            "--exit-on-error",
            f"--use-list={listing}",
            f"--dbname={env['PGDATABASE']}",  # host, user and password come from PG* variables
            str(dump_file),
        ],
        env,
    )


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
