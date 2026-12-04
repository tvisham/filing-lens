"""DEMO_MODE=true: nothing can call a paid API or change data, and the API is rate-limited.

Paid paths are blocked at the three places every Claude call goes through (agent
`run_scenario`, `Classifier`, `Judge`) and again at the CLI entry points; the web API is
read-only with GET-only CORS and a per-IP limit.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from filinglens.agent.runner import run_scenario
from filinglens.agent.scenarios import SCENARIOS
from filinglens.api import ratelimit
from filinglens.api.app import DEMO_RATE_LIMIT_PER_MINUTE, Backend, create_app
from filinglens.api.ratelimit import RateLimiter
from filinglens.config import Universe
from filinglens.demo import DemoModeError, demo_mode
from filinglens.evals.judge import Judge
from filinglens.mcp_server import tools
from filinglens.risk.classify import Classifier
from filinglens.settings import Settings, get_settings
from helpers import UA, mock_sec_client

WEB = "https://filinglens.vercel.app"
DECISION = {"decision": "approve", "reviewer": "visitor", "reason": "looks fine"}


@pytest.fixture()
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture()
def demo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_MODE", "true")


class Untouchable:
    """A stand-in Anthropic client: any use of it fails the test."""

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"LLM client used in demo mode: .{name}")


# -- the flag ------------------------------------------------------------------------------


def test_flag_comes_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    assert demo_mode() is False  # conftest turns it off for every test
    monkeypatch.setenv("DEMO_MODE", "true")
    assert demo_mode() is True


# -- paid paths ----------------------------------------------------------------------------


@pytest.mark.anyio
@pytest.mark.parametrize("name", sorted(SCENARIOS))
async def test_every_agent_scenario_is_blocked_before_the_sdk_is_called(
    demo: None, name: str, tmp_path: Path
) -> None:
    prompts: list[str] = []

    async def query_fn(*, prompt: str, options: Any) -> AsyncIterator[Any]:
        prompts.append(prompt)
        yield None

    settings = Settings(sec_user_agent=UA, _env_file=None)  # type: ignore[call-arg]
    with pytest.raises(DemoModeError, match="read-only demo"):
        await run_scenario(name, "AAPL", settings=settings, project_root=tmp_path, query_fn=query_fn)
    assert prompts == []


def test_claude_classifier_and_judge_refuse_to_start(demo: None) -> None:
    with pytest.raises(DemoModeError):
        Classifier(Untouchable(), model="claude-opus-5-5")
    with pytest.raises(DemoModeError):
        Judge(Untouchable(), model="claude-opus-5-5")


def test_classifier_and_judge_still_start_outside_demo_mode() -> None:
    Classifier(Untouchable(), model="claude-opus-5-5")  # the constructor doesn't touch the client
    Judge(Untouchable(), model="claude-opus-5-5")


@pytest.mark.parametrize(
    "args",
    [
        ["agent", "profile", "AAPL", "--no-db"],
        ["agent", "ask", "What are Apple's main risks?", "--no-db"],
        ["eval", "run", "--suite", "full", "--yes", "--no-db"],
    ],
)
def test_paid_cli_commands_exit_with_a_clear_message(
    demo: None, monkeypatch: pytest.MonkeyPatch, args: list[str]
) -> None:
    from filinglens.cli import main

    monkeypatch.setenv("SEC_USER_AGENT", UA)
    get_settings.cache_clear()
    try:
        result = CliRunner().invoke(main, args)
    finally:
        get_settings.cache_clear()
    assert result.exit_code == 1, result.output
    assert "read-only demo" in result.output + result.stderr
    assert not isinstance(result.exception, AssertionError)  # nothing reached an LLM client


# -- web API -------------------------------------------------------------------------------


def _ctx_factory(tmp_path: Path) -> Callable[[], tools.ToolContext]:
    def ctx() -> tools.ToolContext:
        return tools.ToolContext(
            client=mock_sec_client(tmp_path, {}),
            universe=Universe.model_validate({"sectors": {"tech": ["EXMP"]}}),
        )

    return ctx


def _app(
    tmp_path: Path, *, demo_mode: bool = True, per_minute: int | None = None, ip_header: str | None = None
) -> TestClient:
    backend = Backend(_ctx_factory(tmp_path), None, api_token="s3cret", reports_dir=tmp_path)
    return TestClient(
        create_app(
            backend, [WEB], demo_mode=demo_mode, rate_limit_per_minute=per_minute, client_ip_header=ip_header
        )
    )


@pytest.fixture()
def demo_api(tmp_path: Path) -> TestClient:
    return _app(tmp_path)


def test_reads_still_work(demo_api: TestClient) -> None:
    assert demo_api.get("/api/health").json()["demo"] is True
    assert demo_api.get("/api/companies").json() == [{"ticker": "EXMP", "sector": "tech"}]


def test_review_decisions_are_refused_even_with_the_token(demo_api: TestClient) -> None:
    url = "/api/review/1/decision"
    assert demo_api.post(url, json=DECISION).status_code == 403
    response = demo_api.post(url, json=DECISION, headers={"X-API-Token": "s3cret"})
    assert response.status_code == 403
    assert response.json()["detail"] == "the public demo is read-only"


def test_the_only_write_route_is_blocked(demo_api: TestClient) -> None:
    """Fails when someone adds a write endpoint, so its demo behaviour gets decided on purpose."""
    writes = sorted(
        (method, route.path)
        for route in demo_api.app.routes  # type: ignore[attr-defined]
        if isinstance(route, APIRoute)
        for method in route.methods - {"GET", "HEAD"}
    )
    assert writes == [("POST", "/api/review/{review_id}/decision")]
    for method, path in writes:
        response = demo_api.request(
            method, path.replace("{review_id}", "1"), json=DECISION, headers={"X-API-Token": "s3cret"}
        )
        assert response.status_code == 403


def test_cors_allows_the_web_origin_and_get_only(demo_api: TestClient) -> None:
    get = demo_api.options("/api/companies", headers={"Origin": WEB, "Access-Control-Request-Method": "GET"})
    assert get.headers.get("access-control-allow-origin") == WEB
    post = demo_api.options(
        "/api/review/1/decision", headers={"Origin": WEB, "Access-Control-Request-Method": "POST"}
    )
    assert post.status_code == 400 and "POST" not in post.headers.get("access-control-allow-methods", "")
    other = demo_api.options(
        "/api/companies", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"}
    )
    assert "access-control-allow-origin" not in other.headers


def test_rate_limit_returns_429_with_retry_after_and_cors_headers(tmp_path: Path) -> None:
    api = _app(tmp_path, per_minute=3)
    headers = {"Origin": WEB}
    assert [api.get("/api/health", headers=headers).status_code for _ in range(3)] == [200] * 3
    preflight = api.options("/api/health", headers={"Origin": WEB, "Access-Control-Request-Method": "GET"})
    assert preflight.status_code == 200  # preflights are not counted or blocked
    limited = api.get("/api/health", headers=headers)
    assert limited.status_code == 429
    assert 1 <= int(limited.headers["retry-after"]) <= 60
    assert limited.headers.get("access-control-allow-origin") == WEB  # the browser can read the 429


def test_demo_mode_defaults_to_120_per_minute(tmp_path: Path) -> None:
    api = _app(tmp_path)
    codes = [api.get("/api/health").status_code for _ in range(DEMO_RATE_LIMIT_PER_MINUTE + 1)]
    assert DEMO_RATE_LIMIT_PER_MINUTE == 120
    assert codes[:-1] == [200] * DEMO_RATE_LIMIT_PER_MINUTE and codes[-1] == 429


def test_no_limit_outside_demo_mode_unless_configured(tmp_path: Path) -> None:
    api = _app(tmp_path, demo_mode=False)
    assert {api.get("/api/health").status_code for _ in range(DEMO_RATE_LIMIT_PER_MINUTE + 5)} == {200}


# -- rate limiter --------------------------------------------------------------------------


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_limiter_counts_per_key_and_resets_each_minute() -> None:
    clock = Clock()
    limiter = RateLimiter(2, clock=clock)
    assert limiter.check("a") is None and limiter.check("a") is None
    clock.now += 10
    assert limiter.check("a") == 50  # seconds until a's window ends
    assert limiter.check("b") is None  # other clients are unaffected
    clock.now += 50
    assert limiter.check("a") is None


def test_limiter_forgets_stale_clients(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ratelimit, "MAX_KEYS", 2)
    clock = Clock()
    limiter = RateLimiter(5, clock=clock)
    limiter.check("a")
    limiter.check("b")
    clock.now += 61
    limiter.check("c")
    assert set(limiter._windows) == {"c"}


def test_limiter_rejects_a_zero_limit() -> None:
    with pytest.raises(ValueError):
        RateLimiter(0)


# -- liveness and the rate-limit key behind a proxy ---------------------------------------


def test_liveness_needs_no_backend_and_is_never_rate_limited() -> None:
    def no_backend() -> tools.ToolContext:
        raise AssertionError("/health must not build the tool context (SEC client, database)")

    api = TestClient(create_app(Backend(no_backend, None), demo_mode=True, rate_limit_per_minute=1))
    assert [api.get("/health").json() for _ in range(5)] == [{"ok": True, "demo": True}] * 5


def test_forwarded_for_never_buys_a_new_bucket(tmp_path: Path) -> None:
    """Render appends to X-Forwarded-For, so its leftmost entries are visitor-controlled."""
    api = _app(tmp_path, per_minute=2, ip_header="CF-Connecting-IP")
    codes = [
        api.get("/api/companies", headers={"X-Forwarded-For": f"203.0.113.{i}"}).status_code for i in range(3)
    ]
    assert codes == [200, 200, 429]


def test_edge_header_is_the_key_when_configured(tmp_path: Path) -> None:
    api = _app(tmp_path, per_minute=2, ip_header="CF-Connecting-IP")
    a, b = {"CF-Connecting-IP": "198.51.100.1"}, {"CF-Connecting-IP": "198.51.100.2"}
    assert [api.get("/api/companies", headers=a).status_code for _ in range(3)] == [200, 200, 429]
    assert api.get("/api/companies", headers=b).status_code == 200  # another visitor, own bucket
    # Requests without the header (e.g. Render's health checks) share the peer's bucket.
    assert [api.get("/api/companies").status_code for _ in range(3)] == [200, 200, 429]


def test_edge_header_is_ignored_unless_configured(tmp_path: Path) -> None:
    api = _app(tmp_path, per_minute=2)
    codes = [
        api.get("/api/companies", headers={"CF-Connecting-IP": f"198.51.100.{i}"}).status_code
        for i in range(3)
    ]
    assert codes == [200, 200, 429]  # keyed by the TCP peer
