"""Reusable UI helpers for the Aurora interface."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gio", "2.0")
from gi.repository import Adw, Gio, Gtk  # noqa: E402


def icon_button(
    icon_name: str,
    tooltip: str,
    callback: Callable | None = None,
    css_class: str | None = None,
) -> Gtk.Button:
    button = Gtk.Button(
        child=Gtk.Image(icon_name=icon_name, icon_size=Gtk.IconSize.NORMAL),
        tooltip_text=tooltip,
        has_frame=False,
    )
    button.add_css_class("flat")
    if css_class:
        button.add_css_class(css_class)
    if callback:
        button.connect("clicked", callback)
    return button


def text_button(label: str, callback: Callable | None = None, style: str = "flat") -> Gtk.Button:
    button = Gtk.Button(label=label)
    button.add_css_class(style)
    if callback:
        button.connect("clicked", callback)
    return button


def window_for(parent: Gtk.Widget | None) -> Gtk.Window | None:
    """Return the Gtk.Window behind a widget or Adw.Dialog.

    Gtk.FileDialog and Adw.MessageDialog need a real Gtk.Window as their
    transient parent; Adw.Dialog itself is only a Gtk.Widget and passing it
    directly raises a TypeError.
    """
    if isinstance(parent, Gtk.Window):
        return parent
    if isinstance(parent, Gtk.Widget):
        root = parent.get_root()
        if isinstance(root, Gtk.Window):
            return root
        native = parent.get_native()
        if isinstance(native, Gtk.Window):
            return native
    return None


def show_error(parent: Gtk.Widget, title: str, message: str) -> None:
    dialog = Adw.AlertDialog(heading=title, body=message)
    dialog.add_response("ok", "OK")
    dialog.set_default_response("ok")
    dialog.set_close_response("ok")
    dialog.present(parent)


def confirm(
    parent: Gtk.Widget,
    title: str,
    message: str,
    destructive_label: str,
    callback: Callable,
) -> None:
    dialog = Adw.AlertDialog(heading=title, body=message)
    dialog.add_response("cancel", "Cancel")
    dialog.add_response("confirm", destructive_label)
    dialog.set_response_appearance("confirm", Adw.ResponseAppearance.DESTRUCTIVE)
    dialog.set_default_response("cancel")
    dialog.set_close_response("cancel")

    def on_response(_dialog, response: str) -> None:
        if response == "confirm":
            callback()

    dialog.connect("response", on_response)
    dialog.present(parent)


def file_filter(name: str, *patterns: str) -> Gtk.FileFilter:
    result = Gtk.FileFilter()
    result.set_name(name)
    for pattern in patterns:
        result.add_pattern(pattern)
    return result


def pick_path(
    parent: Gtk.Widget,
    title: str,
    callback: Callable[[str], None],
    folder: bool = False,
    filters: list[Gtk.FileFilter] | None = None,
    initial: str = "",
) -> None:
    dialog = Gtk.FileDialog(title=title)
    if initial:
        path = Path(initial).expanduser()
        starting_folder = path if path.is_dir() else path.parent
        if starting_folder.is_dir():
            dialog.set_initial_folder(Gio.File.new_for_path(str(starting_folder)))
    if filters:
        store = Gio.ListStore.new(Gtk.FileFilter)
        for item in filters:
            store.append(item)
        dialog.set_filters(store)

    def finish(source, result, _data) -> None:
        try:
            selected = source.select_folder_finish(result) if folder else source.open_finish(result)
        except Exception:
            return  # the user canceled
        if selected and selected.get_path():
            callback(selected.get_path())

    window = window_for(parent)
    if folder:
        dialog.select_folder(window, None, finish, None)
    else:
        dialog.open(window, None, finish, None)
