"""Demo data: snapshot building, the seed's helpers, and an API image without torch.
The database round trip (store, serve, as_of) is in tests/db/test_repository.py."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from filinglens import demo_data as dd
from filinglens.api.app import Backend, CompanyDetail, create_app
from filinglens.db.localdb import resolve
from helpers import UA, load_fixture

ROOT = Path(__file__).resolve().parents[2]
NEON = "postgresql://alice:s3cr%40t@ep-cool-1.us-east-2.aws.neon.tech/neondb?sslmode=require&channel_binding=require"


def test_recorded_company_fixture_matches_the_api_schema() -> None:
    """The DB test serves this body; re-record it if CompanyDetail changes."""
    CompanyDetail.model_validate(load_fixture("company_detail_exmp.json"))


# -- URLs ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("postgresql://u:p@h/db?sslmode=require", "postgresql+psycopg://u:p@h/db?sslmode=require"),
        ("postgres://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
        ("postgresql+psycopg://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
    ],
)
def test_plain_postgres_urls_get_the_installed_driver(url: str, expected: str) -> None:
    assert resolve(url) == expected


def test_libpq_env_carries_the_password_outside_the_command_line() -> None:
    env = dd.libpq_env(resolve(NEON))
    assert env == {
        "PGHOST": "ep-cool-1.us-east-2.aws.neon.tech",
        "PGPORT": "5432",
        "PGDATABASE": "neondb",
        "PGUSER": "alice",
        "PGPASSWORD": "s3cr@t",  # percent-decoded
        "PGSSLMODE": "require",
        "PGCHANNELBINDING": "require",
    }
    assert dd.describe(NEON) == "ep-cool-1.us-east-2.aws.neon.tech/neondb"  # no password in messages


def test_libpq_env_needs_a_host_and_database() -> None:
    with pytest.raises(ValueError):
        dd.libpq_env("postgresql+psycopg:///")


def test_same_database_compares_host_port_and_name() -> None:
    assert dd.same_database("postgresql://a@h:5432/db", "postgresql+psycopg://b:x@h/db")
    assert not dd.same_database("postgresql://a@h/db", "postgresql://a@h/other")
    assert not dd.same_database("postgresql://a@h:5433/db", "postgresql://a@h/db")


def test_restore_list_skips_the_extension_entries() -> None:
    toc = (
        ";\n; Archive created at 2026-12-03\n"
        "3; 3079 16386 EXTENSION - vector \n"
        "4425; 0 0 COMMENT - EXTENSION vector \n"
        "225; 1259 16400 TABLE public companies postgres\n"
        "4410; 0 16400 TABLE DATA public companies postgres\n"
    )
    kept = dd.restore_list(toc)
    assert "EXTENSION" not in kept
    assert "TABLE public companies" in kept and "TABLE DATA public companies" in kept


def test_seed_tables_are_every_model_table() -> None:
    from filinglens.db.models import Base

    assert set(dd.TABLES) == set(Base.metadata.tables) | {"alembic_version"}


# -- snapshots -----------------------------------------------------------------------------


def test_build_snapshots_keys_by_api_path() -> None:
    def get(path: str) -> Any:
        return SimpleNamespace(status_code=200, json=lambda: {"path": path}, text="")

    assert dd.build_snapshots(get, ["aapl", "JPM"]) == {
        "/api/companies/AAPL": {"path": "/api/companies/AAPL"},
        "/api/companies/JPM": {"path": "/api/companies/JPM"},
    }


def test_build_snapshots_stops_on_any_failure() -> None:
    responses = {"/api/companies/AAPL": 200, "/api/companies/JPM": 502}

    def get(path: str) -> Any:
        return SimpleNamespace(status_code=responses[path], json=dict, text="SEC unavailable")

    with pytest.raises(RuntimeError, match="JPM returned 502"):
        dd.build_snapshots(get, ["AAPL", "JPM"])


def test_demo_company_page_needs_the_database() -> None:
    api = TestClient(create_app(Backend(lambda: None, None), demo_mode=True))  # type: ignore[arg-type, return-value]
    response = api.get("/api/companies/AAPL")
    assert response.status_code == 503  # no SEC fallback in the demo


# -- image without torch -------------------------------------------------------------------


def test_the_api_runs_without_torch_or_sentence_transformers() -> None:
    """The Docker image leaves the embeddings extra out (512 MB instance); prove the API
    never imports it. Run in a fresh interpreter, where those modules are made unimportable."""
    code = textwrap.dedent(
        """
        import sys
        for name in ("torch", "sentence_transformers", "transformers"):
            sys.modules[name] = None  # any import of them now raises ImportError
        from fastapi.testclient import TestClient
        from filinglens.api.app import default_app
        client = TestClient(default_app())
        assert client.get("/api/health").json()["demo"] is True
        assert client.get("/api/companies").status_code == 200
        loaded = [m for m, mod in sys.modules.items() if mod is not None]
        assert not any(m.startswith(("torch", "sentence_transformers")) for m in loaded)
        print("ok")
        """
    )
    env = {**os.environ, "SEC_USER_AGENT": UA, "DEMO_MODE": "true", "DATABASE_URL": "", "PYTHONPATH": "src"}
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    assert result.stdout.strip().endswith("ok")
