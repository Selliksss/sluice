"""Two failure modes that only show up in an unattended run.

Neither of these is reachable from a unit test of the happy path: one needs the
process to die mid-write, the other needs the provider to fail, and in both cases
the damage is done before anything notices. They are pinned here so the fixes
cannot quietly regress.
"""
import json
from pathlib import Path

import pytest

from sluice import atomic
from sluice.llm import LLM


# -- state writes -----------------------------------------------------------

def test_a_write_produces_valid_json_and_leaves_no_temp_file(tmp_path):
    target = tmp_path / "state.json"
    atomic.write_json(target, {"spent": 12.5, "pending": []})
    assert json.loads(target.read_text()) == {"spent": 12.5, "pending": []}
    assert list(tmp_path.glob("*.tmp")) == []


def test_an_interrupted_write_leaves_the_previous_contents_intact(tmp_path, monkeypatch):
    """The old code truncated in place, so a crash mid-write lost the old file
    *and* failed to produce the new one - which is how a state file ends up
    empty rather than stale, and the next run dies parsing its own state."""
    target = tmp_path / "state.json"
    atomic.write_json(target, {"spent": 10.0})
    before = target.read_text()

    def explode(*_a, **_kw):
        raise KeyboardInterrupt("interrupted")

    monkeypatch.setattr(atomic.json, "dumps", explode)
    with pytest.raises(KeyboardInterrupt):
        atomic.write_json(target, {"spent": 999.0})

    monkeypatch.undo()
    assert target.read_text() == before, "the old state must survive a failed write"
    assert json.loads(target.read_text()) == {"spent": 10.0}


def test_an_overwrite_replaces_rather_than_appends(tmp_path):
    target = tmp_path / "state.json"
    atomic.write_json(target, {"a": 1})
    atomic.write_json(target, {"b": 2})
    assert json.loads(target.read_text()) == {"b": 2}


# -- provider failures ------------------------------------------------------

class FakeResponse:
    def __init__(self, status, body=None):
        self.status_code = status
        self.text = json.dumps(body or {})
        self._body = body or {}

    def json(self):
        return self._body


def _llm():
    class Cfg:
        model, api_base, api_key = "m", "http://127.0.0.1:9/v1", "k"
    return LLM(Cfg())


def test_a_transient_429_is_retried_then_succeeds(monkeypatch):
    """One 429 used to kill an overnight run outright."""
    calls = []
    replies = [FakeResponse(429, {"error": "slow down"}),
               FakeResponse(200, {"choices": [{"message": {"content": "ok"}}]})]

    def fake_post(*_a, **_kw):
        calls.append(1)
        return replies[len(calls) - 1]

    monkeypatch.setattr("sluice.llm.requests.post", fake_post)
    monkeypatch.setattr("sluice.llm.time.sleep", lambda _s: None)

    out = _llm().chat([{"role": "user", "content": "hi"}])
    assert out["content"] == "ok"
    assert len(calls) == 2, "it should have tried twice"


def test_a_500_is_retried(monkeypatch):
    calls = []
    replies = [FakeResponse(503), FakeResponse(200, {"choices": [{"message": {"content": "ok"}}]})]

    def fake_post(*_a, **_kw):
        calls.append(1)
        return replies[len(calls) - 1]

    monkeypatch.setattr("sluice.llm.requests.post", fake_post)
    monkeypatch.setattr("sluice.llm.time.sleep", lambda _s: None)
    assert _llm().chat([])["content"] == "ok"
    assert len(calls) == 2


def test_a_400_is_not_retried(monkeypatch):
    """A bad request will never become a good one; retrying it just wastes the
    window and hides the real error."""
    calls = []

    def fake_post(*_a, **_kw):
        calls.append(1)
        return FakeResponse(400, {"error": "bad model"})

    monkeypatch.setattr("sluice.llm.requests.post", fake_post)
    monkeypatch.setattr("sluice.llm.time.sleep", lambda _s: None)

    with pytest.raises(RuntimeError, match="400"):
        _llm().chat([])
    assert len(calls) == 1, "a 400 must not be retried"


def test_a_persistent_429_gives_up_rather_than_looping(monkeypatch):
    calls = []

    def fake_post(*_a, **_kw):
        calls.append(1)
        return FakeResponse(429, {"error": "still slow"})

    monkeypatch.setattr("sluice.llm.requests.post", fake_post)
    monkeypatch.setattr("sluice.llm.time.sleep", lambda _s: None)

    with pytest.raises(RuntimeError, match="429"):
        _llm().chat([])
    assert len(calls) == LLM.RETRIES, "it must stop after the configured attempts"


def test_the_backoff_grows(monkeypatch):
    """Retrying in a tight loop turns a rate limit into a hammering."""
    slept = []
    monkeypatch.setattr("sluice.llm.time.sleep", lambda s: slept.append(s))
    monkeypatch.setattr("sluice.llm.requests.post",
                        lambda *_a, **_kw: FakeResponse(429))
    with pytest.raises(RuntimeError):
        _llm().chat([])
    assert slept == sorted(slept) and len(set(slept)) > 1, f"expected a growing backoff, got {slept}"
