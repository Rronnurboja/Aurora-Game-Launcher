"""Dialog for adding a game or editing an existing one."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("GLib", "2.0")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from ..artwork import fetch_cover  # noqa: E402
from ..config import SettingsStore, config_home  # noqa: E402
from ..library import LibraryManager  # noqa: E402
from ..models import RUNNERS, Game  # noqa: E402
from ..runners import RunnerInstaller, runner_choices  # noqa: E402
from .helpers import file_filter, icon_button, pick_path, show_error  # noqa: E402

RUNNER_NAMES = {
    "wine": "Wine (Windows game)",
    "proton": "Proton (Windows game)",
    "native": "Native Linux game",
    "custom": "Custom command",
}


class AddGameDialog(Adw.Dialog):
    def __init__(
        self,
        parent: Gtk.Widget,
        library: LibraryManager,
        store: SettingsStore,
        installer: RunnerInstaller | None = None,
        game: Game | None = None,
        on_saved: Callable[[Game, bool], None] | None = None,
        on_manage_runners: Callable | None = None,
    ) -> None:
        super().__init__()
        self.parent = parent
        self.library = library
        self.store = store
        self.installer = installer
        self.game = game
        self.on_saved = on_saved
        self.on_manage_runners = on_manage_runners
        self._runner_choices: list[tuple[str, str, str, str]] = []
        self._installer_handler: int | None = None
        self._install_progress_handler: int | None = None
        self._install_finished_handler: int | None = None
        self._pending_save = False
        self._pending_runner_id = ""
        self.set_title("Edit game" if game else "Add a game")
        self.set_content_width(640)
        self.set_content_height(760)

        page = Adw.PreferencesPage()
        page.set_title("Game details")

        general = Adw.PreferencesGroup(title="Game", description="How Aurora should find and launch this game.")
        self.title_row = Adw.EntryRow(title="Title")
        general.add(self.title_row)

        self.exec_row = Adw.EntryRow(title="Executable")
        self.exec_row.add_suffix(
            icon_button(
                "document-open-symbolic",
                "Choose executable",
                lambda *_: pick_path(
                    self.parent,
                    "Select the game executable",
                    self._executable_chosen,
                    filters=[
                        file_filter("Executables", "*.exe", "*.sh", "*.bin", "*"),
                        file_filter("All files", "*"),
                    ],
                ),
            )
        )
        general.add(self.exec_row)

        self._runner_choices = runner_choices(store)
        self.runner_row = Adw.ComboRow(
            title="Runner",
            subtitle="Pick a detected runner, or choose an installable build (install it in Runners).",
            model=Gtk.StringList.new([choice[3] for choice in self._runner_choices]),
        )
        self.runner_row.connect("notify::selected", lambda *_: self._update_runner_fields())
        general.add(self.runner_row)

        self.args_row = Adw.EntryRow(title="Launch arguments")
        general.add(self.args_row)

        self.working_dir_row = Adw.EntryRow(title="Working directory")
        self.working_dir_row.add_suffix(
            icon_button(
                "folder-open-symbolic",
                "Choose working directory",
                lambda *_: pick_path(
                    self.parent,
                    "Select the working directory",
                    self.working_dir_row.set_text,
                    folder=True,
                ),
            )
        )
        general.add(self.working_dir_row)
        page.add(general)

        presentation = Adw.PreferencesGroup(title="Presentation", description="How the game appears in your library.")
        self.cover_row = Adw.EntryRow(title="Cover image path")
        self.cover_row.add_suffix(
            icon_button(
                "web-symbolic",
                "Download cover from a URL",
                self._open_cover_url_dialog,
            )
        )
        self.cover_row.add_suffix(
            icon_button(
                "image-x-generic-symbolic",
                "Choose cover image",
                lambda *_: pick_path(
                    self.parent,
                    "Select a cover image",
                    self.cover_row.set_text,
                    filters=[file_filter("Images", "*.png", "*.jpg", "*.jpeg", "*.webp")],
                ),
            )
        )
        presentation.add(self.cover_row)
        self.auto_art_row = Adw.SwitchRow(
            title="Fetch artwork automatically",
            subtitle="Find a matching cover and wallpaper from the internet.",
        )
        self.auto_art_row.set_active(store.settings.auto_fetch_art)
        self.auto_art_row.connect(
            "notify::active",
            lambda row, _: store.update(auto_fetch_art=row.get_active()),
        )
        presentation.add(self.auto_art_row)
        self.developer_row = Adw.EntryRow(title="Developer")
        presentation.add(self.developer_row)
        self.genre_row = Adw.EntryRow(title="Genre")
        presentation.add(self.genre_row)
        self.description_row = Adw.EntryRow(title="Description")
        presentation.add(self.description_row)
        self.release_row = Adw.EntryRow(title="Release date")
        self.release_row.set_input_purpose(Gtk.InputPurpose.DIGITS)
        presentation.add(self.release_row)
        page.add(presentation)

        advanced = Adw.PreferencesGroup(title="Advanced", description="Optional runner-specific settings.")
        self.prefix_row = Adw.EntryRow(title="Wine / Proton prefix")
        self.prefix_row.add_suffix(
            icon_button(
                "folder-open-symbolic",
                "Choose prefix directory",
                lambda *_: pick_path(
                    self.parent, "Select a Wine prefix", self.prefix_row.set_text, folder=True
                ),
            )
        )
        advanced.add(self.prefix_row)
        self.command_row = Adw.EntryRow(title="Custom command")
        self.command_row.set_show_apply_button(False)
        advanced.add(self.command_row)
        self.env_row = Adw.EntryRow(title="Environment variables")
        self.env_row.set_input_purpose(Gtk.InputPurpose.FREE_FORM)
        advanced.add(self.env_row)
        manage = Adw.ActionRow(
            title="Runner builds",
            subtitle="Download Proton GE, Wine GE, Proton CachyOS and more.",
        )
        manage.add_suffix(
            icon_button(
                "folder-download-symbolic",
                "Manage runner builds",
                self._manage_runners,
            )
        )
        advanced.add(manage)
        page.add(advanced)

        scrolled = Gtk.ScrolledWindow(hexpand=True, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        scrolled.set_child(page)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12, halign=Gtk.Align.END)
        footer.add_css_class("aurora-dialog-footer")
        cancel = Gtk.Button(label="Cancel")
        cancel.connect("clicked", lambda *_: self.close())
        self.save_button = Gtk.Button(label="Save game" if not game else "Save changes")
        self.save_button.add_css_class("suggested-action")
        self.save_button.connect("clicked", self._save)
        footer.append(cancel)
        footer.append(self.save_button)

        self.status_label = Gtk.Label(label="", xalign=1, wrap=True)
        self.status_label.add_css_class("dim-label")
        self.status_label.add_css_class("caption")
        self.status_label.set_margin_start(20)
        self.status_label.set_margin_end(20)
        self.status_label.set_margin_bottom(10)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        root.append(scrolled)
        root.append(self.status_label)
        root.append(footer)
        self.set_child(root)
        self._hide_apply_buttons(root)

        self._fill()
        self._update_runner_fields()
        for row in (self.title_row, self.exec_row, self.command_row):
            row.connect("notify::text", lambda entry, *_: entry.remove_css_class("error"))
        self.connect("closed", self._on_closed)
        if installer:
            self._installer_handler = installer.connect("changed", self._on_runners_changed)
            self._install_progress_handler = installer.connect("install-progress", self._on_install_progress)
            self._install_finished_handler = installer.connect("install-finished", self._on_install_finished)

    # -- form state -------------------------------------------------------
    def _hide_apply_buttons(self, widget: Gtk.Widget) -> None:
        """EntryRow's built-in Apply button is confusing next to our own buttons."""
        child = widget.get_first_child()
        while child:
            if isinstance(child, Adw.EntryRow):
                child.set_show_apply_button(False)
            self._hide_apply_buttons(child)
            child = child.get_next_sibling()

    def _manage_runners(self, *_args) -> None:
        if self.on_manage_runners:
            self.on_manage_runners()

    def _on_closed(self, *_args) -> None:
        if self.installer and self._installer_handler is not None:
            self.installer.disconnect(self._installer_handler)
            self._installer_handler = None
        if self.installer and self._install_progress_handler is not None:
            self.installer.disconnect(self._install_progress_handler)
            self._install_progress_handler = None
        if self.installer and self._install_finished_handler is not None:
            self.installer.disconnect(self._install_finished_handler)
            self._install_finished_handler = None

    def _on_runners_changed(self, *_args) -> None:
        self._refresh_runner_choices()
        self._update_runner_fields()

    def _selected_choice(self) -> tuple[str, str, str, str]:
        index = self.runner_row.get_selected()
        if 0 <= index < len(self._runner_choices):
            return self._runner_choices[index]
        return ("wine", "", "", "Wine")

    def _refresh_runner_choices(self) -> None:
        previous = self._selected_choice()
        self._runner_choices = runner_choices(self.store)
        self.runner_row.set_model(Gtk.StringList.new([choice[3] for choice in self._runner_choices]))
        for predicate in (
            lambda choice: choice[0] == previous[0] and choice[1] == previous[1],
            lambda choice: choice[0] == previous[0] and choice[2] == previous[2],
            lambda choice: choice[0] == previous[0],
        ):
            found = next((i for i, choice in enumerate(self._runner_choices) if predicate(choice)), None)
            if found is not None:
                self.runner_row.set_selected(found)
                break

    def _executable_chosen(self, path: str) -> None:
        self.exec_row.set_text(path)
        if not self.working_dir_row.get_text().strip():
            self.working_dir_row.set_text(str(Path(path).expanduser().parent))

    def _flag_invalid(self, row: Adw.EntryRow, title: str, message: str) -> None:
        row.add_css_class("error")
        row.grab_focus()
        show_error(self, title, message)

    def _fill(self) -> None:
        if not self.game:
            default = next(
                (i for i, choice in enumerate(self._runner_choices) if choice[0] == "wine" and choice[2]),
                next((i for i, choice in enumerate(self._runner_choices) if choice[0] == "wine"), 0),
            )
            self.runner_row.set_selected(default)
            self.title_row.grab_focus()
            return
        game = self.game
        self.title_row.set_text(game.title)
        self.exec_row.set_text(game.executable)
        selected = 0
        game_choices = self._runner_choices
        for predicate in (
            lambda choice: bool(game.runner_id) and choice[1] == game.runner_id,
            lambda choice: bool(game.runner_path) and choice[2] == game.runner_path,
            lambda choice: choice[0] == game.runner and bool(choice[2]),
            lambda choice: choice[0] == game.runner,
        ):
            found = next((i for i, choice in enumerate(game_choices) if predicate(choice)), None)
            if found is not None:
                selected = found
                break
        self.runner_row.set_selected(selected)
        self.args_row.set_text(game.args)
        self.working_dir_row.set_text(game.working_dir)
        self.cover_row.set_text(game.cover)
        self.developer_row.set_text(game.developer)
        self.genre_row.set_text(game.genre)
        self.description_row.set_text(game.description)
        self.release_row.set_text(game.release_date)
        self.prefix_row.set_text(game.prefix)
        self.command_row.set_text(game.command)
        self.env_row.set_text(" ".join(f"{k}={v}" for k, v in game.env.items()))

    def _update_runner_fields(self) -> None:
        kind, runner_id, runner_path, label = self._selected_choice()
        is_custom = kind == "custom"
        self.exec_row.set_sensitive(not is_custom)
        self.prefix_row.set_sensitive(kind in ("wine", "proton"))
        self.command_row.set_sensitive(is_custom)

        # Make it obvious when a build is selectable but not installed yet.
        if kind in ("wine", "proton") and not runner_path and runner_id:
            if self.installer and self.installer.is_busy(runner_id.split("@", 1)[0]):
                self.runner_row.set_subtitle(f"Installing {label}… this can take a minute.")
            else:
                self.runner_row.set_subtitle(
                    f"{label} is not installed yet. It will be downloaded and installed when you save."
                )
        elif kind in ("wine", "proton") and not runner_path:
            self.runner_row.set_subtitle(
                "No runner was found. Install a build in Runners, or set a custom path in Settings."
            )
        else:
            self.runner_row.set_subtitle("Pick a detected runner, or choose an installable build (install it in Runners).")

    def _open_cover_url_dialog(self, *_args) -> None:
        dialog = Adw.Dialog(title="Cover from URL", content_width=520)
        group = Adw.PreferencesGroup(title="Image URL")
        self.cover_url_row = Adw.EntryRow(title="Direct image URL")
        self.cover_url_row.set_input_purpose(Gtk.InputPurpose.URL)
        group.add(self.cover_url_row)
        page = Adw.PreferencesPage()
        page.add(group)
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12, halign=Gtk.Align.END)
        footer.add_css_class("aurora-dialog-footer")
        cancel = Gtk.Button(label="Cancel")
        cancel.connect("clicked", lambda *_: dialog.close())
        download = Gtk.Button(label="Download")
        download.add_css_class("suggested-action")
        download.connect("clicked", lambda *_: self._download_cover(dialog))
        footer.append(cancel)
        footer.append(download)
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        root.append(page)
        root.append(footer)
        dialog.set_child(root)
        self.cover_url_row.grab_focus()
        dialog.present(self)

    def _download_cover(self, dialog: Adw.Dialog) -> None:
        url = self.cover_url_row.get_text().strip()
        if not url.startswith(("http://", "https://")):
            show_error(dialog, "Invalid URL", "Enter a direct http:// or https:// image URL.")
            return
        game_id = self.game.id if self.game else uuid.uuid4().hex
        dialog.close()

        def work() -> None:
            try:
                path = fetch_cover(url, config_home() / "covers", game_id)
            except Exception as error:
                GLib.idle_add(show_error, self, "Could not download cover", str(error))
            else:
                GLib.idle_add(self.cover_row.set_text, str(path))

        threading.Thread(target=work, name="aurora-cover-fetch", daemon=True).start()

    def _parse_env(self) -> dict[str, str]:
        import shlex

        try:
            parts = shlex.split(self.env_row.get_text())
        except ValueError:
            parts = self.env_row.get_text().split()
        result: dict[str, str] = {}
        for part in parts:
            if "=" not in part:
                continue
            key, value = part.split("=", 1)
            if key:
                result[key] = value
        return result

    def _save(self, *_args) -> None:
        title = self.title_row.get_text().strip()
        runner, runner_id, runner_path, label = self._selected_choice()
        executable = self.exec_row.get_text().strip()
        command = self.command_row.get_text().strip()
        if not title:
            self._flag_invalid(
                self.title_row,
                "A title is required",
                "Give this game a name so you can find it in your library.",
            )
            return
        if runner != "custom" and not executable:
            self._flag_invalid(
                self.exec_row,
                "Executable is required",
                "Choose the game's executable file with the folder button.",
            )
            return
        if runner == "custom" and not command:
            self._flag_invalid(
                self.command_row,
                "Command is required",
                "Enter the command used to launch this game.",
            )
            return
        if runner in ("wine", "proton") and not runner_path:
            definition_id = runner_id.split("@", 1)[0] if runner_id else ""
            if self.installer and definition_id in self.installer.definitions:
                self._pending_save = True
                self._pending_runner_id = definition_id
                self.save_button.set_sensitive(False)
                self.status_label.set_label(f"Installing {label}…")
                self.runner_row.set_subtitle(f"Installing {label}…")
                started = self.installer.install(definition_id)
                if not started and self.installer.is_busy(definition_id):
                    self.status_label.set_label(f"{label} is already installing… will save when finished.")
                elif not started:
                    self._pending_save = False
                    self.save_button.set_sensitive(True)
                    show_error(
                        self,
                        "Could not start install",
                        f"Aurora could not start installing {label}. Open Runners to try again.",
                    )
                return
            show_error(
                self,
                "Runner not installed",
                f"{label} is selected but not installed. Open Runners and install it, or pick a different runner.",
            )
            return

        self._commit_save(runner, runner_id, runner_path)

    def _commit_save(self, runner: str, runner_id: str, runner_path: str) -> None:
        values = dict(
            title=self.title_row.get_text().strip(),
            runner=runner,
            runner_id=runner_id,
            runner_path=runner_path,
            executable=self.exec_row.get_text().strip(),
            args=self.args_row.get_text().strip(),
            working_dir=self.working_dir_row.get_text().strip(),
            cover=self.cover_row.get_text().strip(),
            developer=self.developer_row.get_text().strip(),
            genre=self.genre_row.get_text().strip(),
            description=self.description_row.get_text().strip(),
            release_date=self.release_row.get_text().strip(),
            prefix=self.prefix_row.get_text().strip(),
            command=self.command_row.get_text().strip(),
            env=self._parse_env(),
        )
        updated = Game.from_dict({**(self.game.to_dict() if self.game else {}), **values})
        if self.game:
            self.library.update(updated)
        else:
            self.library.add(updated)
        if self.on_saved:
            self.on_saved(updated, self.game is None)
        self.close()

    def _on_install_progress(self, _installer, definition_id: str, fraction: float, message: str) -> None:
        if not self._pending_save or definition_id != self._pending_runner_id:
            return
        percent = int(max(0.0, min(1.0, fraction)) * 100)
        self.status_label.set_label(f"{message} ({percent}%)")
        self.runner_row.set_subtitle(message)

    def _on_install_finished(self, _installer, definition_id: str, success: bool, message: str) -> None:
        if not self._pending_save or definition_id != self._pending_runner_id:
            return
        if not success:
            self._pending_save = False
            self._pending_runner_id = ""
            self.save_button.set_sensitive(True)
            self.status_label.set_label("")
            show_error(self, "Runner install failed", message)
            return

        # Refresh choices and pick the newly installed version.
        self._refresh_runner_choices()
        selected = None
        for choice in self._runner_choices:
            if choice[1].split("@", 1)[0] == definition_id and choice[2]:
                selected = choice
                break
        if not selected:
            self._pending_save = False
            self._pending_runner_id = ""
            self.save_button.set_sensitive(True)
            show_error(self, "Runner install failed", "The runner installed, but Aurora could not locate its executable.")
            return

        runner, runner_id, runner_path, _label = selected
        self._pending_save = False
        self._pending_runner_id = ""
        self.status_label.set_label("Runner installed. Saving game…")
        self._commit_save(runner, runner_id, runner_path)
