# Safe Eyes is a utility to remind you to take break frequently
# to protect your eyes from eye strain.

# Copyright (C) 2017  Gobinath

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

from safeeyes import utility
from safeeyes.model import PluginDependency
from safeeyes.translations import translate as _


def validate(plugin_config, plugin_settings):
    """The plugin is useful with either of the tools, so only fail without both."""
    if (
        _needs_wlrctl()
        and not utility.command_exist("wlrctl")
        and not utility.command_exist("pw-dump")
    ):
        return optional_dependencies_hint(plugin_config, plugin_settings)
    return None


def optional_dependencies_hint(plugin_config, plugin_settings):
    """Tell which missing tools would make the plugin detect more."""
    hints = []
    if _needs_wlrctl() and not utility.command_exist("wlrctl"):
        hints.append(_("Install '%s' to detect fullscreen windows.") % "wlrctl")
    if (
        utility.IS_WAYLAND
        and plugin_settings.get("while_screen_sharing", True)
        and not utility.command_exist("pw-dump")
    ):
        hints.append(_("Install '%s' to detect screen sharing.") % "pw-dump")
    if not hints:
        return None
    return PluginDependency(
        message=" ".join(hints),
        link="https://github.com/slgobinath/safeeyes/wiki/How-to-install-dependencies-of-the-Do-Not-Disturb-plugin",
    )


def _needs_wlrctl():
    return utility.IS_WAYLAND and utility.DESKTOP_ENVIRONMENT not in ("gnome", "kde")
