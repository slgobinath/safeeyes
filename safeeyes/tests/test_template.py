import gc
import weakref

from safeeyes.ui.template import WeakCallback


class Widget:
    def __init__(self):
        self.calls = []

    @WeakCallback
    def on_clicked(self, *args):
        self.calls.append(args)
        return True


def test_callback_does_not_keep_the_widget_alive():
    widget = Widget()
    # GTK holds on to the bound method in the same way
    handler = widget.on_clicked
    widget_ref = weakref.ref(widget)

    assert handler("button", 1) is True
    assert widget.calls == [("button", 1)]

    del widget
    gc.collect()
    assert widget_ref() is None
    # The signal can still be emitted while GTK destroys the widget
    assert handler("button", 1) is None


def test_callback_can_be_called_directly():
    widget = Widget()
    assert widget.on_clicked() is True
    assert widget.calls == [()]
