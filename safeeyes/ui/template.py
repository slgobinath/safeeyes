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
"""Helpers for Gtk.Template."""

import typing
import weakref

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk


class WeakCallback:
    """A method which does not keep its instance alive when it is bound."""

    def __init__(self, func: typing.Callable) -> None:
        self.__func = func

    def __get__(
        self, instance: typing.Any, owner: typing.Optional[type] = None
    ) -> typing.Any:
        if instance is None:
            return self

        func = self.__func
        instance_ref = weakref.ref(instance)

        def call(*args: typing.Any) -> typing.Any:
            target = instance_ref()
            if target is None:
                return None
            return func(target, *args)

        return call


def template_callback(func: typing.Callable) -> typing.Any:
    """Use this instead of Gtk.Template.Callback().

    PyGObject passes the bound method to GTK, which keeps the widget alive forever.
    The garbage collector can not see this reference, so windows would never be freed
    after closing them.
    """
    return Gtk.Template.Callback()(typing.cast(typing.Callable, WeakCallback(func)))
