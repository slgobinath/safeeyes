# SPDX-License-Identifier: GPL-3.0-or-later

import json
import subprocess
from unittest import mock

import pytest

from safeeyes import utility
from safeeyes.plugins.donotdisturb import dependency_checker, plugin, screenshare

WEBCAM = {
    "media.class": "Video/Source",
    "media.role": "Camera",
    "node.name": "v4l2_input.pci-0000_00_14.0-usb-0_6_1.0",
    "node.description": "Studio Monitor Webcam (V4L2)",
}
# As reported by pw-dump for a screen cast of KWin 6.6
KWIN_SCREENCAST = {
    "media.class": "Stream/Output/Video",
    "node.name": "kwin_wayland",
    "media.name": "kwin-screencast-Virtual-0",
}


def pw_node(props):
    return {"id": 34, "type": "PipeWire:Interface:Node", "info": {"props": props}}


def set_pw_dump(monkeypatch, pw_objects) -> mock.Mock:
    run = mock.Mock(return_value=mock.Mock(stdout=json.dumps(pw_objects).encode()))
    monkeypatch.setattr(screenshare.subprocess, "run", run)
    return run


def init_plugin(monkeypatch, is_wayland=True, is_fullscreen=False, **settings):
    monkeypatch.setattr(utility, "IS_WAYLAND", is_wayland)
    monkeypatch.setattr(utility, "DESKTOP_ENVIRONMENT", "sway")
    for name in ("is_active_window_skipped_wayland", "is_active_window_skipped_xorg"):
        monkeypatch.setattr(plugin, name, lambda pre_break: is_fullscreen)

    config = {
        "skip_break_windows": "",
        "take_break_windows": "",
        "unfullscreen": True,
        "while_on_battery": False,
        "while_screen_sharing": True,
    }
    plugin.init({}, {}, config | settings)


@pytest.mark.parametrize(
    "props",
    [
        KWIN_SCREENCAST,
        {"media.class": "Stream/Output/Video", "media.name": "meta-screen-cast-src"},
        {"media.class": "Stream/Output/Video", "media.name": "niri-screen-cast-src"},
        {"media.class": "Video/Source", "media.name": "xdpw-stream-a1B2c3"},
        {"media.class": "Video/Source", "media.name": "xdph-streaming-a1B2c3"},
        {"media.class": "Video/Source", "media.name": "cosmic-screencast"},
    ],
)
def test_screen_sharing_is_detected(monkeypatch, props):
    set_pw_dump(monkeypatch, [pw_node(WEBCAM), pw_node(props)])

    assert screenshare.is_screen_shared()


@pytest.mark.parametrize(
    "pw_objects",
    [
        [],
        [pw_node(WEBCAM)],
        [pw_node({"media.class": "Stream/Output/Audio", "media.name": "Playback"})],
        [{"id": 34, "type": "PipeWire:Interface:Node", "info": None}],
        [{"id": 0, "type": "PipeWire:Interface:Core", "info": {"props": {}}}],
    ],
)
def test_other_nodes_are_not_screen_sharing(monkeypatch, pw_objects):
    set_pw_dump(monkeypatch, pw_objects)

    assert not screenshare.is_screen_shared()


@pytest.mark.parametrize(
    "error",
    [
        FileNotFoundError("pw-dump"),
        subprocess.CalledProcessError(1, "pw-dump"),
        subprocess.TimeoutExpired("pw-dump", 2),
    ],
)
def test_failing_pw_dump_is_not_screen_sharing(monkeypatch, error):
    set_pw_dump(monkeypatch, []).side_effect = error

    assert not screenshare.is_screen_shared()


def test_breaks_are_skipped_while_sharing(monkeypatch):
    set_pw_dump(monkeypatch, [pw_node(KWIN_SCREENCAST)])
    init_plugin(monkeypatch)

    assert plugin.on_pre_break(None)
    assert plugin.on_start_break(None)


@pytest.mark.parametrize(
    "settings", [{"while_screen_sharing": False}, {"is_wayland": False}]
)
def test_sharing_is_ignored_when_disabled_or_on_x11(monkeypatch, settings):
    run = set_pw_dump(monkeypatch, [pw_node(KWIN_SCREENCAST)])
    init_plugin(monkeypatch, **settings)

    assert not plugin.on_pre_break(None)
    run.assert_not_called()


@pytest.mark.parametrize("is_fullscreen", [False, True])
def test_do_not_disturb_works_without_pw_dump(monkeypatch, is_fullscreen):
    monkeypatch.setenv("PATH", "")
    init_plugin(monkeypatch, is_fullscreen=is_fullscreen)

    assert plugin.on_pre_break(None) == is_fullscreen
    assert plugin.on_start_break(None) == is_fullscreen


def test_sharing_is_detected_without_wlrctl(monkeypatch):
    set_pw_dump(monkeypatch, [pw_node(KWIN_SCREENCAST)])
    monkeypatch.setenv("PATH", "")
    find_fullscreen = plugin.is_active_window_skipped_wayland
    init_plugin(monkeypatch)
    monkeypatch.setattr(plugin, "is_active_window_skipped_wayland", find_fullscreen)

    assert not find_fullscreen(True)
    assert plugin.on_pre_break(None)


@pytest.mark.parametrize(
    "desktop, installed, loads, hinted",
    [
        ("sway", ["wlrctl", "pw-dump"], True, []),
        ("sway", ["wlrctl"], True, ["pw-dump"]),
        ("sway", ["pw-dump"], True, ["wlrctl"]),
        ("sway", [], False, ["wlrctl", "pw-dump"]),
        ("gnome", ["pw-dump"], True, []),
        ("gnome", [], True, ["pw-dump"]),
        ("kde", [], True, ["pw-dump"]),
        ("x11", [], True, []),
    ],
)
def test_dependencies(monkeypatch, desktop, installed, loads, hinted):
    monkeypatch.syspath_prepend(utility.SYSTEM_PLUGINS_DIR)
    monkeypatch.setattr(utility, "command_exist", lambda c: c in installed)
    monkeypatch.setattr(utility, "IS_WAYLAND", desktop != "x11")
    monkeypatch.setattr(utility, "DESKTOP_ENVIRONMENT", desktop)

    [config] = utility.load_plugins_config(
        {"plugins": [{"id": "donotdisturb", "enabled": True, "settings": {}}]}
    )

    assert config["error"] == (not loads)
    key = "optional_dependencies_hint" if loads else "dependency_description"
    dependency = config["meta"][key]
    message = dependency.message if dependency else ""
    assert [tool for tool in ("wlrctl", "pw-dump") if tool in message] == hinted


def test_no_pw_dump_hint_when_sharing_is_ignored(monkeypatch):
    monkeypatch.setattr(utility, "command_exist", lambda c: False)
    monkeypatch.setattr(utility, "IS_WAYLAND", True)
    monkeypatch.setattr(utility, "DESKTOP_ENVIRONMENT", "gnome")

    settings = {"while_screen_sharing": False}
    assert dependency_checker.optional_dependencies_hint({}, settings) is None


def test_existing_users_get_the_setting(monkeypatch, tmp_path):
    monkeypatch.setattr(utility, "USER_PLUGINS_DIR", str(tmp_path))
    config = utility.load_json(utility.SYSTEM_CONFIG_FILE_PATH)
    dnd = next(p for p in config["plugins"] if p["id"] == "donotdisturb")
    dnd["version"] = "0.0.3"
    dnd["settings"] = {"while_on_battery": True}

    utility.merge_plugins(config)

    assert dnd["settings"]["while_screen_sharing"] is True
    assert dnd["settings"]["while_on_battery"] is True
