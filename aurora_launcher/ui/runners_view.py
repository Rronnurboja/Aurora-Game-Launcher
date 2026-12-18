"""UI for discovering, installing and removing Wine/Proton builds."""

from __future__ import annotations

import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gio", "2.0")
gi.require_version("GLib", "2.0")
from gi.repository import Adw, Gio, GLib, Gtk  # noqa: E402

from ..config import SettingsStore  # noqa: E402
from ..runner import detect_runners  # noqa: E402
from ..runners import DEFINITIONS, RunnerInstaller, latest_release  # noqa: E402
from .helpers import icon_button, text_button  # noqa: E402


class RunnersView(Gtk.Box):
    """Preferences page for community runner builds."""

    def __init__(
        self,
        store: SettingsStore,
        installer: RunnerInstaller,
        toast,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.store = store
        self.installer = installer
        self.toast = toast
        self._latest: dict[str, str] = {}
        self._status_rows: dict[str, Adw.ActionRow] = {}
        self._progress_rows: dict[str, tuple[Adw.ActionRow, Gtk.ProgressBar]] = {}
        self._buttons: dict[str, Gtk.Button] = {}
        self._expanders: dict[str, Adw.ExpanderRow] = {}
        self._version_rows: dict[str, list[Adw.ActionRow]] = {}
        self.add_css_class("aurora-runners-view")

        page = Adw.PreferencesPage()
        page.set_title("Runners")

        detected = Adw.PreferencesGroup(
            title="Detected builds",
            description="System Wine and the Proton versions bundled with Steam are found automatically.",
        )
        self.detection = Adw.ActionRow(title="Detection", subtitle="Checking…")
        self.detection.add_suffix(
            icon_button(
                "view-refresh-symbolic",
                "Re-detect runners",
                lambda *_: self.refresh(),
            )
        )
        detected.add(self.detection)
        page.add(detected)

        group = Adw.PreferencesGroup(
            title="Installable runners",
            description="Download community builds and select them per game in the Add / Edit dialog.",
        )
        for definition in DEFINITIONS.values():
            expander = Adw.ExpanderRow(
                title=definition.name,
                subtitle=definition.description,
            )
            status = Adw.ActionRow(title="Status", subtitle="Checking the latest release…")
            self._status_rows[definition.id] = status
            expander.add_row(status)

            progress_row = Adw.ActionRow(title="Download", subtitle="Idle")
            bar = Gtk.ProgressBar(show_text=True, hexpand=True)
            bar.set_size_request(180, -1)
            progress_row.add_suffix(bar)
            self._progress_rows[definition.id] = (progress_row, bar)
            expander.add_row(progress_row)

            install = text_button("Install latest", lambda *_: self._install(definition.id))
            install.add_css_class("pill")
            self._buttons[definition.id] = install
            expander.add_suffix(install)
            expander.add_suffix(
                icon_button(
                    "web-symbolic",
                    f"Open {definition.name} homepage",
                    lambda *_: Gio.AppInfo.launch_default_for_uri(definition.homepage, None),
                )
            )
            self._expanders[definition.id] = expander
            self._version_rows[definition.id] = []
            group.add(expander)
        page.add(group)

        scroll = Gtk.ScrolledWindow(hexpand=True, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.set_child(page)
        self.append(scroll)

        self.installer.connect("install-progress", self._on_progress)
        self.installer.connect("install-finished", self._on_finished)
        self.installer.connect("changed", self._on_changed)
        self.refresh()
        threading.Thread(target=self._load_latest, name="aurora-runner-catalog", daemon=True).start()

    # -- state -------------------------------------------------------------
    def refresh(self) -> None:
        info = detect_runners(self.store)
        self.detection.set_subtitle(info.summary)
        installed = self.installer.installed()
        for definition_id, definition in DEFINITIONS.items():
            versions = [item for item in installed if item.get("id") == definition_id]
            for row in self._version_rows[definition_id]:
                self._expanders[definition_id].remove(row)
            self._version_rows[definition_id] = []
            for item in versions:
                version = item.get("version", "unknown")
                row = Adw.ActionRow(title=version, subtitle=item.get("path", ""))
                row.add_suffix(
                    icon_button(
                        "user-trash-symbolic",
                        f"Remove {definition.name} {version}",
                        lambda *_args, item=item: self.installer.uninstall(
                            definition_id, item.get("version", "")
                        ),
                    )
                )
                self._expanders[definition_id].add_row(row)
                self._version_rows[definition_id].append(row)

            latest = self._latest.get(definition_id)
            current = ", ".join(item.get("version", "unknown") for item in versions)
            subtitle = f"Installed: {current}" if current else "Not installed"
            if latest:
                subtitle += f" · Latest: {latest}"
            self._status_rows[definition_id].set_subtitle(subtitle)
            button = self._buttons[definition_id]
            if versions and latest and current != latest:
                button.set_label("Update")
            elif versions:
                button.set_label("Reinstall")
            else:
                button.set_label("Install latest")

    def _load_latest(self) -> None:
        for definition in DEFINITIONS.values():
            try:
                release = latest_release(definition)
            except Exception:
                continue
            if release.get("tag"):
                GLib.idle_add(self._set_latest, definition.id, release["tag"])

    def _set_latest(self, definition_id: str, tag: str) -> bool:
        self._latest[definition_id] = tag
        self.refresh()
        return False

    # -- installer signals -------------------------------------------------
    def _install(self, definition_id: str) -> None:
        if self.installer.is_busy(definition_id):
            self.toast("That runner is already being downloaded")
            return
        row, bar = self._progress_rows[definition_id]
        bar.set_fraction(0.0)
        row.set_subtitle("Starting…")
        self.installer.install(definition_id)

    def _on_progress(self, _installer, definition_id: str, fraction: float, message: str) -> None:
        row, bar = self._progress_rows.get(definition_id, (None, None))
        if row is None:
            return
        row.set_subtitle(message)
        bar.set_fraction(max(0.0, min(1.0, fraction)))

    def _on_finished(self, _installer, definition_id: str, success: bool, message: str) -> None:
        row, bar = self._progress_rows.get(definition_id, (None, None))
        if row is not None:
            row.set_subtitle(message)
            bar.set_fraction(1.0 if success else 0.0)
        self.toast(message)

    def _on_changed(self, *_args) -> None:
        self.refresh()


class RunnersDialog(Adw.Dialog):
    """Compact runner manager opened from the game form."""

    def __init__(self, store: SettingsStore, installer: RunnerInstaller, toast) -> None:
        super().__init__(title="Runner builds", content_width=720, content_height=700)
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        root.append(RunnersView(store, installer, toast))
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, halign=Gtk.Align.END)
        footer.add_css_class("aurora-dialog-footer")
        close = Gtk.Button(label="Close")
        close.connect("clicked", lambda *_: self.close())
        footer.append(close)
        root.append(footer)
        self.set_child(root)
