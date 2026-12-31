import os

import pytest
from gi.repository import Gio, GLib

from safeeyes import utility
from safeeyes.configuration import Config


@pytest.fixture
def autostart_dir(tmp_path, monkeypatch):
    """Use a temporary home directory with an installed desktop file."""
    desktop_file = tmp_path / "installed.desktop"
    desktop_file.touch()
    monkeypatch.setattr(utility, "HOME_DIRECTORY", str(tmp_path))
    monkeypatch.setattr(utility, "SYSTEM_DESKTOP_FILE", str(desktop_file))
    monkeypatch.setattr(utility, "is_flatpak", lambda: False)
    directory = tmp_path / ".config" / "autostart"
    directory.mkdir(parents=True)
    return directory


ENTRY = "io.github.slgobinath.SafeEyes.desktop"
OBSOLETE_ENTRY = "safeeyes.desktop"


def test_request_and_disable_autostart(autostart_dir):
    Config.request_autostart()
    assert os.readlink(autostart_dir / ENTRY) == utility.SYSTEM_DESKTOP_FILE

    Config.disable_autostart()
    assert os.listdir(autostart_dir) == []

    # A normal start must not turn it on again
    Config._create_startup_entry(force=False)
    assert os.listdir(autostart_dir) == []


def test_disable_autostart_removes_broken_and_obsolete_links(autostart_dir):
    (autostart_dir / ENTRY).symlink_to("/nonexistent/new.desktop")
    (autostart_dir / OBSOLETE_ENTRY).symlink_to("/nonexistent/old.desktop")

    Config.disable_autostart()
    assert os.listdir(autostart_dir) == []


def test_changes_are_logged(autostart_dir, caplog):
    caplog.set_level("DEBUG")

    Config.request_autostart()
    assert f"Creating startup entry {autostart_dir / ENTRY}" in caplog.text

    Config.disable_autostart()
    assert f"Deleting startup entry {autostart_dir / ENTRY}" in caplog.text
    assert f"No startup entry to delete at {autostart_dir / OBSOLETE_ENTRY}" in (
        caplog.text
    )


def test_broken_link_is_repaired(autostart_dir):
    (autostart_dir / ENTRY).symlink_to("/nonexistent/new.desktop")

    Config._create_startup_entry(force=False)
    assert os.readlink(autostart_dir / ENTRY) == utility.SYSTEM_DESKTOP_FILE


@pytest.mark.parametrize("force", [False, True])
def test_obsolete_link_is_replaced(autostart_dir, force):
    (autostart_dir / OBSOLETE_ENTRY).symlink_to(utility.SYSTEM_DESKTOP_FILE)

    Config._create_startup_entry(force=force)
    assert os.listdir(autostart_dir) == [ENTRY]


def test_missing_portal_does_not_raise(monkeypatch):
    def bus_get_sync(*args):
        raise GLib.Error("no portal")

    monkeypatch.setattr(utility, "is_flatpak", lambda: True)
    monkeypatch.setattr(Gio, "bus_get_sync", bus_get_sync)

    # Used on the first start, without a callback
    Config._enable_autostart_initial()

    failures = []
    Config.request_autostart(on_failure=lambda: failures.append("request"))
    Config.disable_autostart(on_failure=lambda: failures.append("disable"))
    assert failures == ["request", "disable"]


@pytest.mark.parametrize(
    "requested, response, fails",
    [
        (True, (0, {"background": True, "autostart": True}), False),
        (False, (0, {"background": True, "autostart": False}), False),
        (True, (0, {"background": True, "autostart": False}), True),
        (True, (1, {"background": False, "autostart": False}), True),
        (False, (2, {}), True),
    ],
)
def test_portal_response(requested, response, fails):
    failures = []
    Config._Config__receive_autostart(
        *response, requested, lambda: failures.append(True)
    )
    assert bool(failures) == fails
