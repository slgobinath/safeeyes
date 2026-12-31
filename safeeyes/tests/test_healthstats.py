# SPDX-License-Identifier: GPL-3.0-or-later

import datetime

import pytest
import time_machine

from safeeyes.plugins.healthstats import plugin as healthstats

NOW = datetime.datetime(2025, 3, 4, 15, 0, 0)

SAVED = {
    "breaks": 5,
    "skipped_breaks": 1,
    "screen_time": 7200,
    "total_breaks": 40,
    "total_skipped_breaks": 4,
    "total_screen_time": 50000,
    "total_resets": 3,
    "next_reset_time": "2025-03-05 00:00:00",
}


def init_plugin(monkeypatch, saved, plugin_config=None):
    """Initialize the plugin as after a restart of Safe Eyes."""
    monkeypatch.setattr(healthstats, "session", None)
    monkeypatch.setattr(healthstats, "next_reset_time", None)
    session = {"plugin": {}} if saved is None else {"plugin": {"healthstats": saved}}
    healthstats.init({"session": session}, {}, plugin_config or {})
    return session["plugin"]["healthstats"]


@pytest.fixture(autouse=True)
def frozen_time():
    with time_machine.travel(NOW, tick=False):
        yield


def test_statistics_survive_a_restart(monkeypatch):
    assert init_plugin(monkeypatch, SAVED.copy()) == SAVED


def test_reset_due_while_not_running(monkeypatch):
    saved = SAVED | {"next_reset_time": "2025-03-04 00:00:00"}

    assert init_plugin(monkeypatch, saved) == {
        "breaks": 0,
        "skipped_breaks": 0,
        "screen_time": 0,
        "total_breaks": 45,
        "total_skipped_breaks": 5,
        "total_screen_time": 57200,
        "total_resets": 4,
        "next_reset_time": "2025-03-05 00:00:00",
    }


def test_overdue_reset_without_data_is_not_counted(monkeypatch):
    saved = SAVED | {
        "breaks": 0,
        "skipped_breaks": 0,
        "screen_time": 0,
        "next_reset_time": "2025-03-04 00:00:00",
    }

    assert init_plugin(monkeypatch, saved) == saved | {
        "next_reset_time": "2025-03-05 00:00:00"
    }


def test_invalid_cron_expression_resets_only_once(monkeypatch):
    config = {"statistics_reset_cron": "not a cron expression"}
    saved = SAVED | {"next_reset_time": "2025-03-04 00:00:00"}

    session = init_plugin(monkeypatch, saved, config)
    assert session["total_resets"] == 4
    assert "next_reset_time" not in session

    session["breaks"] = 2
    session = init_plugin(monkeypatch, session.copy(), config)
    assert (session["breaks"], session["total_resets"]) == (2, 4)


@pytest.mark.parametrize("saved", [None, {"no_of_breaks": 7}])
def test_no_or_old_format_session_starts_at_zero(monkeypatch, saved):
    session = init_plugin(monkeypatch, saved)

    assert session.pop("next_reset_time") == "2025-03-05 00:00:00"
    assert set(session) == set(SAVED) - {"next_reset_time"}
    assert not any(session.values())
