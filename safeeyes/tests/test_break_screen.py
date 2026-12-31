# Safe Eyes is a utility to remind you to take break frequently
# to protect your eyes from eye strain.

# Copyright (C) 2026  Archisman Panigrahi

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

from unittest import mock

from safeeyes.ui.break_screen import BreakScreen


def create_break_screen() -> BreakScreen:
    context = mock.Mock(is_wayland=True)
    return BreakScreen(mock.Mock(), context, mock.Mock(), mock.Mock())


def test_close_restores_system_shortcuts_before_destroying_window() -> None:
    break_screen = create_break_screen()
    windows = [mock.Mock(), mock.Mock()]
    break_screen.windows = list(windows)

    break_screen.close()

    for window in windows:
        calls = window.mock_calls
        restore = mock.call.get_surface().restore_system_shortcuts()
        assert calls.count(restore) == 1
        assert calls.index(restore) < calls.index(mock.call.destroy())
    assert break_screen.windows == []


def test_close_handles_window_without_surface() -> None:
    break_screen = create_break_screen()
    window = mock.Mock()
    window.get_surface.return_value = None
    break_screen.windows = [window]

    break_screen.close()

    window.destroy.assert_called_once_with()
