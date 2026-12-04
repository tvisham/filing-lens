"""Public read-only demo mode (`DEMO_MODE=true`).

In demo mode nothing may spend money or change data. Every path that calls Claude goes through
one of three constructors or entry points (`run_scenario`, `Classifier`, `Judge`), and each calls
`ensure_paid_calls_allowed()` first, so the check holds for the API, the CLI and the evals alike,
even if someone runs a command on the demo server. The web API adds its own read-only rules.

The flag is read from the environment on every call (no caching) so tests can toggle it.
"""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class DemoModeError(RuntimeError):
    """Raised when demo mode blocks a paid or state-changing operation."""


class _DemoSettings(BaseSettings):
    """Just the flag, so checking it doesn't require SEC or database settings."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    demo_mode: bool = False


def demo_mode() -> bool:
    return _DemoSettings().demo_mode


def ensure_paid_calls_allowed(what: str) -> None:
    """Raise before `what` (an LLM call or agent run) can create a client or send a request."""
    if demo_mode():
        raise DemoModeError(
            f"{what} is disabled in the read-only demo (DEMO_MODE=true): it would call a paid API"
        )
