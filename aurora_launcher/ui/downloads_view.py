"""Download manager view."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402

from ..downloads import ACTIVE, DownloadManager, DownloadTask  # noqa: E402
from ..utils import human_size  # noqa: E402
from .helpers import icon_button, show_error, text_button  # noqa: E402

STATE_LABELS = {
    "queued": "Queued",
    "active": "Downloading",
    "paused": "Paused",
    "done": "Complete",
    "error": "Failed",
    "canceled": "Canceled",
}


class DownloadRow(Adw.ActionRow):
    def __init__(
        self,
        task: DownloadTask,
        on_pause,
        on_resume,
        on_cancel,
    ) -> None:
        super().__init__(title=task.filename, subtitle=task.url)
        self.task = task
        self.bar = Gtk.ProgressBar(show_text=False, hexpand=True, width_request=140)
        self.status = Gtk.Label(label="", xalign=1)
        self.status.add_css_class("dim-label")
        self.status.set_size_request(130, -1)
        self.pause_button = icon_button(
            "media-playback-pause-symbolic", "Pause", lambda *_: on_pause(task.id)
        )
        self.resume_button = icon_button(
            "media-playback-start-symbolic", "Resume", lambda *_: on_resume(task.id)
        )
        self.cancel_button = icon_button(
            "process-stop-symbolic", "Cancel", lambda *_: on_cancel(task.id)
        )
        self.cancel_button.add_css_class("error")

        suffix = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        suffix.append(self.bar)
        suffix.append(self.status)
        suffix.append(self.pause_button)
        suffix.append(self.resume_button)
        suffix.append(self.cancel_button)
        self.add_suffix(suffix)
        self.update(task)

    def update(self, task: DownloadTask) -> None:
        self.task = task
        self.bar.set_fraction(task.fraction)
        if task.state == "active":
            detail = f"{human_size(task.downloaded)} / {human_size(task.size) if task.size else '?'} · {human_size(task.speed)}/s"
        elif task.state == "done":
            detail = human_size(task.size)
        elif task.state == "error":
            detail = task.error[:60]
        else:
            detail = ""
        self.set_subtitle(f"{task.url}\n{detail}" if detail else task.url)
        self.status.set_label(STATE_LABELS.get(task.state, task.state))
        self.pause_button.set_visible(task.state in ("active", "queued"))
        self.resume_button.set_visible(task.state == "paused")
        self.cancel_button.set_visible(task.state in ACTIVE)


class DownloadsView(Gtk.Box):
    def __init__(self, manager: DownloadManager, toast: callable) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.manager = manager
        self.toast = toast
        self._rows: dict[str, DownloadRow] = {}
        self.add_css_class("aurora-downloads-view")

        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        toolbar.add_css_class("aurora-view-toolbar")
        add = text_button("Add download", self._open_add_dialog, "suggested-action")
        add.add_css_class("pill")
        toolbar.append(add)
        clear = text_button("Clear finished", self._clear_finished)
        toolbar.append(clear)
        self.summary = Gtk.Label(label="", xalign=1, hexpand=True)
        self.summary.add_css_class("dim-label")
        toolbar.append(self.summary)
        self.append(toolbar)

        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, show_separators=True)
        self.list.add_css_class("boxed-list")
        self.list.set_valign(Gtk.Align.START)
        self.empty = Adw.StatusPage(
            title="No downloads",
            description="Paste a direct file URL to add it to the download queue.",
            icon_name="folder-download-symbolic",
        )
        self.stack = Gtk.Stack()
        scroll = Gtk.ScrolledWindow(hexpand=True, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.set_child(self.list)
        self.stack.add_named(scroll, "list")
        self.stack.add_named(self.empty, "empty")
        self.append(self.stack)

        manager.connect("changed", lambda *_: self.refresh())
        manager.connect("progress", self._progress)
        manager.connect("finished", self._finished)
        self.refresh()

    # -- callbacks --------------------------------------------------------
    def _progress(self, _manager, task_id: str, _fraction: float, _speed: str) -> None:
        task = self.manager.get(task_id)
        row = self._rows.get(task_id)
        if task and row:
            row.update(task)

    def _finished(self, _manager, task_id: str, success: bool, message: str) -> None:
        task = self.manager.get(task_id)
        if success:
            self.toast(f"Downloaded {message}")
        else:
            self.toast(f"Download failed: {message[:60]}")

    def _clear_finished(self, *_args) -> None:
        self.manager.remove_finished()

    def _pause(self, task_id: str) -> None:
        self.manager.pause(task_id)

    def _resume(self, task_id: str) -> None:
        self.manager.resume(task_id)

    def _cancel(self, task_id: str) -> None:
        self.manager.cancel(task_id)

    # -- view -------------------------------------------------------------
    def refresh(self) -> None:
        tasks = self.manager.get_all()
        for child in list(self.list.observe_children()):
            self.list.remove(child)
        self._rows.clear()
        for task in tasks:
            row = DownloadRow(task, self._pause, self._resume, self._cancel)
            self._rows[task.id] = row
            self.list.append(row)
        active = sum(1 for task in tasks if task.state in ACTIVE)
        self.summary.set_label(f"{active} active · {len(tasks)} total" if tasks else "")
        self.stack.set_visible_child_name("list" if tasks else "empty")

    def _open_add_dialog(self, *_args) -> None:
        dialog = Adw.Dialog(title="Add download", content_width=520)
        group = Adw.PreferencesGroup(title="Download URL")
        self.url_row = Adw.EntryRow(title="Direct file URL")
        self.url_row.set_input_purpose(Gtk.InputPurpose.URL)
        self.name_row = Adw.EntryRow(title="File name (optional)")
        group.add(self.url_row)
        group.add(self.name_row)
        page = Adw.PreferencesPage()
        page.add(group)
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12, halign=Gtk.Align.END)
        footer.add_css_class("aurora-dialog-footer")
        cancel = Gtk.Button(label="Cancel")
        cancel.connect("clicked", lambda *_: dialog.close())
        add = Gtk.Button(label="Add to queue")
        add.add_css_class("suggested-action")
        add.connect("clicked", lambda *_: self._submit(dialog))
        footer.append(cancel)
        footer.append(add)
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        root.append(page)
        root.append(footer)
        dialog.set_child(root)
        self.url_row.grab_focus()
        dialog.present(self)

    def _submit(self, dialog: Adw.Dialog) -> None:
        url = self.url_row.get_text().strip()
        try:
            self.manager.add(url, self.name_row.get_text().strip())
        except ValueError as error:
            show_error(dialog, "Invalid URL", str(error))
            return
        dialog.close()
