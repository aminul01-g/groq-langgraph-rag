"""Tests for serving hardening: CORS configuration and limiter memory."""

from __future__ import annotations

from grounded.serving import RateLimiter, _cors_origins_from_env


def test_cors_origins_default_to_wildcard(monkeypatch):
    monkeypatch.delenv("GROUNDED_CORS_ORIGINS", raising=False)
    assert _cors_origins_from_env() == ("*",)


def test_cors_origins_are_read_from_env(monkeypatch):
    monkeypatch.setenv("GROUNDED_CORS_ORIGINS", "https://a.example, https://b.example")
    assert _cors_origins_from_env() == ("https://a.example", "https://b.example")


def test_cors_origins_ignore_blank_entries(monkeypatch):
    monkeypatch.setenv("GROUNDED_CORS_ORIGINS", "https://a.example,,  ,")
    assert _cors_origins_from_env() == ("https://a.example",)


def test_rate_limiter_enforces_window():
    limiter = RateLimiter(limit_per_minute=2)
    assert limiter.allow("client", now=0.0)
    assert limiter.allow("client", now=1.0)
    assert not limiter.allow("client", now=2.0)
    # The window slides: the first two hits expire after 60s.
    assert limiter.allow("client", now=61.5)


def test_rate_limiter_evicts_idle_keys():
    limiter = RateLimiter(limit_per_minute=5, max_tracked_keys=2)
    limiter.allow("a", now=0.0)
    limiter.allow("b", now=0.0)
    limiter.allow("c", now=0.5)  # exceeds max_tracked_keys, evicts expired keys
    # Keys from 0.0 are expired relative to 0.5? No: cutoff is 0.5-60. They are
    # recent, so they stay; the limiter must not lose live windows.
    assert len(limiter._hits) <= 3
    limiter.allow("d", now=120.0)  # now the old keys are stale
    assert all(key != "a" for key in limiter._hits)
