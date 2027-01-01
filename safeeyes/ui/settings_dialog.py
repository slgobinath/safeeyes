# Safe Eyes is a utility to remind you to take break frequently
# to protect your eyes from eye strain.

# Copyright (C) 2016  Gobinath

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

import copy
import math
import os
import typing

import gi
from safeeyes import utility
from safeeyes.configuration import Config
from safeeyes.model import PluginDependency
from safeeyes.translations import translate as _

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk, Gio
from gi.repository import GdkPixbuf


SETTINGS_DIALOG_GLADE = os.path.join(
    utility.BIN_DIRECTORY, "glade/settings_dialog.glade"
)
SETTINGS_DIALOG_PLUGIN_GLADE = os.path.join(
    utility.BIN_DIRECTORY, "glade/settings_plugin.glade"
)
SETTINGS_DIALOG_BREAK_GLADE = os.path.join(
    utility.BIN_DIRECTORY, "glade/settings_break.glade"
)
SETTINGS_DIALOG_NEW_BREAK_GLADE = os.path.join(
    utility.BIN_DIRECTORY, "glade/new_break.glade"
)
SETTINGS_BREAK_ITEM_GLADE = os.path.join(
    utility.BIN_DIRECTORY, "glade/item_break.glade"
)
SETTINGS_PLUGIN_ITEM_GLADE = os.path.join(
    utility.BIN_DIRECTORY, "glade/item_plugin.glade"
)
SETTINGS_ITEM_INT_GLADE = os.path.join(utility.BIN_DIRECTORY, "glade/item_int.glade")
SETTINGS_ITEM_TEXT_GLADE = os.path.join(utility.BIN_DIRECTORY, "glade/item_text.glade")
SETTINGS_ITEM_BOOL_GLADE = os.path.join(utility.BIN_DIRECTORY, "glade/item_bool.glade")


@Gtk.Template(filename=SETTINGS_DIALOG_GLADE)
class SettingsDialog(Gtk.ApplicationWindow):
    """Create and initialize SettingsDialog instance."""

    __gtype_name__ = "SettingsDialog"

    box_short_breaks: Gtk.Box = Gtk.Template.Child()
    box_long_breaks: Gtk.Box = Gtk.Template.Child()
    box_plugins: Gtk.Box = Gtk.Template.Child()
    popover: Gtk.MenuButton = Gtk.Template.Child()
    stack: Gtk.Stack = Gtk.Template.Child()
    stack_switcher: Gtk.StackSwitcher = Gtk.Template.Child()
    dropdown_pages: Gtk.DropDown = Gtk.Template.Child()

    spin_short_break_duration: Gtk.SpinButton = Gtk.Template.Child()
    spin_long_break_duration: Gtk.SpinButton = Gtk.Template.Child()
    spin_short_break_interval: Gtk.SpinButton = Gtk.Template.Child()
    spin_long_break_interval: Gtk.SpinButton = Gtk.Template.Child()
    spin_time_to_prepare: Gtk.SpinButton = Gtk.Template.Child()
    spin_postpone_duration: Gtk.SpinButton = Gtk.Template.Child()
    spin_fade_in_break_screen_duration: Gtk.SpinButton = Gtk.Template.Child()
    dropdown_postpone_unit: Gtk.DropDown = Gtk.Template.Child()
    spin_disable_keyboard_shortcut: Gtk.SpinButton = Gtk.Template.Child()
    switch_strict_break: Gtk.Switch = Gtk.Template.Child()
    switch_random_order: Gtk.Switch = Gtk.Template.Child()
    switch_postpone: Gtk.Switch = Gtk.Template.Child()
    switch_fade_in_break_screen: Gtk.Switch = Gtk.Template.Child()
    switch_use_layer_shell: Gtk.Switch = Gtk.Template.Child()
    switch_persist: Gtk.Switch = Gtk.Template.Child()
    info_bar_long_break: Gtk.InfoBar = Gtk.Template.Child()

    btn_apply: Gtk.Button = Gtk.Template.Child()

    plugin_items: dict[str, "PluginItem"]
    plugin_map: dict[str, str]
    original_config: Config
    config: Config

    on_save_settings: typing.Callable[[Config], None]
    on_close: typing.Callable[[], None]

    def __init__(
        self,
        application: Gtk.Application,
        config: Config,
        on_save_settings: typing.Callable[[Config], None],
        on_close: typing.Callable[[], None],
    ):
        super().__init__(application=application)

        self.on_save_settings = on_save_settings
        self.on_close = on_close
        self.original_config = config.clone()
        self.plugin_items = {}
        self.plugin_map = {}

        self.dropdown_pages.set_expression(
            Gtk.PropertyExpression.new(Gtk.StackPage, None, "title")
        )
        # The type stubs leave out that the pages are a list model too.
        self.dropdown_pages.set_model(
            typing.cast(Gio.ListModel, self.stack.get_pages())
        )
        # GTK overwrites the default size once the window is shown.
        self.page_buttons_width, _height = self.get_default_size()
        self.connect("realize", self.__on_realize)

        # Set the current values of input fields
        self.__initialize(config)

    def __on_realize(self, _widget: Gtk.Widget) -> None:
        surface = self.get_surface()
        if surface is None:
            return
        display = surface.get_display()
        # Wayland only knows the monitor once the window is on screen, so start
        # with the first one and correct it in enter-monitor.
        monitor = display.get_monitor_at_surface(
            surface
        ) or display.get_monitors().get_item(0)
        if isinstance(monitor, Gdk.Monitor):
            self.__update_page_switcher(monitor)
        surface.connect(
            "enter-monitor",
            lambda _surface, monitor: self.__update_page_switcher(monitor),
        )

    def __update_page_switcher(self, monitor: Gdk.Monitor) -> None:
        """Use a dropdown when the monitor is too narrow for the page buttons."""
        narrow = monitor.get_geometry().width < self.page_buttons_width
        if narrow:
            selected = self.stack.get_pages().get_selection()
            self.dropdown_pages.set_selected(selected.get_minimum())
        self.stack_switcher.set_visible(not narrow)
        self.dropdown_pages.set_visible(narrow)

    @Gtk.Template.Callback()
    def on_page_selected(self, dropdown: Gtk.DropDown, _param) -> None:
        page = dropdown.get_selected_item()
        if isinstance(page, Gtk.StackPage):
            self.stack.set_visible_child(page.get_child())

    def __initialize(self, config: Config) -> None:
        self.initializing = True

        self.config = config.clone()
        config = self.config

        self.last_short_break_interval = config.get("short_break_interval")

        # Remove breaks from the container
        self.__clear_children(self.box_short_breaks)
        self.__clear_children(self.box_long_breaks)
        self.__clear_children(self.box_plugins)
        self.plugin_items.clear()
        self.plugin_map.clear()

        for short_break in config.get("short_breaks"):
            self.__create_break_item(short_break, True)
        for long_break in config.get("long_breaks"):
            self.__create_break_item(long_break, False)

        for plugin_config in utility.load_plugins_config(config):
            self.box_plugins.append(self.__create_plugin_item(plugin_config))

        self.spin_short_break_duration.set_value(config.get("short_break_duration"))
        self.spin_long_break_duration.set_value(config.get("long_break_duration"))
        self.spin_short_break_interval.set_value(config.get("short_break_interval"))
        self.spin_long_break_interval.set_value(config.get("long_break_interval"))
        self.spin_time_to_prepare.set_value(config.get("pre_break_warning_time"))
        self.spin_postpone_duration.set_value(config.get("postpone_duration"))
        self.spin_fade_in_break_screen_duration.set_value(
            config.get("fade_in_break_screen_duration", 1500)
        )
        # Set the active item in the dropdown based on the postpone unit
        if config.get("postpone_unit") == "seconds":
            self.dropdown_postpone_unit.set_selected(1)
        else:
            self.dropdown_postpone_unit.set_selected(0)
        self.spin_disable_keyboard_shortcut.set_value(
            config.get("shortcut_disable_time")
        )
        self.switch_strict_break.set_active(config.get("strict_break"))
        self.switch_random_order.set_active(config.get("random_order"))
        self.switch_postpone.set_active(config.get("allow_postpone"))
        self.switch_fade_in_break_screen.set_active(
            config.get("fade_in_break_screen", True)
        )
        self.switch_use_layer_shell.set_active(config.get("use_layer_shell"))
        self.switch_use_layer_shell.set_sensitive(utility.is_layer_shell_available())
        match utility.layer_shell_support_status():
            case utility.LayerShellStatus.AVAILABLE:
                self.switch_use_layer_shell.set_tooltip_text(None)
            case utility.LayerShellStatus.NOT_WAYLAND:
                self.switch_use_layer_shell.set_tooltip_text(
                    _("Layer shell requires a Wayland session.")
                )
            case utility.LayerShellStatus.NOT_INSTALLED:
                self.switch_use_layer_shell.set_tooltip_text(
                    _("Install the gtk4-layer-shell package to enable this option.")
                )
            case utility.LayerShellStatus.NOT_SUPPORTED:
                self.switch_use_layer_shell.set_tooltip_text(
                    _(
                        "Your Wayland compositor does not support"
                        " the layer shell protocol."
                    )
                )
        self.switch_persist.set_active(config.get("persist_state"))

        self.info_bar_long_break.hide()
        self.infobar_long_break_shown = False

        self.initializing = False
        self._set_apply_sensitive()

    def __create_break_item(self, break_config: dict, is_short: bool) -> None:
        """Create an entry for break to be listed in the break tab."""
        parent_box = self.box_long_breaks
        if is_short:
            parent_box = self.box_short_breaks

        box: "BreakItem" = BreakItem(
            break_config,
            is_short,
            on_properties=self.__show_break_properties_dialog,
            on_delete=self.__request_delete_break,
        )

        box.set_visible(True)
        parent_box.append(box)

    @Gtk.Template.Callback()
    def on_reset_menu_clicked(self, button: Gtk.Button) -> None:
        self.popover.hide()

        def __confirmation_dialog_response(dialog, result) -> None:
            response_id = dialog.choose_finish(result)
            if response_id == 1:
                # Reset the draft only; OK or Apply will write it to disk.
                defaults = utility.load_json(utility.SYSTEM_CONFIG_FILE_PATH)
                user_config = copy.deepcopy(defaults)
                utility.merge_plugins(user_config)
                new_config = Config(user_config, defaults)
                # Initialize again
                self.__initialize(new_config)

        messagedialog = Gtk.AlertDialog()
        messagedialog.set_modal(True)
        messagedialog.set_buttons(["_Cancel", _("Reset")])
        messagedialog.set_message(
            _("Are you sure you want to reset all settings to default?")
        )

        messagedialog.set_cancel_button(0)
        messagedialog.set_default_button(0)

        messagedialog.choose(self, None, __confirmation_dialog_response)

    def __clear_children(self, widget: Gtk.Box) -> None:
        while (child := widget.get_last_child()) is not None:
            widget.remove(child)

    def __request_delete_break(self, break_item: "BreakItem") -> None:
        """Remove the break after a confirmation."""

        def __confirmation_dialog_response(dialog, result) -> None:
            response_id = dialog.choose_finish(result)
            if response_id == 1:
                self.__delete_break(break_item)

        messagedialog = Gtk.AlertDialog()
        messagedialog.set_modal(True)
        messagedialog.set_buttons(["_Cancel", _("Delete")])
        messagedialog.set_message(_("Are you sure you want to delete this break?"))
        messagedialog.set_detail(_("You can't undo this action."))

        messagedialog.set_cancel_button(0)
        messagedialog.set_default_button(0)

        messagedialog.choose(self, None, __confirmation_dialog_response)

    def __delete_break(
        self,
        break_item: "BreakItem",
    ) -> None:
        if break_item.is_short:
            self.config.get("short_breaks").remove(break_item.break_config)
            self.box_short_breaks.remove(break_item)
        else:
            self.config.get("long_breaks").remove(break_item.break_config)
            self.box_long_breaks.remove(break_item)

        self._set_apply_sensitive()

    def __update_break(
        self, break_item: "BreakItem", new_break_config: dict, new_is_short: bool
    ) -> None:
        old_is_short = break_item.is_short
        break_item.is_short = new_is_short
        old_break_config = break_item.break_config
        break_item.break_config = new_break_config

        if old_is_short and not new_is_short:
            # Changed from short to long
            self.config.get("short_breaks").remove(old_break_config)
            self.config.get("long_breaks").append(new_break_config)
            self.box_short_breaks.remove(break_item)
            self.box_long_breaks.append(break_item)
        elif not old_is_short and new_is_short:
            # Changed from long to short
            self.config.get("long_breaks").remove(old_break_config)
            self.config.get("short_breaks").append(new_break_config)
            self.box_long_breaks.remove(break_item)
            self.box_short_breaks.append(break_item)
        else:
            break_list = self.config.get("long_breaks")
            if new_is_short:
                break_list = self.config.get("short_breaks")

            index = next(
                i for i, config in enumerate(break_list) if config is old_break_config
            )
            break_list[index] = new_break_config

        break_item.update_break_name()

        self._set_apply_sensitive()

    def __add_break(self, break_config: dict, is_short: bool) -> None:
        self.__create_break_item(break_config, is_short)

        if is_short:
            self.config.get("short_breaks").append(break_config)
        else:
            self.config.get("long_breaks").append(break_config)

        self._set_apply_sensitive()

    def __create_plugin_item(self, plugin_config: dict) -> "PluginItem":
        """Create an entry for plugin to be listed in the plugin tab."""
        box = PluginItem(
            plugin_config,
            on_properties=lambda: self.__show_plugins_properties_dialog(plugin_config),
            on_plugin_enabled_changed=lambda active: self._on_plugin_enabled_changed(
                plugin_config["id"], active
            ),
        )

        self.plugin_items[plugin_config["id"]] = box

        if plugin_config.get("break_override_allowed", False):
            self.plugin_map[plugin_config["id"]] = plugin_config["meta"]["name"]

        box.set_visible(True)
        return box

    def _on_plugin_enabled_changed(self, plugin_id: str, active: bool) -> None:
        index = self.__index_of_plugin(self.config.get("plugins"), plugin_id)
        self.config.get("plugins")[index]["enabled"] = active

        self._set_apply_sensitive()

    def __on_update_plugin_config(self, plugin_id: str, new_settings: dict) -> None:
        index = self.__index_of_plugin(self.config.get("plugins"), plugin_id)
        # this preserves any settings that are not visible in the ui
        # and only editable in the json file directly
        self.config.get("plugins")[index]["settings"].update(new_settings)

        self._set_apply_sensitive()

    @staticmethod
    def __index_of_plugin(plugins: list[dict], plugin_id: str) -> int:
        return list(map(lambda p: p["id"] == plugin_id, plugins)).index(True)

    def __show_plugins_properties_dialog(self, plugin_config: dict) -> None:
        """Show the PluginProperties dialog."""
        index = self.__index_of_plugin(self.config.get("plugins"), plugin_config["id"])
        plugin_settings = self.config.get("plugins")[index]["settings"]
        dialog = PluginSettingsDialog(
            self,
            plugin_config,
            plugin_settings,
            on_update_plugin_config=self.__on_update_plugin_config,
        )
        dialog.show()

    def __show_break_properties_dialog(self, break_item: "BreakItem") -> None:
        """Show the BreakProperties dialog."""
        dialog = BreakSettingsDialog(
            self,
            break_item,
            self.config,
            self.plugin_map,
            on_update_break=self.__update_break,
        )
        dialog.show()

    def show(self) -> None:
        """Show the SettingsDialog."""
        self.present()

    def _set_apply_sensitive(self) -> None:
        self.btn_apply.set_sensitive(self.config != self.original_config)

    @Gtk.Template.Callback()
    def on_switch_postpone_activate(self, switch, state) -> None:
        """Event handler to the state change of the postpone switch.

        Enable or disable the self.spin_postpone_duration based on the
        state of the postpone switch.
        """
        self.spin_postpone_duration.set_sensitive(self.switch_postpone.get_active())
        self.dropdown_postpone_unit.set_sensitive(self.switch_postpone.get_active())

        if not self.initializing:
            self.config.set("allow_postpone", self.switch_postpone.get_active())
            self._set_apply_sensitive()

    @Gtk.Template.Callback()
    def on_dropdown_postpone_unit_selected_item(self, dropdown, _pspec) -> None:
        if not self.initializing:
            self.config.set(
                "postpone_unit",
                # The items are translated, so save by position, matching __initialize:
                # 0 is minutes, 1 is seconds.
                "seconds"
                if self.dropdown_postpone_unit.get_selected() == 1
                else "minutes",
            )
            self._set_apply_sensitive()

    @Gtk.Template.Callback()
    def on_spin_postpone_duration_change(self, spin_button, *value) -> None:
        if not self.initializing:
            self.config.set(
                "postpone_duration", self.spin_postpone_duration.get_value_as_int()
            )
            self._set_apply_sensitive()

    @Gtk.Template.Callback()
    def on_switch_fade_in_break_screen_activated(self, switch, _pspec) -> None:
        if not self.initializing:
            self.config.set(
                "fade_in_break_screen", self.switch_fade_in_break_screen.get_active()
            )
            self._set_apply_sensitive()

    @Gtk.Template.Callback()
    def on_spin_fade_in_break_screen_duration_change(self, spin_button, *value) -> None:
        if not self.initializing:
            self.config.set(
                "fade_in_break_screen_duration",
                self.spin_fade_in_break_screen_duration.get_value_as_int(),
            )
            self._set_apply_sensitive()

    @Gtk.Template.Callback()
    def on_spin_short_break_interval_change(self, spin_button, *value) -> None:
        """Event handler for value change of short break interval."""
        short_break_interval = self.spin_short_break_interval.get_value_as_int()
        long_break_interval = self.spin_long_break_interval.get_value_as_int()
        self.spin_long_break_interval.set_range(short_break_interval * 2, 120)
        self.spin_long_break_interval.set_increments(
            short_break_interval, short_break_interval * 2
        )
        self.spin_long_break_interval.set_value(
            short_break_interval
            * math.ceil(long_break_interval / self.last_short_break_interval)
        )
        self.last_short_break_interval = short_break_interval
        if not self.initializing and not self.infobar_long_break_shown:
            self.infobar_long_break_shown = True
            self.info_bar_long_break.show()

        if not self.initializing:
            self.config.set(
                "short_break_interval",
                self.spin_short_break_interval.get_value_as_int(),
            )
            self.config.set(
                "long_break_interval", self.spin_long_break_interval.get_value_as_int()
            )
            self._set_apply_sensitive()

    @Gtk.Template.Callback()
    def on_spin_short_break_duration_change(self, spin_button, *value) -> None:
        if not self.initializing:
            self.config.set(
                "short_break_duration",
                self.spin_short_break_duration.get_value_as_int(),
            )
            self._set_apply_sensitive()

    @Gtk.Template.Callback()
    def on_spin_long_break_interval_change(self, spin_button, *value) -> None:
        """Event handler for value change of long break interval."""
        if not self.initializing and not self.infobar_long_break_shown:
            self.infobar_long_break_shown = True
            self.info_bar_long_break.show()

        if not self.initializing:
            self.config.set(
                "long_break_interval", self.spin_long_break_interval.get_value_as_int()
            )
            self._set_apply_sensitive()

    @Gtk.Template.Callback()
    def on_spin_long_break_duration_change(self, spin_button, *value) -> None:
        if not self.initializing:
            self.config.set(
                "long_break_duration", self.spin_long_break_duration.get_value_as_int()
            )
            self._set_apply_sensitive()

    @Gtk.Template.Callback()
    def on_info_bar_long_break_close(self, infobar, *user_data) -> None:
        """Event handler for info bar close action."""
        self.info_bar_long_break.hide()

    @Gtk.Template.Callback()
    def on_spin_time_to_prepare_change(self, spin_button, *value) -> None:
        if not self.initializing:
            self.config.set(
                "pre_break_warning_time", self.spin_time_to_prepare.get_value_as_int()
            )
            self._set_apply_sensitive()

    @Gtk.Template.Callback()
    def on_switch_random_order_activated(self, switch, _gparam) -> None:
        if not self.initializing:
            self.config.set("random_order", self.switch_random_order.get_active())
            self._set_apply_sensitive()

    @Gtk.Template.Callback()
    def on_switch_strict_break_activated(self, switch, _gparam) -> None:
        if not self.initializing:
            self.config.set("strict_break", self.switch_strict_break.get_active())
            self._set_apply_sensitive()

    @Gtk.Template.Callback()
    def on_spin_shortcut_disable_time_change(self, spin_button, *value) -> None:
        if not self.initializing:
            self.config.set(
                "shortcut_disable_time",
                self.spin_disable_keyboard_shortcut.get_value_as_int(),
            )
            self._set_apply_sensitive()

    @Gtk.Template.Callback()
    def on_switch_use_layer_shell_activated(self, switch, _gparam) -> None:
        if not self.initializing:
            self.config.set("use_layer_shell", self.switch_use_layer_shell.get_active())
            self._set_apply_sensitive()

    @Gtk.Template.Callback()
    def on_switch_persist_state_activated(self, switch, _gparam) -> None:
        if not self.initializing:
            self.config.set("persist_state", self.switch_persist.get_active())
            self._set_apply_sensitive()

    @Gtk.Template.Callback()
    def add_break(self, button) -> None:
        """Event handler for add break button."""
        dialog = NewBreakDialog(
            self,
            on_add=self.__add_break,
        )
        dialog.show()

    @Gtk.Template.Callback()
    def on_request_autostart_clicked(self, button: Gtk.Button) -> None:
        self.config.request_autostart(on_failure=self.__show_autostart_error)

    @Gtk.Template.Callback()
    def on_disable_autostart_clicked(self, button: Gtk.Button) -> None:
        self.config.disable_autostart(on_failure=self.__show_autostart_error)

    def __show_autostart_error(self) -> None:
        # The answer may arrive after the settings were closed
        if not self.get_visible():
            return

        messagedialog = Gtk.AlertDialog()
        messagedialog.set_modal(True)
        messagedialog.set_message(_("Could not change autostart"))
        if utility.mobile_environment() == "phosh":
            # Phosh turns the Background portal off
            messagedialog.set_detail(
                _(
                    "Phosh does not support this. You can add or remove Safe Eyes in"
                    " GNOME Tweaks, under Startup Applications."
                )
            )
        else:
            messagedialog.set_detail(
                _("Your desktop environment denied the request or does not support it.")
            )
        messagedialog.show(self)

    @Gtk.Template.Callback()
    def on_ok_clicked(self, *args) -> None:
        if self.config != self.original_config:
            self.on_save_settings(self.config)  # Call the provided save method

        self.on_close()

        self.destroy()

    @Gtk.Template.Callback()
    def on_apply_clicked(self, *args) -> None:
        if self.config != self.original_config:
            self.on_save_settings(self.config)  # Call the provided save method

        self.original_config = self.config.clone()
        self.__initialize(self.config)

    @Gtk.Template.Callback()
    def on_cancel_clicked(self, *args) -> None:
        self.on_close()

        self.destroy()

    @Gtk.Template.Callback()
    def on_window_delete(self, *args) -> bool:
        """Called when the close button in the title bar is clicked."""
        if self.config == self.original_config:
            # No changes, just close the window
            self.on_close()
            self.destroy()
            return False

        def __confirmation_dialog_response(dialog, result) -> None:
            response_id = dialog.choose_finish(result)
            if response_id == 0:  # Save
                self.on_save_settings(self.config)  # Call the provided save method
                self.on_close()
                self.destroy()
            elif response_id == 1:  # Discard
                self.on_close()
                self.destroy()
            elif response_id == 2:  # Keep editing
                pass

        messagedialog = Gtk.AlertDialog()
        messagedialog.set_modal(True)
        messagedialog.set_buttons([_("Save"), _("Discard"), _("Keep editing")])
        messagedialog.set_message(
            _("There are unsaved changes. Do you want to save them?")
        )

        messagedialog.set_cancel_button(2)
        messagedialog.set_default_button(0)

        messagedialog.choose(self, None, __confirmation_dialog_response)

        # This cancels the close request
        return True


@Gtk.Template(filename=SETTINGS_BREAK_ITEM_GLADE)
class BreakItem(Gtk.Box):
    __gtype_name__ = "BreakItem"

    # These are intentionally public - they are accessed by BreakSettingsDialog
    break_config: dict
    is_short: bool

    # These are just public because the template needs them
    lbl_name: Gtk.Label = Gtk.Template.Child()

    def __init__(
        self,
        break_config: dict,
        is_short: bool,
        on_properties: typing.Callable[["BreakItem"], None],
        on_delete: typing.Callable[["BreakItem"], None],
    ):
        super().__init__()

        self.break_config = break_config
        self.is_short = is_short

        self.on_properties = on_properties
        self.on_delete = on_delete

        self.update_break_name()

    def update_break_name(self) -> None:
        self.lbl_name.set_label(_(self.break_config["name"]))

    @Gtk.Template.Callback()
    def on_properties_clicked(self, button) -> None:
        self.on_properties(self)

    @Gtk.Template.Callback()
    def on_delete_clicked(self, button) -> None:
        self.on_delete(self)


@Gtk.Template(filename=SETTINGS_PLUGIN_ITEM_GLADE)
class PluginItem(Gtk.Box):
    __gtype_name__ = "PluginItem"

    lbl_plugin_name: Gtk.Label = Gtk.Template.Child()
    lbl_plugin_description: Gtk.Label = Gtk.Template.Child()
    switch_enable: Gtk.Switch = Gtk.Template.Child()
    btn_properties: Gtk.Button = Gtk.Template.Child()
    btn_disable_errored: Gtk.Button = Gtk.Template.Child()
    btn_plugin_extra_link: Gtk.LinkButton = Gtk.Template.Child()
    img_plugin_icon: Gtk.Image = Gtk.Template.Child()
    on_properties: typing.Callable[[], None]
    on_plugin_enabled_changed: typing.Callable[[bool], None]

    def __init__(
        self,
        plugin_config: dict,
        on_properties: typing.Callable[[], None],
        on_plugin_enabled_changed: typing.Callable[[bool], None],
    ):
        super().__init__()

        self.on_properties = on_properties
        self.on_plugin_enabled_changed = on_plugin_enabled_changed
        self.plugin_config = plugin_config
        self.mandatory = plugin_config.get("mandatory", False)

        self.lbl_plugin_name.set_label(_(plugin_config["meta"]["name"]))
        self.switch_enable.set_active(plugin_config["enabled"])

        if plugin_config["error"]:
            message = plugin_config["meta"]["dependency_description"]
            if isinstance(message, PluginDependency):
                self.lbl_plugin_description.set_label(_(message.message))
                if message.link is not None:
                    self.btn_plugin_extra_link.set_uri(message.link)
                self.btn_plugin_extra_link.set_visible(True)
            else:
                self.lbl_plugin_description.set_label(_(message))
            self.lbl_plugin_name.set_sensitive(False)
            self.lbl_plugin_description.set_sensitive(False)
            self.switch_enable.set_sensitive(False)
            self.btn_properties.set_sensitive(False)
            if plugin_config["enabled"]:
                self.btn_disable_errored.set_visible(True)
        else:
            description = _(plugin_config["meta"]["description"])
            if self.mandatory:
                description += " " + _("Managed automatically for this desktop env.")
            self.lbl_plugin_description.set_label(description)
            if plugin_config["settings"]:
                self.btn_properties.set_sensitive(True)
            else:
                self.btn_properties.set_sensitive(False)
            if self.mandatory:
                self.switch_enable.set_sensitive(False)

        if plugin_config["icon"]:
            self.img_plugin_icon.set_from_file(plugin_config["icon"])

    @Gtk.Template.Callback()
    def on_switch_enable_activated(self, switch, _pspec) -> None:
        # The switch of a mandatory plugin is always on, which must not overwrite
        # the user's saved choice.
        if not self.mandatory:
            self.on_plugin_enabled_changed(self.switch_enable.get_active())

    @Gtk.Template.Callback()
    def on_disable_errored(self, button) -> None:
        """Permanently disable errored plugin."""
        self.btn_disable_errored.set_sensitive(False)
        self.switch_enable.set_active(False)

    @Gtk.Template.Callback()
    def on_properties_clicked(self, button) -> None:
        if not self.plugin_config["error"] and self.plugin_config["settings"]:
            self.on_properties()


@Gtk.Template(filename=SETTINGS_ITEM_INT_GLADE)
class IntItem(Gtk.Box):
    __gtype_name__ = "IntItem"

    lbl_name: Gtk.Label = Gtk.Template.Child()
    spin_value: Gtk.SpinButton = Gtk.Template.Child()

    def __init__(self, name: str, value: float, min_value: float, max_value: float):
        super().__init__()

        self.lbl_name.set_label(_(name))
        self.spin_value.set_range(min_value, max_value)
        self.spin_value.set_value(value)

    def get_value(self) -> float:
        return self.spin_value.get_value()


@Gtk.Template(filename=SETTINGS_ITEM_TEXT_GLADE)
class TextItem(Gtk.Box):
    __gtype_name__ = "TextItem"

    lbl_name: Gtk.Label = Gtk.Template.Child()
    txt_value: Gtk.Entry = Gtk.Template.Child()

    def __init__(self, name: str, value: str):
        super().__init__()

        self.lbl_name.set_label(_(name))
        self.txt_value.set_text(value)

    def get_value(self) -> str:
        return self.txt_value.get_text()


@Gtk.Template(filename=SETTINGS_ITEM_BOOL_GLADE)
class BoolItem(Gtk.Box):
    __gtype_name__ = "BoolItem"

    lbl_name: Gtk.Label = Gtk.Template.Child()
    switch_value: Gtk.Switch = Gtk.Template.Child()

    def __init__(self, name: str, value: bool):
        super().__init__()

        self.lbl_name.set_label(_(name))
        self.switch_value.set_active(value)

    def get_value(self) -> bool:
        return self.switch_value.get_active()


@Gtk.Template(filename=SETTINGS_DIALOG_PLUGIN_GLADE)
class PluginSettingsDialog(Gtk.Window):
    """Builds a settings dialog based on the configuration of a plugin."""

    __gtype_name__ = "PluginSettingsDialog"

    box_settings: Gtk.Box = Gtk.Template.Child()
    on_update_plugin_config: typing.Callable[[str, dict], None]

    plugin_id: str

    def __init__(
        self,
        parent: Gtk.Window,
        config: dict,
        plugin_settings: dict,
        on_update_plugin_config: typing.Callable[[str, dict], None],
    ):
        super().__init__(transient_for=parent)

        self.plugin_id = config["id"]
        self.property_controls = []
        self.on_update_plugin_config = on_update_plugin_config

        for setting in config.get("settings", []):
            box: typing.Union[IntItem, BoolItem, TextItem]
            if setting["type"].upper() == "INT":
                box = IntItem(
                    setting["label"],
                    plugin_settings[setting["id"]],
                    setting.get("min", 0),
                    setting.get("max", 120),
                )
            elif setting["type"].upper() == "TEXT":
                box = TextItem(setting["label"], plugin_settings[setting["id"]])
            elif setting["type"].upper() == "BOOL":
                box = BoolItem(setting["label"], plugin_settings[setting["id"]])
            else:
                continue

            self.property_controls.append({"key": setting["id"], "box": box})
            self.box_settings.append(box)

    @Gtk.Template.Callback()
    def on_window_delete(self, *args) -> None:
        """Event handler for Properties dialog close action."""
        new_settings = {}
        for property_control in self.property_controls:
            new_settings[property_control["key"]] = property_control["box"].get_value()
        self.on_update_plugin_config(self.plugin_id, new_settings)
        self.destroy()

    def show(self) -> None:
        """Show the Properties dialog."""
        self.present()


@Gtk.Template(filename=SETTINGS_DIALOG_BREAK_GLADE)
class BreakSettingsDialog(Gtk.Window):
    """Builds a settings dialog based on the configuration of a plugin."""

    __gtype_name__ = "BreakSettingsDialog"

    txt_break: Gtk.Entry = Gtk.Template.Child()
    switch_override_interval: Gtk.Switch = Gtk.Template.Child()
    switch_override_duration: Gtk.Switch = Gtk.Template.Child()
    switch_override_plugins: Gtk.Switch = Gtk.Template.Child()
    spin_interval: Gtk.SpinButton = Gtk.Template.Child()
    spin_duration: Gtk.SpinButton = Gtk.Template.Child()
    btn_image: Gtk.Button = Gtk.Template.Child()
    cmb_type: Gtk.ComboBox = Gtk.Template.Child()
    grid_plugins: Gtk.Grid = Gtk.Template.Child()
    lst_break_types: Gtk.ComboBox = Gtk.Template.Child()

    on_update_break: typing.Callable[["BreakItem", dict, bool], None]
    break_item: "BreakItem"
    new_break_config: dict

    def __init__(
        self,
        parent: Gtk.Window,
        break_item: "BreakItem",
        parent_config: Config,  # this is read-only
        plugin_map: dict[str, str],
        on_update_break: typing.Callable[["BreakItem", dict, bool], None],
    ):
        super().__init__(transient_for=parent)

        self.break_item = break_item
        self.plugin_check_buttons = {}
        self.on_update_break = on_update_break
        self.new_break_config = copy.deepcopy(break_item.break_config)

        break_config = break_item.break_config
        is_short = break_item.is_short

        interval_overriden = break_config.get("interval", None) is not None
        duration_overriden = break_config.get("duration", None) is not None
        plugins_overriden = break_config.get("plugins", None) is not None

        # Set the values
        self.txt_break.set_text(_(break_config["name"]))
        self.switch_override_interval.set_active(interval_overriden)
        self.switch_override_duration.set_active(duration_overriden)
        self.switch_override_plugins.set_active(plugins_overriden)
        self.cmb_type.set_active(0 if is_short else 1)

        if interval_overriden:
            self.spin_interval.set_value(break_config["interval"])
        else:
            if is_short:
                self.spin_interval.set_value(parent_config.get("short_break_interval"))
            else:
                self.spin_interval.set_value(parent_config.get("long_break_interval"))

        if duration_overriden:
            self.spin_duration.set_value(break_config["duration"])
        else:
            if is_short:
                self.spin_duration.set_value(parent_config.get("short_break_duration"))
            else:
                self.spin_duration.set_value(parent_config.get("long_break_duration"))
        row = 0
        col = 0
        for plugin_id in plugin_map.keys():
            chk_button = Gtk.CheckButton.new_with_label(_(plugin_map[plugin_id]))
            self.plugin_check_buttons[plugin_id] = chk_button
            self.grid_plugins.attach(chk_button, row, col, 1, 1)
            if plugins_overriden:
                chk_button.set_active(plugin_id in break_config["plugins"])
            else:
                chk_button.set_active(True)
            row += 1
            if row > 2:
                col += 1
                row = 0

        if "image" in break_config:
            try:
                pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                    break_config["image"], 16, 16, True
                )
                image = Gtk.Image.new_from_pixbuf(pixbuf)
                self.btn_image.set_child(image)
            except Exception:
                self.btn_image.set_icon_name("gtk-missing-image")

        self.on_switch_override_interval_activate(
            self.switch_override_interval, self.switch_override_interval.get_active()
        )
        self.on_switch_override_duration_activate(
            self.switch_override_duration, self.switch_override_duration.get_active()
        )
        self.on_switch_override_plugins_activate(
            self.switch_override_plugins, self.switch_override_plugins.get_active()
        )

    @Gtk.Template.Callback()
    def on_switch_override_interval_activate(self, switch_button, state) -> None:
        """switch_override_interval state change event handler."""
        self.spin_interval.set_sensitive(state)

    @Gtk.Template.Callback()
    def on_switch_override_duration_activate(self, switch_button, state) -> None:
        """switch_override_duration state change event handler."""
        self.spin_duration.set_sensitive(state)

    @Gtk.Template.Callback()
    def on_switch_override_plugins_activate(self, switch_button, state) -> None:
        """switch_override_plugins state change event handler."""
        for chk_box in self.plugin_check_buttons.values():
            chk_box.set_sensitive(state)

    @Gtk.Template.Callback()
    def select_image(self, button) -> None:
        """Show a file chooser dialog and let the user to select an image."""
        dialog = Gtk.FileDialog()
        dialog.set_title(_("Please select an image"))

        png_filter = Gtk.FileFilter()
        png_filter.set_name("PNG files")
        png_filter.add_mime_type("image/png")
        png_filter.add_pattern("*.png")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(png_filter)
        dialog.set_filters(filters)

        dialog.open(self, None, self.select_image_callback)

    def select_image_callback(
        self, dialog: Gtk.FileDialog, result: Gio.AsyncResult
    ) -> None:
        response = None

        try:
            response = dialog.open_finish(result)
        except Exception:
            # user pressing "Cancel" throws a generic exception here
            pass

        if response is not None:
            self.new_break_config["image"] = response.get_path()
            pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                self.new_break_config["image"], 16, 16, True
            )
            image = Gtk.Image.new_from_pixbuf(pixbuf)
            self.btn_image.set_child(image)
        else:
            self.new_break_config.pop("image", None)
            self.btn_image.set_icon_name("gtk-missing-image")

    @Gtk.Template.Callback()
    def on_window_delete(self, *args) -> None:
        """Event handler for Properties dialog close action."""
        break_name = self.txt_break.get_text().strip()
        if break_name:
            self.new_break_config["name"] = break_name
        if self.switch_override_interval.get_active():
            self.new_break_config["interval"] = int(self.spin_interval.get_value())
        else:
            self.new_break_config.pop("interval", None)
        if self.switch_override_duration.get_active():
            self.new_break_config["duration"] = int(self.spin_duration.get_value())
        else:
            self.new_break_config.pop("duration", None)
        if self.switch_override_plugins.get_active():
            selected_plugins = []
            for plugin_id in self.plugin_check_buttons:
                if self.plugin_check_buttons[plugin_id].get_active():
                    selected_plugins.append(plugin_id)
            self.new_break_config["plugins"] = selected_plugins
        else:
            self.new_break_config.pop("plugins", None)

        new_is_short = self.cmb_type.get_active() == 0
        self.on_update_break(self.break_item, self.new_break_config, new_is_short)
        self.destroy()

    def show(self) -> None:
        """Show the Properties dialog."""
        self.present()


@Gtk.Template(filename=SETTINGS_DIALOG_NEW_BREAK_GLADE)
class NewBreakDialog(Gtk.Window):
    """Builds a new break dialog."""

    __gtype_name__ = "NewBreakDialog"

    txt_break: Gtk.Entry = Gtk.Template.Child()
    cmb_type: Gtk.ComboBox = Gtk.Template.Child()

    on_add: typing.Callable[[dict, bool], None]

    def __init__(
        self,
        parent: Gtk.Window,
        on_add: typing.Callable[[dict, bool], None],
    ):
        super().__init__(transient_for=parent)

        self.on_add = on_add

    @Gtk.Template.Callback()
    def discard(self, button) -> None:
        """Close the dialog."""
        self.destroy()

    @Gtk.Template.Callback()
    def save(self, button) -> None:
        """Event handler for Properties dialog close action."""
        break_config = {"name": self.txt_break.get_text().strip()}

        self.on_add(break_config, self.cmb_type.get_active() == 0)
        self.destroy()

    @Gtk.Template.Callback()
    def on_window_delete(self, *args) -> None:
        """Event handler for dialog close action."""
        self.destroy()

    def show(self) -> None:
        """Show the Properties dialog."""
        self.present()
