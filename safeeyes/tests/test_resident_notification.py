# SPDX-License-Identifier: GPL-3.0-or-later

import datetime
from unittest import mock

import pytest

from safeeyes import utility
from safeeyes.model import PluginDependency
from safeeyes.plugins.trayicon import dependency_checker
from safeeyes.plugins.trayicon import plugin as tray
from safeeyes.plugins.trayicon import resident_notification

TRAY_CONFIG = utility.load_json(utility.SYSTEM_PLUGINS_DIR + "/trayicon/config.json")


@pytest.fixture
def notify(monkeypatch):
    """Replace libnotify, and show notifications without waiting."""
    notify = mock.MagicMock()
    notify.get_server_caps.return_value = ["actions"]
    glib = mock.MagicMock(wraps=resident_notification.GLib)
    glib.timeout_add.side_effect = lambda _delay, callback: callback() or None
    monkeypatch.setattr(resident_notification, "Notify", notify)
    monkeypatch.setattr(resident_notification, "GLib", glib)
    monkeypatch.setattr(tray, "tray_icon", None)
    return notify


@pytest.mark.parametrize("desktop", utility.MOBILE_ENVIRONMENTS)
def test_mobile_uses_notification_without_waiting_for_a_tray(monkeypatch, desktop):
    monkeypatch.setattr(utility, "desktop_environment", lambda: desktop)
    dbus = mock.Mock()
    monkeypatch.setattr(dependency_checker.Gio, "DBusProxy", dbus)

    assert dependency_checker.validate({}, {}) is None
    dbus.new_for_bus_sync.assert_not_called()
    assert utility.is_plugin_mandatory(TRAY_CONFIG)


def test_desktop_still_needs_a_tray(monkeypatch):
    monkeypatch.setattr(utility, "desktop_environment", lambda: "gnome")
    dbus = mock.Mock()
    dbus.new_for_bus_sync.return_value.NameHasOwner.return_value = False
    monkeypatch.setattr(dependency_checker.Gio, "DBusProxy", dbus)

    error = dependency_checker.validate({}, {})
    assert isinstance(error, PluginDependency)
    assert error.retryable
    assert not utility.is_plugin_mandatory(TRAY_CONFIG)


def test_notification_shows_new_break_time_after_suspend(monkeypatch, notify):
    monkeypatch.setattr(tray.utility, "format_time", lambda dt: dt.strftime("%H:%M"))
    before = datetime.datetime(2025, 1, 1, 10, 25)
    after = datetime.datetime(2025, 1, 1, 10, 55)
    context = mock.MagicMock(desktop="phosh")
    next_break = {"time": before}
    context.api.get_break_time.side_effect = lambda break_type=None: (
        None if break_type else next_break["time"]
    )

    tray.init(context, {}, {"allow_disabling": True, "disable_options": []})
    update = notify.Notification.new.return_value.update
    tray.update_next_break(None, before)
    assert update.call_args.args[1] == "Next break at 10:25"

    tray.on_stop()
    next_break["time"] = after
    # The core publishes the new time before the plugins are started again
    tray.update_next_break(None, after)
    tray.on_start()
    assert update.call_args.args[1] == "Next break at 10:55"

    tray.on_exit()
    notify.Notification.new.return_value.close.assert_called_once_with()
    assert tray.tray_icon is None


@pytest.mark.parametrize(
    ("reason", "reopens"),
    [("EXPIRED", False), ("DISMISSED", True), ("API_REQUEST", True)],
)
def test_notification_reopens_when_closed_by_the_user(notify, reason, reopens):
    # Phosh reports a swipe as API_REQUEST, and "clear all" as DISMISSED
    notify.Notification.new.side_effect = lambda *_args: mock.MagicMock()
    context = mock.MagicMock(desktop="phosh")
    service = resident_notification.NotificationService(context, [{"label": "text"}])
    service.refresh()
    shown = service.notification
    shown.get_closed_reason.return_value = getattr(notify.ClosedReason, reason)

    service._on_closed(shown)
    assert (service.notification is not None) == reopens


def test_notification_closed_by_safe_eyes_stays_closed(notify):
    context = mock.MagicMock(desktop="phosh")
    service = resident_notification.NotificationService(context, [{"label": "text"}])
    service.refresh()
    shown = service.notification
    shown.get_closed_reason.return_value = notify.ClosedReason.API_REQUEST

    service.unregister()
    service._on_closed(shown)
    assert service.notification is None


def test_removed_plugin_does_not_duplicate_the_next_one(monkeypatch, tmp_path):
    monkeypatch.setattr(utility, "USER_PLUGINS_DIR", str(tmp_path))
    config = utility.load_json(utility.SYSTEM_CONFIG_FILE_PATH)
    ids = [plugin["id"] for plugin in config["plugins"]]
    config["plugins"].insert(2, {"id": "residentnotification", "enabled": False})

    utility.merge_plugins(config)
    assert [plugin["id"] for plugin in config["plugins"]] == ids
