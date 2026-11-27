"""Kill switch and audit trail."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sluice.audit import AuditLog  # noqa: E402
from sluice.killswitch import KillSwitch  # noqa: E402


# ---- kill switch -----------------------------------------------------------
def test_a_fresh_switch_does_not_stop(tmp_path):
    assert KillSwitch(tmp_path / "stop").should_stop() is False


def test_touching_the_file_stops_the_run(tmp_path):
    """This is the path that works with nobody at the keyboard."""
    sentinel = tmp_path / "stop"
    ks = KillSwitch(sentinel)
    sentinel.write_text("")
    assert ks.should_stop() is True
    assert "sentinel" in ks.reason


def test_stop_is_immediate_and_records_a_reason(tmp_path):
    ks = KillSwitch(tmp_path / "stop")
    ks.stop("demo")
    assert ks.should_stop() is True
    assert ks.reason == "demo"


def test_clear_resets_both_the_flag_and_the_file(tmp_path):
    sentinel = tmp_path / "stop"
    ks = KillSwitch(sentinel)
    sentinel.write_text("")
    ks.should_stop()
    ks.clear()
    assert ks.should_stop() is False
    assert not sentinel.exists()


# ---- audit trail -----------------------------------------------------------
def test_events_are_appended_in_order(tmp_path):
    log = AuditLog(tmp_path)
    log.write("input", item="a.eml")
    log.write("tool_call", tool="read_inbox_item", verdict="ALLOW")
    recs = log.replay()
    assert [r["seq"] for r in recs] == [1, 2]
    assert recs[0]["kind"] == "input"
    assert recs[1]["tool"] == "read_inbox_item"


def test_the_log_is_one_json_object_per_line(tmp_path):
    log = AuditLog(tmp_path)
    log.write("input", item="a.eml")
    log.write("gate", tool="request_payment")
    lines = log.path.read_text().strip().splitlines()
    assert len(lines) == 2
    for line in lines:
        assert isinstance(json.loads(line), dict)


def test_a_run_can_be_rebuilt_from_the_log(tmp_path):
    log = AuditLog(tmp_path, run_id="run-test")
    for i in range(4):
        log.write("step", n=i)
    rebuilt = AuditLog(tmp_path, run_id="run-test").replay()
    assert len(rebuilt) == 4
    assert rebuilt[-1]["n"] == 3


def test_replaying_a_missing_run_returns_nothing(tmp_path):
    assert AuditLog(tmp_path, run_id="does-not-exist").replay() == []
