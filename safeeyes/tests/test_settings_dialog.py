from pathlib import Path
from xml.etree import ElementTree


GLADE = Path(__file__).parents[1] / "glade"
TEMPLATE = GLADE / "settings_dialog.glade"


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
    assert len(sections) == 4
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


def test_page_dropdown_replaces_page_buttons_only_on_narrow_monitors():
    header = ElementTree.parse(TEMPLATE).find(".//object[@id='header_bar']")
    assert header is not None

    # Desktop is the default; the dialog swaps the two when it is realized.
    switcher = header.find(".//object[@id='stack_switcher']")
    assert switcher is not None
    assert enabled(switcher, "visible")
    dropdown = header.find(".//object[@id='dropdown_pages']")
    assert dropdown is not None
    assert not enabled(dropdown, "visible")


def test_ok_apply_cancel_row_is_not_sized_by_its_widest_button():
    buttons = ElementTree.parse(TEMPLATE).find(".//object[@id='buttonbox']")
    assert buttons is not None
    assert not enabled(buttons, "homogeneous")


def test_break_plugin_and_plugin_setting_rows_wrap():
    for template, label_ids in (
        ("item_break.glade", ["lbl_name"]),
        (
            "item_plugin.glade",
            ["lbl_plugin_name", "lbl_plugin_description", "lbl_plugin_extra_link"],
        ),
        ("item_int.glade", ["lbl_name"]),
        ("item_text.glade", ["lbl_name"]),
        ("item_bool.glade", ["lbl_name"]),
    ):
        tree = ElementTree.parse(GLADE / template)
        for label_id in label_ids:
            label = tree.find(f".//object[@id='{label_id}']")
            assert label is not None
            assert enabled(label, "wrap")
            assert label.findtext("property[@name='wrap-mode']") == "word-char"


def test_plugin_setting_rows_give_the_label_the_free_width():
    for template in ("item_int.glade", "item_text.glade", "item_bool.glade"):
        row = ElementTree.parse(GLADE / template).find("template")
        assert row is not None
        assert not enabled(row, "homogeneous")
        label = row.find(".//object[@id='lbl_name']")
        assert label is not None
        assert enabled(label, "hexpand")
