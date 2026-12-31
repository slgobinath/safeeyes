import json
import os

import pytest

from safeeyes import utility
from safeeyes.configuration import Config
from safeeyes.safeeyes import SafeEyes

GIB = 1024**3


def set_ram(monkeypatch, size):
    values = {"SC_PHYS_PAGES": size // 4096, "SC_PAGE_SIZE": 4096}
    monkeypatch.setattr(utility.os, "sysconf", values.__getitem__)


@pytest.fixture
def config_file(monkeypatch, tmp_path):
    path = tmp_path / "safeeyes.json"
    monkeypatch.setattr(utility, "CONFIG_DIRECTORY", str(tmp_path))
    monkeypatch.setattr(utility, "CONFIG_FILE_PATH", str(path))
    monkeypatch.setattr(utility, "USER_PLUGINS_DIR", str(tmp_path / "plugins"))
    # Do not touch the real autostart entry
    monkeypatch.setattr(Config, "_enable_autostart_initial", lambda: None)
    monkeypatch.setattr(Config, "_create_startup_entry", lambda force=False: None)
    return path


@pytest.mark.parametrize(
    "size, low", [(2 * GIB, True), (4 * GIB, True), (4 * GIB + 4096, False)]
)
def test_low_memory_limit(monkeypatch, size, low):
    set_ram(monkeypatch, size)
    assert utility.has_low_memory() is low


def test_unknown_memory_is_low(monkeypatch):
    monkeypatch.setattr(utility.os, "sysconf", lambda name: -1)
    assert utility.has_low_memory()

    def unsupported(name):
        raise ValueError("unrecognized configuration name")

    monkeypatch.setattr(utility.os, "sysconf", unsupported)
    assert utility.has_low_memory()


@pytest.mark.parametrize("size, enabled", [(4 * GIB, False), (8 * GIB, True)])
def test_new_config_depends_on_memory(monkeypatch, config_file, size, enabled):
    set_ram(monkeypatch, size)
    Config.load()

    saved = json.loads(config_file.read_text())
    assert saved["gpu_rendering"] is enabled
    assert saved["fade_in_break_screen"] is enabled


def test_existing_choices_are_kept(monkeypatch, config_file):
    set_ram(monkeypatch, 2 * GIB)
    # The user explicitly enabled both
    user_config = utility.load_json(utility.SYSTEM_CONFIG_FILE_PATH)
    config_file.write_text(json.dumps(user_config))

    config = Config.load()
    assert config.get("gpu_rendering") is True
    assert config.get("fade_in_break_screen") is True


@pytest.mark.parametrize("config_version", [None, "6.0.4"])
@pytest.mark.parametrize(
    "size, fade_in, expected_gpu, expected_fade_in",
    [
        (2 * GIB, True, False, False),
        (8 * GIB, True, True, True),
        (8 * GIB, False, True, False),
    ],
)
def test_config_from_before_the_gpu_setting(
    monkeypatch,
    config_file,
    config_version,
    size,
    fade_in,
    expected_gpu,
    expected_fade_in,
):
    set_ram(monkeypatch, size)
    user_config = utility.load_json(utility.SYSTEM_CONFIG_FILE_PATH)
    del user_config["gpu_rendering"]
    user_config["fade_in_break_screen"] = fade_in
    if config_version is not None:
        user_config["meta"]["config_version"] = config_version
    config_file.write_text(json.dumps(user_config))

    Config.load()
    saved = json.loads(config_file.read_text())
    assert saved["gpu_rendering"] is expected_gpu
    assert saved["fade_in_break_screen"] is expected_fade_in


def test_fade_in_can_be_enabled_again(monkeypatch, config_file):
    set_ram(monkeypatch, 2 * GIB)
    user_config = utility.load_json(utility.SYSTEM_CONFIG_FILE_PATH)
    del user_config["gpu_rendering"]
    config_file.write_text(json.dumps(user_config))

    config = Config.load()
    assert config.get("fade_in_break_screen") is False
    config.set("fade_in_break_screen", True)
    config.save()

    config = Config.load()
    assert config.get("gpu_rendering") is False
    assert config.get("fade_in_break_screen") is True


@pytest.mark.parametrize(
    "gpu_rendering, environment, expected",
    [(False, None, "cairo"), (True, None, None), (False, "gl", "gl")],
)
def test_renderer(monkeypatch, gpu_rendering, environment, expected):
    # Restores the variable after the test, even if it was unset before
    monkeypatch.setenv("GSK_RENDERER", environment or "")
    if environment is None:
        del os.environ["GSK_RENDERER"]

    class App:
        config = Config({"gpu_rendering": gpu_rendering}, {})

    SafeEyes._initialize_renderer(App())
    assert os.environ.get("GSK_RENDERER") == expected


def test_release_memory_without_glibc(monkeypatch):
    # For example musl does not have malloc_trim
    monkeypatch.setattr(utility.ctypes, "CDLL", lambda name: object())
    utility.release_memory()


def test_release_memory_later_is_scheduled_once(monkeypatch):
    callbacks = []
    released = []

    def add_timeout(seconds, callback):
        callbacks.append(callback)
        return len(callbacks)

    monkeypatch.setattr(utility.GLib, "timeout_add_seconds", add_timeout)
    monkeypatch.setattr(utility, "release_memory", lambda: released.append(True))
    monkeypatch.setattr(utility, "_release_memory_source", None)

    utility.release_memory_later()
    utility.release_memory_later()
    assert len(callbacks) == 1

    assert callbacks[0]() is utility.GLib.SOURCE_REMOVE
    assert released == [True]

    utility.release_memory_later()
    assert len(callbacks) == 2
