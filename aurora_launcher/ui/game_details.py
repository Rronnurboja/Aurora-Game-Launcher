"""Detailed view for a single game."""

from __future__ import annotations

from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gio", "2.0")
from gi.repository import Adw, Gio, Gtk  # noqa: E402

from ..artwork import cover_path, load_pixbuf  # noqa: E402
from ..config import SettingsStore  # noqa: E402
from ..library import LibraryManager  # noqa: E402
from ..models import Game  # noqa: E402
from ..runner import LaunchEngine  # noqa: E402
from ..utils import display_path, format_duration, relative_time  # noqa: E402
from .helpers import confirm, icon_button, text_button  # noqa: E402


def _row(title: str, value: str) -> Adw.ActionRow:
    row = Adw.ActionRow(title=title, subtitle=value or "Not set")
    row.set_subtitle_selectable(True)
    return row


class GameDetailsPage(Adw.NavigationPage):
    def __init__(
        self,
        window: Adw.ApplicationWindow,
        game: Game,
        library: LibraryManager,
        runner: LaunchEngine,
        store: SettingsStore,
        cache_dir: Path,
        on_removed: callable,
    ) -> None:
        super().__init__(title=game.title or "Game", tag=f"game-{game.id}", can_pop=True)
        self.window = window
        self.game = game
        self.library = library
        self.runner = runner
        self.store = store
        self.cache_dir = cache_dir
        self.on_removed = on_removed

        header = Adw.HeaderBar()
        header.set_show_back_button(True)
        self.favorite_button = icon_button(
            "star-filled-symbolic" if game.favorite else "star-symbolic",
            "Toggle favorite",
            self._toggle_favorite,
        )
        header.pack_end(self.favorite_button)
        header.pack_end(
            icon_button("user-trash-symbolic", "Remove from library", lambda *_: self._confirm_remove())
        )
        header.pack_end(
            icon_button("document-edit-symbolic", "Edit game", lambda *_: self.window.open_edit_dialog(self.game))
        )
        menu = Gio.Menu()
        menu.append("Fetch artwork", "details.fetch-art")
        menu.append("Open game folder", "details.open-folder")
        menu.append("View launch log", "details.view-log")
        menu.append("Remove from library", "details.remove")
        actions = Gio.SimpleActionGroup()
        for name, callback in (
            ("fetch-art", lambda *_: self.window.fetch_artwork(self.game, manual=True)),
            ("open-folder", lambda *_: self._open_folder()),
            ("view-log", lambda *_: self._view_log()),
            ("remove", lambda *_: self._confirm_remove()),
        ):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", callback)
            actions.add_action(action)
        self.actions = actions
        self.insert_action_group("details", actions)
        header.pack_end(Gtk.MenuButton(icon_name="view-more-symbolic", menu_model=menu, tooltip_text="More actions"))

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
        content.add_css_class("aurora-details")

        hero_content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=28)
        hero_content.add_css_class("aurora-details-hero-content")
        artwork = cover_path(game, cache_dir)
        pixbuf = load_pixbuf(artwork, 240, 330) if artwork else None
        picture = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, width_request=180, height_request=250)
        if pixbuf:
            picture.set_pixbuf(pixbuf)
        picture.add_css_class("aurora-details-cover")
        hero_content.append(picture)

        intro = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        intro.set_valign(Gtk.Align.CENTER)
        intro.set_hexpand(True)
        title = Gtk.Label(label=game.title or "Untitled", xalign=0, wrap=True)
        title.add_css_class("title-1")
        intro.append(title)
        subtitle = Gtk.Label(
            label=" · ".join(filter(None, [game.developer, game.runner_label, game.genre or None])),
            xalign=0,
            wrap=True,
        )
        subtitle.add_css_class("dim-label")
        intro.append(subtitle)

        if game.description:
            description = Gtk.Label(label=game.description, xalign=0, wrap=True)
            description.set_wrap_mode(2)  # Pango.WrapMode.WORD
            intro.append(description)

        self.play_button = text_button("Play", self._play, "suggested-action")
        self.play_button.add_css_class("pill")
        self.play_button.set_halign(Gtk.Align.START)
        self.play_button.set_margin_top(8)
        intro.append(self.play_button)
        hero_content.append(intro)

        hero = Gtk.Overlay()
        hero.add_css_class("aurora-details-hero")
        wallpaper = Path(game.wallpaper).expanduser() if game.wallpaper else None
        if wallpaper and wallpaper.is_file():
            background = Gtk.Picture(
                file=Gio.File.new_for_path(str(wallpaper)),
                content_fit=Gtk.ContentFit.COVER,
                hexpand=True,
                vexpand=True,
            )
            background.add_css_class("aurora-details-wallpaper")
            hero.set_child(background)
            hero.add_overlay(hero_content)
        else:
            hero.set_child(hero_content)
        content.append(hero)

        about = Adw.PreferencesGroup(title="About")
        if game.description:
            about.add(Adw.ActionRow(title="Description", subtitle=game.description))
        about.add(_row("Developer", game.developer))
        about.add(_row("Genre", game.genre))
        about.add(_row("Release date", game.release_date))
        content.append(about)

        technical = Adw.PreferencesGroup(title="Launch settings")
        technical.add(_row("Runner", game.runner_label))
        if game.runner != "custom":
            technical.add(_row("Executable", display_path(game.executable)))
            technical.add(_row("Arguments", " ".join(game.launch_argv())))
        else:
            technical.add(_row("Command", game.command))
        technical.add(_row("Working directory", display_path(game.working_dir)))
        if game.runner in ("wine", "proton"):
            technical.add(_row("Prefix", display_path(game.prefix or store.settings.prefix_path)))
        if game.env:
            technical.add(_row("Environment", " ".join(f"{k}={v}" for k, v in game.env.items())))
        content.append(technical)

        activity = Adw.PreferencesGroup(title="Activity")
        activity.add(_row("Added", relative_time(game.added)))
        activity.add(_row("Last played", relative_time(game.last_played)))
        activity.add(_row("Total playtime", format_duration(game.playtime)))
        content.append(activity)

        scroll = Gtk.ScrolledWindow(hexpand=True, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.set_child(content)

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(header)
        toolbar.set_content(scroll)
        self.set_child(toolbar)
        self.update_state()

    # -- actions ----------------------------------------------------------
    def update_state(self) -> None:
        running = self.runner.is_running(self.game.id)
        self.play_button.set_label("Stop" if running else "Play")
        self.play_button.remove_css_class("destructive-action")
        self.play_button.remove_css_class("suggested-action")
        self.play_button.add_css_class("destructive-action" if running else "suggested-action")

    def _play(self, *_args) -> None:
        if self.runner.is_running(self.game.id):
            self.runner.stop(self.game.id)
        else:
            self.window.launch_game(self.game)
        self.update_state()

    def _toggle_favorite(self, *_args) -> None:
        self.library.set_favorite(self.game.id, not self.game.favorite)
        self.game = self.library.get(self.game.id) or self.game
        self.favorite_button.set_icon_name(
            "star-filled-symbolic" if self.game.favorite else "star-symbolic"
        )

    def _open_folder(self) -> None:
        path = self.game.path.parent if self.game.path else (Path(self.game.working_dir) if self.game.working_dir else None)
        if path and path.is_dir():
            Gio.AppInfo.launch_default_for_uri(path.as_uri(), None)
        else:
            self.window.toast("No folder is set for this game")

    def _view_log(self) -> None:
        if self.runner.log_path(self.game.id):
            self.runner.open_log(self.game.id)
        else:
            self.window.toast("This game is not running")

    def _confirm_remove(self) -> None:
        self.window.confirm_remove_game(self.game)
