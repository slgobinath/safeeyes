# SPDX-License-Identifier: GPL-3.0-or-later

import datetime
import gettext
from unittest import mock

import pytest

from safeeyes import safeeyes
from safeeyes.plugins.trayicon import plugin as tray


@pytest.mark.parametrize("retry_tray", [False, True])
def test_resume_updates_break_time_after_startup(monkeypatch, time_machine, retry_tray):
    time_machine.move_to(datetime.datetime(2025, 1, 1, 10, 5), tick=False)
    app = safeeyes.SafeEyes(gettext.NullTranslations())
    config = {
        "short_break_interval": 20,
        "short_break_duration": 15,
        "short_breaks": [{"name": "Rest"}],
        "long_break_interval": 60,
        "long_breaks": [{"name": "Long rest"}],
        "long_break_duration": 60,
        "postpone_duration": 5,
    }
    plugins = mock.Mock()
    plugins.needs_retry.return_value = retry_tray
    plugins.get_retryable_error.return_value = None
    proxy = mock.Mock()
    monkeypatch.setattr(safeeyes.Gtk.Application, "do_startup", mock.Mock())
    monkeypatch.setattr(app, "_initialize_styles", mock.Mock())
    monkeypatch.setattr(app, "hold", mock.Mock())
    monkeypatch.setattr(safeeyes.atexit, "register", mock.Mock())
    monkeypatch.setattr(safeeyes.Config, "load", lambda: config)
    monkeypatch.setattr(safeeyes, "BreakScreen", mock.Mock())
    monkeypatch.setattr(safeeyes, "PluginManager", lambda: plugins)
    monkeypatch.setattr(safeeyes.Gio.DBusProxy, "new_for_bus_sync", lambda **kw: proxy)
    monkeypatch.setattr(safeeyes.GLib, "timeout_add_seconds", mock.Mock(return_value=1))
    monkeypatch.setattr(safeeyes.GLib, "source_remove", mock.Mock())

    service = mock.Mock()
    monkeypatch.setattr(tray.Gio, "dbus_address_get_for_bus_sync", mock.Mock())
    monkeypatch.setattr(tray.Gio.DBusConnection, "new_for_address_sync", mock.Mock())
    monkeypatch.setattr(
        tray, "StatusNotifierItemService", mock.Mock(return_value=service)
    )
    monkeypatch.setattr(tray.utility, "format_time", lambda dt: dt.strftime("%H:%M"))

    def init_tray(ctx, config):
        icon = tray.TrayIcon(ctx, {"allow_disabling": False, "show_time_in_tray": True})
        plugins.start.side_effect = icon.enable_ui
        plugins.stop.side_effect = icon.disable_ui
        plugins.update_next_break.side_effect = lambda obj, dt: icon.next_break_time(dt)

    plugins.init.side_effect = init_tray
    app.do_startup()
    if retry_tray:
        app._retry_errored_plugins()

    proxy.connect.assert_called_once_with("g-signal", app.handle_suspend_signal)
    signal = proxy.connect.call_args.args[1]
    before = app.safe_eyes_core.get_break_time()
    assert before is not None
    before_long = app.safe_eyes_core.get_break_time(safeeyes.BreakType.LONG_BREAK)
    assert before_long is not None
    signal(proxy, None, "PrepareForSleep", (True,))
    sleep = datetime.timedelta(minutes=30)
    service.reset_mock()
    time_machine.shift(sleep)
    signal(proxy, None, "PrepareForSleep", (False,))

    short = (before + sleep).strftime("%H:%M")
    long = (before_long + sleep).strftime("%H:%M")
    service.set_items.assert_called_once()
    items = service.set_items.call_args.args[0]
    assert items[0]["label"] == f"Next breaks at {short}/{long}"
    service.set_tooltip.assert_called_once_with("Safe Eyes", short)
