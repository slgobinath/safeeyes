# Safe Eyes is a utility to remind you to take break frequently
# to protect your eyes from eye strain.

# Copyright (C) 2026 Archisman Panigrahi <apandada1@gmail.com>

# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.

# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.

# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <http://www.gnu.org/licenses/>.

import logging
import typing

import gi
from safeeyes import utility
from safeeyes.context import Context
from safeeyes.plugins.trayicon.plugin import TrayIcon
from safeeyes.translations import translate as _

gi.require_version("Gtk", "4.0")
gi.require_version("Notify", "0.7")
from gi.repository import GLib, Gtk, Notify

"""
Shows the tray icon menu as a notification, for shells without a system tray.
"""

ICON = "io.github.slgobinath.SafeEyes-enabled"
QUIT_ITEM_ID = 8
REFRESH_DEBOUNCE_MS = 300
RATE_LIMIT_RETRY_MS = 2000
REOPEN_DELAY_MS = 1000
MOBILE_NOTIFICATION_TIMEOUT_MS = 500

resident: typing.Optional["ResidentNotification"] = None
strict_break = False


class OptionsWindow(Gtk.Window):
    """Shows the tray menu items as a list of buttons."""

    def __init__(self) -> None:
        super().__init__(title="Safe Eyes " + _("Options"), hide_on_close=True)
        self.set_default_size(320, 420)
        self.scrolled = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.set_child(self.scrolled)

    def set_items(self, items: list[dict]) -> None:
        # The notification has its own quit button
        box = self._build_box([i for i in items if i["id"] != QUIT_ITEM_ID], 12)
        box.set_margin_top(12)
        box.set_margin_bottom(12)
        box.set_margin_start(12)
        box.set_margin_end(12)
        self.scrolled.set_child(box)

    def _build_box(self, items: list[dict], spacing: int) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
        for item in items:
            if not item.get("hidden", False):
                box.append(self._build_widget(item))
        return box

    def _build_widget(self, item: dict) -> Gtk.Widget:
        if item.get("type") == "separator":
            return Gtk.Separator()

        widget: Gtk.Widget
        if "children" in item:
            widget = Gtk.Expander(label=item["label"], expanded=True)
            widget.set_child(self._build_box(item["children"], 8))
        elif "callback" in item:
            widget = Gtk.Button(label=item["label"])
            widget.connect("clicked", lambda _button: item["callback"]())
        else:
            widget = Gtk.Label(label=item["label"], xalign=0, wrap=True)
        widget.set_sensitive(item.get("enabled", True))
        return widget


class NotificationService:
    """Replaces the StatusNotifierItemService of the tray icon."""

    last_activation_token = None

    def __init__(self, context: Context, items: list[dict]) -> None:
        self.context = context
        self.items = items
        self.is_mobile = context.desktop in utility.MOBILE_ENVIRONMENTS
        self.notification: typing.Optional[Notify.Notification] = None
        self.shown_text: typing.Optional[str] = None
        self.basic_mode = False
        self.timeout_id: typing.Optional[int] = None
        self.window: typing.Optional[OptionsWindow] = None
        Notify.init("safeeyes")

    def unregister(self) -> None:
        if self.timeout_id is not None:
            GLib.source_remove(self.timeout_id)
            self.timeout_id = None
        self._close()
        Notify.uninit()
        if self.window is not None:
            self.window.destroy()

    def set_items(self, items: list[dict]) -> None:
        self.items = items
        if self.window is not None:
            self.window.set_items(items)
        self.refresh()

    def set_icon(self, icon: str) -> None:
        pass

    def set_tooltip(self, title: str, description: str) -> None:
        pass

    def set_xayatanalabel(self, label: str) -> None:
        pass

    def refresh(self, delay_ms: int = REFRESH_DEBOUNCE_MS) -> None:
        """Show the notification soon, merging bursts of updates into one."""
        if self.timeout_id is not None:
            GLib.source_remove(self.timeout_id)
        self.timeout_id = GLib.timeout_add(delay_ms, self._show)

    def _show(self) -> bool:
        self.timeout_id = None
        text = self.items[0]["label"]
        if self.notification is None:
            self.notification = self._create_notification()
        elif text == self.shown_text:
            return GLib.SOURCE_REMOVE

        self.notification.update("Safe Eyes", text, ICON)
        try:
            self.notification.show()
            self.shown_text = text
        except GLib.Error as error:
            if "ExcessNotificationGeneration" in str(error):
                logging.warning("Resident notification rate-limited: %s", error)
                self.refresh(RATE_LIMIT_RETRY_MS)
            elif not self.basic_mode:
                logging.warning("Retrying with a basic notification: %s", error)
                self.basic_mode = True
                self._close()
                return self._show()
            else:
                logging.error("Failed to show the resident notification: %s", error)
        return GLib.SOURCE_REMOVE

    def _create_notification(self) -> Notify.Notification:
        notification = Notify.Notification.new("Safe Eyes", "", ICON)
        notification.connect("closed", self._on_closed)
        notification.set_hint(
            "desktop-entry", GLib.Variant("s", "io.github.slgobinath.SafeEyes")
        )
        if self.is_mobile or not self.basic_mode:
            notification.set_hint("resident", GLib.Variant("b", True))
            notification.set_timeout(
                MOBILE_NOTIFICATION_TIMEOUT_MS
                if self.is_mobile
                else Notify.EXPIRES_NEVER
            )
        if self.context.desktop == "phosh":
            notification.set_hint("x-phosh-fb-profile", GLib.Variant("s", "quiet"))
        if "actions" in Notify.get_server_caps():
            notification.add_action(
                "options", _("Options"), lambda *_args: self._show_options()
            )
            notification.add_action(
                "quit", _("Quit"), lambda *_args: self.context.api.quit()
            )
        return notification

    def _close(self) -> None:
        notification = self.notification
        # Forget it first, so that _on_closed does not reopen it
        self.notification = None
        if notification is not None:
            try:
                notification.close()
            except GLib.Error:
                logging.debug("The resident notification is already closed")

    def _on_closed(self, notification: Notify.Notification) -> None:
        if notification is not self.notification:
            return

        self.notification = None
        reason = notification.get_closed_reason()
        if self.is_mobile:
            reopen = reason == Notify.ClosedReason.DISMISSED
        else:
            reopen = reason != Notify.ClosedReason.API_REQUEST
        if reopen:
            self.refresh(REOPEN_DELAY_MS)

    def _show_options(self) -> None:
        if self.window is None:
            self.window = OptionsWindow()
            self.window.set_items(self.items)
        self.window.present()


class ResidentNotification(TrayIcon):
    """The tray icon menu and its state, shown as a notification."""

    def _create_service(self) -> NotificationService:
        return NotificationService(self.context, self.get_items())

    def unregister(self) -> None:
        if self._resume_timeout_id is not None:
            GLib.source_remove(self._resume_timeout_id)
            self._resume_timeout_id = None
        self.sni_service.unregister()


def init(ctx, safeeyes_config, plugin_config):
    """Initialize the resident notification with the settings of the tray icon."""
    global resident
    global strict_break
    logging.debug("Initialize Resident Notification plugin")
    strict_break = safeeyes_config.get("strict_break")
    tray_config = next(
        plugin["settings"]
        for plugin in safeeyes_config.get("plugins")
        if plugin["id"] == "trayicon"
    )
    if resident is None:
        resident = ResidentNotification(ctx, tray_config)
    else:
        resident.initialize(tray_config)


def update_next_break(break_obj, next_break_time):
    resident.next_break_time(next_break_time)


def on_pre_break(break_obj):
    if strict_break:
        resident.lock_menu()


def on_stop_break():
    resident.unlock_menu()


def on_start():
    resident.wakeup_time = None
    resident.enable_ui()


def on_stop():
    resident.disable_ui()


def on_activate():
    """Show the notification again when Safe Eyes is launched again."""
    if resident.sni_service.is_mobile:
        resident.sni_service.refresh()


def disable():
    global resident
    if resident is not None:
        resident.unregister()
        resident = None


def on_exit():
    disable()
