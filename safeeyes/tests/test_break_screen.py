import pytest

from safeeyes.ui.break_screen import _get_break_screen_rendering_settings


@pytest.mark.parametrize(
    ("desktop", "fade_in_enabled", "expected"),
    [
        ("kde", True, (1.0, False)),
        ("kde", False, (1.0, False)),
        ("gnome", True, (1.0, True)),
        ("gnome", False, (1.0, False)),
    ],
)
def test_break_screen_rendering_settings(
    desktop: str, fade_in_enabled: bool, expected: tuple[float, bool]
) -> None:
    assert _get_break_screen_rendering_settings(desktop, fade_in_enabled) == expected
