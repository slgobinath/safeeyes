from pathlib import Path
from xml.etree import ElementTree


TEMPLATE = Path(__file__).parents[1] / "glade" / "settings_dialog.glade"


def enabled(widget: ElementTree.Element, name: str) -> bool:
    value = widget.findtext(f"property[@name='{name}']", "0")
    return value.lower() in ("1", "true", "yes")


def test_settings_labels_can_shrink_without_clipping_controls():
    template = ElementTree.parse(TEMPLATE)
    # Translated plugin descriptions can be wider than the entire Settings page.
    stack = template.find(".//object[@id='stack']")
    assert stack is not None
    assert stack.findtext("property[@name='hhomogeneous']") == "0"
    settings = stack.find(".//object[@id='box_settings']")
    assert settings is not None

    sections = settings.findall(
        "./child/object[@class='GtkFrame']/child/object[@class='GtkBox']"
    )
    assert len(sections) == 3
    for section in sections:
        assert not enabled(section, "homogeneous")
        rows = section.findall("./child/object[@class='GtkBox']")
        assert rows
        for row in rows:
            assert not enabled(row, "homogeneous")
            label, *controls = row.findall("./child/object")
            assert label.get("class") == "GtkLabel"
            assert enabled(label, "hexpand")
            assert label.findtext("property[@name='xalign']") == "0"
            for control in controls:
                assert not enabled(control, "hexpand")
            assert controls[-1].findtext("property[@name='halign']") == "end"

        # Include the long-break notice as well as the control labels.
        for label in section.findall(".//object[@class='GtkLabel']"):
            assert enabled(label, "wrap")
            assert label.findtext("property[@name='wrap-mode']") == "word-char"
