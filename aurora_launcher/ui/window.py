"""Main application window and navigation."""

from __future__ import annotations

import threading
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
gi.require_version("GLib", "2.0")
from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402

from ..artwork import app_icon, fetch_artwork_for_game  # noqa: E402
from ..config import APP_ID, APP_NAME, VERSION, SettingsStore, config_home  # noqa: E402
from ..downloads import DownloadManager  # noqa: E402
from ..library import LibraryManager  # noqa: E402
from ..models import Game  # noqa: E402
from ..runner import LaunchEngine  # noqa: E402
from ..runners import RunnerInstaller  # noqa: E402
from .add_game_dialog import AddGameDialog  # noqa: E402
from .downloads_view import DownloadsView  # noqa: E402
from .game_details import GameDetailsPage  # noqa: E402
from .helpers import confirm, icon_button, pick_path, show_error  # noqa: E402
from .library_view import LibraryView  # noqa: E402
from .runners_view import RunnersDialog, RunnersView  # noqa: E402
from .settings_view import SettingsView  # noqa: E402

NAV_ITEMS = (
    ("library", "applications-games-symbolic", "Library"),
    ("downloads", "folder-download-symbolic", "Downloads"),
    ("runners", "application-x-executable-symbolic", "Runners"),
    ("settings", "preferences-system-symbolic", "Settings"),
)


class AuroraWindow(Adw.ApplicationWindow):
    def __init__(
        self,
        application: Adw.Application,
        library: LibraryManager,
        store: SettingsStore,
        engine: LaunchEngine,
        installer: RunnerInstaller,
        downloads: DownloadManager,
        cache_dir: Path,
    ) -> None:
        super().__init__(application=application, title=APP_NAME, default_width=1220, default_height=800)
        self.library = library
        self.store = store
        self.engine = engine
        self.installer = installer
        self.downloads = downloads
        self.cache_dir = cache_dir
        self._detail_page: GameDetailsPage | None = None

        self._set_icon()
        self.toast_overlay = Adw.ToastOverlay()
        self.set_content(self.toast_overlay)

        split = Adw.NavigationSplitView(
            min_sidebar_width=210,
            max_sidebar_width=270,
            sidebar=Adw.NavigationPage(title="Aurora", child=self._build_sidebar()),
            content=Adw.NavigationPage(title="Content", child=self._build_nav_view()),
        )
        self.toast_overlay.set_child(split)

        engine.connect("game-launched", self._on_game_launched)
        engine.connect("game-exited", self._on_game_exited)
        engine.connect("running-changed", lambda *_: self._update_running_states())
        library.connect("game-added", self._on_game_added)
        installer.connect("changed", lambda *_: self._refresh_detail_for_runners())
        self._update_running_states()

    # -- construction -----------------------------------------------------
    def _set_icon(self) -> None:
        icon = app_icon(config_home())
        display = Gdk.Display.get_default()
        if display:
            Gtk.IconTheme.get_for_display(display).add_search_path(str(icon.parent))
        self.set_icon_name(APP_ID)

    def _build_sidebar(self) -> Gtk.Widget:
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        root.add_css_class("aurora-sidebar")

        brand = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        brand.add_css_class("aurora-brand")
        logo = Gtk.Image(icon_name=APP_ID)
        logo.set_pixel_size(48)
        brand.append(logo)
        labels = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        name = Gtk.Label(label="Aurora", xalign=0)
        name.add_css_class("title-3")
        subtitle = Gtk.Label(label="Game Launcher", xalign=0)
        subtitle.add_css_class("dim-label")
        labels.append(name)
        labels.append(subtitle)
        brand.append(labels)
        root.append(brand)

        self.nav_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.nav_list.add_css_class("navigation-sidebar")
        self.nav_list.set_valign(Gtk.Align.START)
        self.nav_list.set_hexpand(True)
        for _name, icon_name, label in NAV_ITEMS:
            row = Gtk.ListBoxRow(name=_name)
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            box.append(Gtk.Image(icon_name=icon_name))
            box.append(Gtk.Label(label=label, xalign=0))
            row.set_child(box)
            self.nav_list.append(row)
        self.nav_list.select_row(self.nav_list.get_row_at_index(0))
        self.nav_list.connect("row-selected", self._on_nav_selected)
        root.append(self.nav_list)

        self.running_label = Gtk.Label(label="", xalign=0)
        self.running_label.add_css_class("dim-label")
        self.running_label.add_css_class("aurora-running-label")
        root.append(self.running_label)

        bottom = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        bottom.set_valign(Gtk.Align.END)
        bottom.set_hexpand(True)
        version = Gtk.Label(label=f"Aurora {VERSION}", xalign=0)
        version.add_css_class("dim-label")
        version.add_css_class("caption")
        bottom.append(version)
        root.append(bottom)
        return root

    def _build_nav_view(self) -> Gtk.Widget:
        self.nav_view = Adw.NavigationView()

        header = Adw.HeaderBar()
        add_button = icon_button(
            "list-add-symbolic", "Add a game", lambda *_: self.open_add_dialog()
        )
        header.pack_start(add_button)
        self.window_title = Adw.WindowTitle(title="Library")
        header.set_title_widget(self.window_title)
        menu = self.get_application().get_menubar()
        if menu:
            header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, tooltip_text="Main menu"))

        self.stack = Gtk.Stack()
        self.stack.set_hexpand(True)
        self.stack.set_vexpand(True)

        self.library_view = LibraryView(
            self.library,
            self.cache_dir,
            on_play=self.launch_game,
            on_details=self.show_details,
            on_add=self.open_add_dialog,
            on_import=self.import_folder,
            on_edit=self.open_edit_dialog,
            on_remove=self.confirm_remove_game,
        )
        self.downloads_view = DownloadsView(self.downloads, self.toast)
        self.runners_view = RunnersView(self.store, self.installer, self.toast)
        self.settings_view = SettingsView(
            self.store,
            self.engine,
            on_theme=self.apply_theme,
            on_manage_runners=lambda *_: self._select_view("runners"),
            toast=self.toast,
        )
        self.stack.add_named(self.library_view, "library")
        self.stack.add_named(self.downloads_view, "downloads")
        self.stack.add_named(self.runners_view, "runners")
        self.stack.add_named(self.settings_view, "settings")

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(header)
        toolbar.set_content(self.stack)
        home = Adw.NavigationPage(title="Library", child=toolbar, tag="home", can_pop=False)
        self.nav_view.add(home)
        self._home_page = home
        return self.nav_view

    # -- navigation -------------------------------------------------------
    def _select_view(self, name: str) -> None:
        for index, (key, _icon, _label) in enumerate(NAV_ITEMS):
            if key == name:
                self.nav_list.select_row(self.nav_list.get_row_at_index(index))
                break

    def _on_nav_selected(self, _list: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if not row:
            return
        name = row.get_name()
        self.stack.set_visible_child_name(name)
        self.window_title.set_title(name.title())
        self.window_title.set_subtitle(
            f"{len(self.library.games)} games" if name == "library" else ""
        )
        # Only pop the details page when the user intentionally switches away
        # from the Library view. This avoids popping a page that was just opened
        # by clicking a card (which can also trigger selection changes).
        if name != "library" and self.nav_view.get_navigation_stack().get_n_items() > 1:
            self.nav_view.pop_to_page(self._home_page)
        if name == "library":
            self.library_view.refresh()

    def _make_details_page(self, game: Game) -> GameDetailsPage:
        return GameDetailsPage(
            self,
            game,
            self.library,
            self.engine,
            self.store,
            self.cache_dir,
            on_removed=lambda: self._close_details("Game removed from your library"),
        )

    def show_details(self, game: Game) -> None:
        if (
            self._detail_page
            and self._detail_page.get_tag() == f"game-{game.id}"
            and self.nav_view.get_visible_page() == self._detail_page
        ):
            return
        page = self._make_details_page(game)
        self._detail_page = page
        self.nav_view.push(page)

    def _close_details(self, message: str) -> None:
        self.nav_view.pop()
        self._detail_page = None
        self.toast(message)

    # -- actions ----------------------------------------------------------
    def open_add_dialog(self, *_args) -> None:
        dialog = AddGameDialog(
            self,
            self.library,
            self.store,
            self.installer,
            on_manage_runners=self.open_runners_dialog,
            on_saved=lambda game, is_new: self._on_game_saved(game, is_new, None),
        )
        dialog.present(self)
        return dialog

    def open_edit_dialog(self, game: Game) -> None:
        before = game.to_dict()
        dialog = AddGameDialog(
            self,
            self.library,
            self.store,
            self.installer,
            game=game,
            on_manage_runners=self.open_runners_dialog,
            on_saved=lambda updated, _is_new: self._on_game_saved(updated, False, before),
        )
        dialog.present(self)
        return dialog

    def open_runners_dialog(self, *_args) -> None:
        dialog = RunnersDialog(self.store, self.installer, self.toast)
        dialog.present(self)
        return dialog

    def _on_game_saved(self, game: Game, is_new: bool, before: dict | None) -> None:
        self.toast(
            f"Added {game.title} to your library" if is_new else f"Saved {game.title}"
        )
        self._refresh_detail(game)
        if is_new:
            GLib.idle_add(self.show_details, game)
        elif before and before.get("title") != game.title and not game.cover:
            self.fetch_artwork(game)

    def _refresh_detail(self, game: Game) -> None:
        old = self._detail_page
        if not old or old.game.id != game.id:
            return
        page = self._make_details_page(game)
        self._detail_page = page
        if self.nav_view.get_visible_page() == old:
            self.nav_view.replace([self._home_page, page])

    def _refresh_detail_for_runners(self) -> None:
        old = self._detail_page
        if old:
            game = self.library.get(old.game.id)
            if game:
                self._refresh_detail(game)

    def confirm_remove_game(self, game: Game) -> None:
        confirm(
            self,
            f"Remove {game.title}?",
            "The game will be removed from your library. Its game files will not be deleted.",
            "Remove game",
            lambda: self.remove_game(game),
        )

    def remove_game(self, game: Game) -> None:
        if self.engine.is_running(game.id):
            self.engine.stop(game.id)
        removed_from_details = bool(self._detail_page and self._detail_page.game.id == game.id)
        if removed_from_details:
            self.nav_view.pop()
            self._detail_page = None
        self.library.remove(game.id)
        self.toast(f"Removed {game.title}")

    # -- automatic artwork -------------------------------------------------
    def _on_game_added(self, _library: LibraryManager, game_id: str) -> None:
        game = self.library.get(game_id)
        if game and self.store.settings.auto_fetch_art:
            self.fetch_artwork(game)

    def fetch_artwork(self, game: Game, manual: bool = False) -> None:
        def work() -> None:
            try:
                updates, message = fetch_artwork_for_game(
                    game, self.store.settings, self.cache_dir
                )
            except Exception as error:
                updates, message = {}, f"Artwork lookup failed: {error}"
            GLib.idle_add(self._artwork_finished, game.id, updates, message, manual)

        threading.Thread(
            target=work, name=f"aurora-art-{game.id}", daemon=True
        ).start()

    def _artwork_finished(
        self, game_id: str, updates: dict[str, str], message: str, manual: bool
    ) -> bool:
        game = self.library.get(game_id)
        if not game:
            return False
        if updates:
            updated = Game.from_dict({**game.to_dict(), **updates})
            self.library.update(updated)
            self._refresh_detail(updated)
        if manual or updates:
            self.toast(message)
        return False

    def import_folder(self, *_args) -> None:
        pick_path(self, "Select a folder containing games", self._do_import, folder=True)

    def _do_import(self, path: str) -> None:
        try:
            added = self.library.import_directory(path, recursive=True)
        except OSError as error:
            show_error(self, "Could not scan that folder", str(error))
            return
        count = len(added)
        self.toast(
            f"Imported {count} game{'s' if count != 1 else ''}"
            if count
            else "No new games found in that folder"
        )

    def launch_game(self, game: Game) -> None:
        if self.engine.is_running(game.id):
            self.engine.stop(game.id)
            self.toast(f"Stopping {game.title}")
            return
        try:
            self.engine.launch(game)
        except (ValueError, OSError) as error:
            show_error(self, f"Could not launch {game.title}", str(error))
            return
        self.toast(f"Launching {game.title}")

    def focus_search(self) -> None:
        self.stack.set_visible_child_name("library")
        self.nav_list.select_row(self.nav_list.get_row_at_index(0))
        self.library_view.focus_search()

    def apply_theme(self, theme: str) -> None:
        manager = Adw.StyleManager.get_default()
        mapping = {
            "system": Adw.ColorScheme.DEFAULT,
            "light": Adw.ColorScheme.FORCE_LIGHT,
            "dark": Adw.ColorScheme.FORCE_DARK,
        }
        manager.set_color_scheme(mapping.get(theme, Adw.ColorScheme.DEFAULT))
        self.store.update(theme=theme)

    def toast(self, message: str) -> None:
        self.toast_overlay.add_toast(Adw.Toast.new(message))

    # -- engine signals ---------------------------------------------------
    def _on_game_launched(self, *_args) -> None:
        self._update_running_states()

    def _on_game_exited(self, _engine, game_id: str, code: int) -> None:
        game = self.library.get(game_id)
        name = game.title if game else "Game"
        self.toast(f"{name} exited" + (f" with code {code}" if code else ""))
        self._update_running_states()

    def _update_running_states(self) -> None:
        running = self.engine.running_ids
        self.library_view.update_running(running)
        if self._detail_page:
            self._detail_page.update_state()
        count = len(running)
        self.running_label.set_label(f"{count} game{'s' if count != 1 else ''} running" if count else "")
