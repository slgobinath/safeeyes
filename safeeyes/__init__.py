def _load_gtk_layer_shell():
    """Load gtk4-layre-shell library.

    For GTK4 Layer Shell to get linked before libwayland-client
    we must explicitly load it before importing with gi.
    https://github.com/wmww/gtk4-layer-shell/blob/main/linking.md#python
    """
    from ctypes import CDLL
    from ctypes.util import find_library

    candidates = []

    if library := find_library("gtk4-layer-shell"):
        candidates.append(library)

    candidates.extend(
        [
            "libgtk4-layer-shell.so.0",
            "libgtk4-layer-shell.so",
        ]
    )

    for library in candidates:
        try:
            CDLL(library)  # or the full path if needed
        except (OSError, ValueError):
            pass
        else:
            print("layer shell loaded")
            break


_load_gtk_layer_shell()
