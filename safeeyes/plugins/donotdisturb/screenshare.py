# Safe Eyes is a utility to remind you to take break frequently
# to protect your eyes from eye strain.

# Copyright (C) 2025  Archisman Panigrahi <apandada1@gmail.com>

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
"""Detect whether the screen is being shared.

On Wayland, screen sharing goes through a PipeWire stream which is created by the
compositor or its desktop portal, and which only exists while sharing. There is no
API to ask for these, so they are recognized by the name of the stream.

X11 applications can read the screen directly, which cannot be detected.
"""

import json
import logging
import subprocess
import typing

from safeeyes import utility

# The media class cannot be used to find these: some set Video/Source, which is also
# used by webcams, and the others get PipeWire's default of Stream/Output/Video.
SCREENCAST_STREAM_NAMES = (
    "meta-screen-cast-src",  # GNOME (mutter), Cinnamon (muffin)
    "kwin-screencast-",  # KDE
    "niri-screen-cast-src",  # niri
    "cosmic-screencast",  # COSMIC
    "xdpw-stream-",  # xdg-desktop-portal-wlr: sway and other wlroots compositors
    "xdph-streaming-",  # xdg-desktop-portal-hyprland
)

# This runs on the main thread, so do not let an unresponsive PipeWire block it
PW_DUMP_TIMEOUT_SECONDS = 2


def _is_screencast_node(pw_object: dict[str, typing.Any]) -> bool:
    if pw_object.get("type") != "PipeWire:Interface:Node":
        return False

    # info is null for objects that are being removed
    props = (pw_object.get("info") or {}).get("props") or {}
    return str(props.get("media.name", "")).startswith(SCREENCAST_STREAM_NAMES)


def is_screen_shared() -> bool:
    """Check whether the screen is shared, or False if that cannot be determined."""
    if not utility.command_exist("pw-dump"):
        logging.info("Could not find pw-dump needed to detect screen sharing")
        return False

    try:
        output = subprocess.run(
            ["pw-dump"],
            check=True,
            capture_output=True,
            timeout=PW_DUMP_TIMEOUT_SECONDS,
        ).stdout
        pw_objects = json.loads(output)
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        # For example, Flatpak has pw-dump, but may not have access to PipeWire
        logging.info("Unable to detect screen sharing: %s", e)
        return False

    return any(_is_screencast_node(pw_object) for pw_object in pw_objects)
