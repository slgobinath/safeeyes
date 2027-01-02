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

from array import array
import threading
from types import SimpleNamespace
import typing
from unittest import mock

import pytest
import Xlib.X
import Xlib.Xatom
import Xlib.display
import Xlib.error

from safeeyes.model import Break, BreakType
from safeeyes.ui import break_screen as break_screen_module
from safeeyes.ui.break_screen import BreakScreen


class _SimulatedBadWindow(Xlib.error.BadWindow):
    """Lightweight BadWindow error for simulated X11 windows."""

    def __init__(self, xid: int) -> None:
        Exception.__init__(self, f"BadWindow: {xid:#x}")

    def __str__(self) -> str:
        return Exception.__str__(self)


class _FakeX11Window:
    def __init__(self, display: "_FakeI3X11Display", xid: int) -> None:
        self._display = display
        self.id = xid

    def change_property(self, prop: int, proptype: int, fmt: int, data: bytes) -> None:
        assert fmt == 8
        self._display.properties[self.id][prop, proptype] = data

    def delete_property(self, prop: int) -> None:
        del self._display.properties[self.id][prop, Xlib.Xatom.STRING]

    def get_full_property(
        self, prop: int, proptype: int
    ) -> typing.Optional[SimpleNamespace]:
        return self._display.get_window_property(self.id, prop, proptype)


class _FakeRootWindow:
    def __init__(self, display: "_FakeI3X11Display") -> None:
        self._display = display

    def get_full_property(
        self, prop: int, proptype: int
    ) -> typing.Optional[SimpleNamespace]:
        return self._display.get_root_property(prop, proptype)

    def send_event(
        self, event: typing.Any, event_mask: int = 0, propagate: bool = False
    ) -> None:
        self._display.handle_send_event(event, event_mask)

    def change_attributes(self, **kwargs: typing.Any) -> None:
        return None

    def grab_keyboard(self, *args: typing.Any, **kwargs: typing.Any) -> int:
        return Xlib.X.GrabSuccess


class _FakeI3X11Display:
    """In-memory i3/X11 display simulating EWMH fullscreen handoff."""

    def __init__(self, clear_fullscreen_on_present: bool = True) -> None:
        self._lock = threading.RLock()
        self._clear_fullscreen_on_present = clear_fullscreen_on_present
        self._atoms: dict[str, int] = {}
        self._next_atom = 100
        self._next_xid = 0x2000
        self.windows: dict[int, set[int]] = {}
        self.properties: dict[int, dict[tuple[int, int], bytes]] = {}
        self.break_windows: set[int] = set()
        self.active_window: typing.Optional[int] = None
        self.client_messages: list[tuple[int, int, list[int]]] = []
        self._root = _FakeRootWindow(self)

    def intern_atom(self, name: str) -> int:
        with self._lock:
            if name not in self._atoms:
                self._atoms[name] = self._next_atom
                self._next_atom += 1
            return self._atoms[name]

    def screen(self) -> SimpleNamespace:
        return SimpleNamespace(root=self._root)

    def create_resource_object(self, kind: str, xid: int) -> _FakeX11Window:
        assert kind == "window"
        return _FakeX11Window(self, xid)

    def flush(self) -> None:
        return None

    def sync(self) -> None:
        return None

    def pending_events(self) -> int:
        return 0

    def ungrab_keyboard(self, time: int) -> None:
        return None

    def add_client(
        self, xid: int, fullscreen: bool = False, active: bool = False
    ) -> None:
        with self._lock:
            states: set[int] = set()
            if fullscreen:
                states.add(self.intern_atom("_NET_WM_STATE_FULLSCREEN"))
            self.properties[xid] = {}
            self.windows[xid] = states
            if active:
                self.active_window = xid

    def set_fullscreen(self, xid: int, fullscreen: bool) -> None:
        with self._lock:
            fs_atom = self.intern_atom("_NET_WM_STATE_FULLSCREEN")
            if fullscreen:
                self.windows[xid].add(fs_atom)
            else:
                self.windows[xid].discard(fs_atom)

    def is_fullscreen(self, xid: int) -> bool:
        with self._lock:
            fs_atom = self.intern_atom("_NET_WM_STATE_FULLSCREEN")
            return fs_atom in self.windows.get(xid, set())

    def exit_client(
        self, xid: int, fallback_active: typing.Optional[int] = None
    ) -> None:
        with self._lock:
            self.properties.pop(xid, None)
            self.windows.pop(xid, None)
            if self.active_window == xid:
                self.active_window = fallback_active

    def present_break_window(self) -> int:
        with self._lock:
            fs_atom = self.intern_atom("_NET_WM_STATE_FULLSCREEN")
            if self._clear_fullscreen_on_present:
                for xid, states in self.windows.items():
                    if xid not in self.break_windows:
                        states.discard(fs_atom)
            break_xid = self._next_xid
            self._next_xid += 1
            self.windows[break_xid] = {fs_atom}
            self.break_windows.add(break_xid)
            self.active_window = break_xid
            return break_xid

    def destroy_break_window(
        self, break_xid: int, fallback_active: typing.Optional[int] = None
    ) -> None:
        with self._lock:
            self.break_windows.discard(break_xid)
            self.windows.pop(break_xid, None)
            if self.active_window == break_xid:
                if fallback_active is not None and fallback_active in self.windows:
                    self.active_window = fallback_active
                else:
                    remaining = [
                        xid for xid in self.windows if xid not in self.break_windows
                    ]
                    self.active_window = remaining[0] if remaining else None

    def get_root_property(
        self, prop: int, proptype: int
    ) -> typing.Optional[SimpleNamespace]:
        with self._lock:
            if (
                prop == self.intern_atom("_NET_ACTIVE_WINDOW")
                and proptype == Xlib.Xatom.WINDOW
            ):
                if self.active_window is None:
                    return None
                return SimpleNamespace(value=array("I", [self.active_window]))
            return None

    def get_window_property(
        self, xid: int, prop: int, proptype: int
    ) -> typing.Optional[SimpleNamespace]:
        with self._lock:
            if xid not in self.windows:
                raise _SimulatedBadWindow(xid)
            if (prop, proptype) in self.properties.get(xid, {}):
                return SimpleNamespace(value=self.properties[xid][prop, proptype])
            if (
                prop == self.intern_atom("_NET_WM_STATE")
                and proptype == Xlib.Xatom.ATOM
            ):
                states = sorted(self.windows[xid])
                if not states:
                    return None
                return SimpleNamespace(value=array("I", states))
            return None

    def handle_send_event(self, event: typing.Any, event_mask: int) -> None:
        with self._lock:
            required_mask = (
                Xlib.X.SubstructureRedirectMask | Xlib.X.SubstructureNotifyMask
            )
            if (event_mask & required_mask) != required_mask:
                return
            target_xid = int(getattr(event.window, "id", event.window))
            client_type = int(event.client_type)
            fmt, raw_values = event.data
            values = [int(v) for v in raw_values]
            self.client_messages.append((target_xid, client_type, values))

            net_wm_state = self.intern_atom("_NET_WM_STATE")
            fs_atom = self.intern_atom("_NET_WM_STATE_FULLSCREEN")
            if client_type != net_wm_state or fmt != 32:
                return
            if target_xid not in self.windows:
                return
            action, prop1, prop2 = values[0], values[1], values[2]
            if fs_atom not in (prop1, prop2):
                return
            if action == 1:
                # Only allow fullscreen restore after break windows are gone on X11.
                if not self.break_windows:
                    self.windows[target_xid].add(fs_atom)
            elif action == 0:
                self.windows[target_xid].discard(fs_atom)
            elif action == 2:
                if fs_atom in self.windows[target_xid]:
                    self.windows[target_xid].discard(fs_atom)
                elif not self.break_windows:
                    self.windows[target_xid].add(fs_atom)


class _FakeGdkDisplay:
    def __init__(
        self,
        x11_display: _FakeI3X11Display,
        monitor_count: int = 2,
        fallback_active: typing.Optional[int] = None,
    ) -> None:
        self._x11_display = x11_display
        self._fallback_active = fallback_active
        self._monitors = [
            SimpleNamespace(
                get_geometry=lambda: SimpleNamespace(width=1920, height=1080)
            )
            for _ in range(monitor_count)
        ]
        self._pending_destroys: list[int] = []

    def get_monitors(self) -> list[SimpleNamespace]:
        return self._monitors

    def queue_destroy(self, break_xid: int) -> None:
        self._pending_destroys.append(break_xid)

    def flush(self) -> None:
        pending = list(self._pending_destroys)
        self._pending_destroys.clear()
        for break_xid in pending:
            self._x11_display.destroy_break_window(
                break_xid, fallback_active=self._fallback_active
            )

    def sync(self) -> None:
        self.flush()


class _FakeBreakScreenWindow:
    def __init__(
        self,
        x11_display: _FakeI3X11Display,
        gdk_display: _FakeGdkDisplay,
    ) -> None:
        self._x11_display = x11_display
        self._gdk_display = gdk_display
        self.xid: typing.Optional[int] = None
        self.destroyed = False

    def set_title(self, title: str) -> None:
        return None

    def configure_opacity(self, opacity: float, fade_in: bool) -> None:
        return None

    def present(self) -> None:
        self.xid = self._x11_display.present_break_window()

    def fullscreen_on_monitor(self, monitor: typing.Any) -> None:
        return None

    def set_focus(self, widget: typing.Any) -> None:
        return None

    def get_surface(self) -> None:
        return None

    def start_fade_in(self) -> None:
        return None

    def stop_fade_in(self) -> None:
        return None

    def destroy(self) -> None:
        self.destroyed = True
        if self.xid is not None:
            self._gdk_display.queue_destroy(self.xid)
            self.xid = None


def create_break_screen() -> BreakScreen:
    context = mock.Mock(is_wayland=True)
    return BreakScreen(mock.Mock(), context, mock.Mock(), mock.Mock())


def _create_x11_break_screen(
    monkeypatch: pytest.MonkeyPatch,
    x11_display: _FakeI3X11Display,
    monitor_count: int = 2,
    fallback_active: typing.Optional[int] = None,
) -> BreakScreen:
    gdk_display = _FakeGdkDisplay(
        x11_display, monitor_count=monitor_count, fallback_active=fallback_active
    )
    monkeypatch.setattr(Xlib.display, "Display", lambda: x11_display)
    monkeypatch.setattr(
        break_screen_module.Gdk.Display, "get_default", lambda: gdk_display
    )
    monkeypatch.setattr(
        break_screen_module,
        "BreakScreenWindow",
        lambda *_args, **_kwargs: _FakeBreakScreenWindow(x11_display, gdk_display),
    )
    context = mock.Mock(is_wayland=False, desktop="unknown")
    context.get.side_effect = lambda _key, default=None: default
    return BreakScreen(mock.Mock(), context, mock.Mock(), mock.Mock())


def _make_break() -> Break:
    return Break(BreakType.SHORT_BREAK, "Rest your eyes", 20, 15, None, None)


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


def test_i3_x11_restores_fullscreen_client_after_break(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    x11 = _FakeI3X11Display()
    client_xid = 0x1001
    other_xid = 0x1002
    x11.add_client(client_xid, fullscreen=True, active=True)
    x11.add_client(other_xid, fullscreen=False, active=False)
    break_screen = _create_x11_break_screen(
        monkeypatch, x11, monitor_count=2, fallback_active=other_xid
    )

    try:
        break_screen.show_message(_make_break(), "", [])
        assert len(break_screen.windows) == 2
        assert not x11.is_fullscreen(client_xid)
        assert x11.active_window in x11.break_windows

        break_screen.close()

        assert break_screen.windows == []
        assert x11.is_fullscreen(client_xid)
        assert not x11.is_fullscreen(other_xid)
        assert len(x11.client_messages) == 1
        assert x11.client_messages[0][0] == client_xid

        # Saved XID is consumed on close, so a second close does not re-fullscreen.
        x11.set_fullscreen(client_xid, False)
        break_screen.close()
        assert not x11.is_fullscreen(client_xid)
        assert len(x11.client_messages) == 1
    finally:
        break_screen.release_keyboard()


def test_i3_x11_keeps_initially_tiled_client_unfullscreened(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    x11 = _FakeI3X11Display()
    tiled_xid = 0x1001
    x11.add_client(tiled_xid, fullscreen=False, active=True)
    break_screen = _create_x11_break_screen(monkeypatch, x11, monitor_count=2)

    try:
        break_screen.show_message(_make_break(), "", [])
        break_screen.close()

        assert not x11.is_fullscreen(tiled_xid)
        assert x11.client_messages == []
    finally:
        break_screen.release_keyboard()


@pytest.mark.parametrize("reuse_xid", [False, True])
def test_i3_x11_skips_restore_when_fullscreen_client_exits_during_break(
    monkeypatch: pytest.MonkeyPatch,
    reuse_xid: bool,
) -> None:
    x11 = _FakeI3X11Display()
    client_xid = 0x1001
    fallback_xid = 0x1002
    x11.add_client(client_xid, fullscreen=True, active=True)
    x11.add_client(fallback_xid, fullscreen=False, active=False)
    break_screen = _create_x11_break_screen(
        monkeypatch, x11, monitor_count=2, fallback_active=fallback_xid
    )

    try:
        break_screen.show_message(_make_break(), "", [])
        x11.exit_client(client_xid)
        if reuse_xid:
            x11.add_client(client_xid, fullscreen=False)
        break_screen.close()

        if reuse_xid:
            assert not x11.is_fullscreen(client_xid)

        assert not x11.is_fullscreen(fallback_xid)
        assert x11.client_messages == []

        # Second close remains harmless after consuming the exited client's XID.
        break_screen.close()
        assert not x11.is_fullscreen(fallback_xid)
        assert x11.client_messages == []
    finally:
        break_screen.release_keyboard()


def test_i3_x11_skips_restore_when_client_retains_fullscreen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    x11 = _FakeI3X11Display(clear_fullscreen_on_present=False)
    client_xid = 0x1001
    x11.add_client(client_xid, fullscreen=True, active=True)
    break_screen = _create_x11_break_screen(monkeypatch, x11, monitor_count=1)

    try:
        break_screen.show_message(_make_break(), "", [])
        break_screen.close()

        assert x11.is_fullscreen(client_xid)
        assert x11.client_messages == []
    finally:
        break_screen.release_keyboard()
