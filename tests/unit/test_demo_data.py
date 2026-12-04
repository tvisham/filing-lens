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


def test_build_snapshots_adds_the_sentence_diff_of_each_changed_pair() -> None:
    company = {
        "changes": {
            "changes": [
                {"status": "new", "prior": None, "latest": {"factor_id": 7}},
                {"status": "changed", "prior": {"factor_id": 3}, "latest": {"factor_id": 9}},
            ]
        }
    }

    def get(path: str) -> Any:
        return SimpleNamespace(
            status_code=200, json=lambda: company if path.count("/") == 3 else {"p": path}, text=""
        )

    assert list(dd.build_snapshots(get, ["exmp"])) == ["/api/companies/EXMP", "/api/companies/EXMP/changes/9"]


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


# -- privacy guard -------------------------------------------------------------------------

NL, BS = chr(10), chr(92)
FAKE_UA = "FilingLens Jane Quixote jane.quixote42@example.com"


def test_restore_list_can_leave_out_a_tables_rows() -> None:
    toc = NL.join(
        [
            "230; 1259 16500 TABLE public audit_log postgres",
            "4420; 0 16500 TABLE DATA public audit_log postgres",
            "4410; 0 16400 TABLE DATA public companies postgres",
            "4600; 2620 16510 TRIGGER public audit_log audit_log_append_only postgres",
        ]
    )
    kept = dd.restore_list(toc, exclude_data=["audit_log"])
    assert "TABLE DATA public audit_log" not in kept
    assert "TABLE public audit_log" in kept and "TRIGGER public audit_log" in kept
    assert "TABLE DATA public companies" in kept


def test_privacy_needles_come_from_the_user_agent_but_not_its_domain() -> None:
    needles = dd.PrivacyNeedles.from_user_agent(FAKE_UA)
    assert needles.user_agent == FAKE_UA.lower()
    assert set(needles.names) == {"jane", "quixote"}  # not filinglens, example or com


def test_placeholder_user_agent_has_no_name_needles() -> None:
    assert dd.PrivacyNeedles.from_user_agent("FilingLens Your Name your.name@example.com").names == ()


@pytest.mark.parametrize(
    ("value", "kind"),
    [
        ("requested with " + FAKE_UA, "user agent"),
        ("contact jane.quixote42@example.com", "email address"),
        ("ir@company.example.org for questions", "email address"),
        ('{"reviewer": "Quixote"}', "name"),
        ("C:" + BS + "Users" + BS + "someone" + BS + "FilingLens" + BS + "data", "local path"),
        ("loaded /home/runner/work/data.json", "local path"),
    ],
)
def test_scan_text_finds_private_values(value: str, kind: str) -> None:
    needles = dd.PrivacyNeedles.from_user_agent(FAKE_UA)
    found = dd.scan_text("t.c", value, needles)
    assert kind in {f.kind for f in found}
    assert all("<MATCH>" in f.sample for f in found)


def test_scan_text_ignores_ordinary_filing_text() -> None:
    needles = dd.PrivacyNeedles.from_user_agent(FAKE_UA)
    text = (
        "Our outlook depends on Janet Quixotevich and other executives."
        + NL
        + "Changes in interest rates could adversely affect our results of operations."
    )
    assert dd.scan_text("risk_factors.text", text, needles) == []


def test_scan_masks_the_match_and_keeps_it_on_one_line() -> None:
    needles = dd.PrivacyNeedles.from_user_agent(FAKE_UA)
    (finding,) = dd.scan_text("t.c", "before" + NL + "Quixote" + NL + "after", needles)
    assert "Quixote" not in finding.sample and NL not in finding.sample
    assert str(finding).startswith("t.c: name: ")


def test_plain_sql_steps_pairs_copy_statements_with_their_rows() -> None:
    lines = [
        BS + "restrict abc123" + NL,
        "SET statement_timeout = 0;" + NL,
        "CREATE FUNCTION public.f() RETURNS trigger AS $$ BEGIN RETURN NULL; END $$ LANGUAGE plpgsql;" + NL,
        "COPY public.companies (id, ticker) FROM stdin;" + NL,
        "1" + chr(9) + "AAPL" + NL,
        "2" + chr(9) + "a" + BS + "nb" + NL,
        BS + "." + NL,
        "SELECT 1;" + NL,
        BS + "unrestrict abc123" + NL,
    ]
    steps = list(dd.plain_sql_steps(lines))
    assert [k for k, _ in steps] == ["sql", "copy:COPY public.companies (id, ticker) FROM stdin", "sql"]
    assert "$$ BEGIN RETURN NULL; END $$" in steps[0][1] and "restrict" not in steps[0][1]
    assert steps[1][1] == ["1" + chr(9) + "AAPL" + NL, "2" + chr(9) + "a" + BS + "nb" + NL]
    assert steps[2][1] == "SELECT 1;" + NL
