"""Aurora preferences page."""

from __future__ import annotations

from collections.abc import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402

from ..config import APP_NAME, VERSION, SettingsStore  # noqa: E402
from ..runner import LaunchEngine, detect_runners  # noqa: E402
from ..utils import display_path  # noqa: E402
from .helpers import file_filter, icon_button, pick_path, text_button  # noqa: E402

THEMES = ("system", "light", "dark")


class SettingsView(Gtk.Box):
    def __init__(
        self,
        store: SettingsStore,
        engine: LaunchEngine,
        on_theme: Callable[[str], None],
        toast: Callable[[str], None],
        on_manage_runners: Callable | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.store = store
        self.engine = engine
        self.toast = toast
        self.on_manage_runners = on_manage_runners
        self.add_css_class("aurora-settings-view")

        page = Adw.PreferencesPage()

        appearance = Adw.PreferencesGroup(
            title="Appearance", description="Make Aurora feel at home on your desktop."
        )
        self.theme = Adw.ComboRow(title="Color scheme", model=Gtk.StringList.new(["System", "Light", "Dark"]))
        self.theme.set_selected(THEMES.index(store.settings.theme) if store.settings.theme in THEMES else 0)
        self.theme.connect("notify::selected", lambda *_: on_theme(THEMES[self.theme.get_selected()]))
        appearance.add(self.theme)
        page.add(appearance)

        library = Adw.PreferencesGroup(title="Library", description="Where Aurora looks for your games.")
        self.library_path = self._path_row("Games folder", "library_path", folder=True)
        library.add(self.library_path)
        hidden = Adw.SwitchRow(title="Show hidden games", subtitle="Include games you hid from the library.")
        hidden.set_active(store.settings.show_hidden)
        hidden.connect("notify::active", lambda row, _: store.update(show_hidden=row.get_active()))
        library.add(hidden)
        page.add(library)

        artwork = Adw.PreferencesGroup(
            title="Artwork",
            description="Automatically find a cover and wallpaper when a game is added or renamed.",
        )
        auto = Adw.SwitchRow(
            title="Fetch artwork automatically",
            subtitle="Looks up matching art from Steam or SteamGridDB.",
        )
        auto.set_active(store.settings.auto_fetch_art)
        auto.connect(
            "notify::active",
            lambda row, _: store.update(auto_fetch_art=row.get_active()),
        )
        artwork.add(auto)
        source = Adw.ComboRow(
            title="Artwork source",
            subtitle="Steam needs no setup. GOG is a good fallback. SteamGridDB needs a free API key.",
            model=Gtk.StringList.new(["Steam", "GOG", "SteamGridDB"]),
        )
        selected = {"steam": 0, "gog": 1, "sgdb": 2}.get(store.settings.cover_source, 0)
        source.set_selected(selected)
        source.connect(
            "notify::selected",
            lambda row, _: store.update(
                cover_source=("steam", "gog", "sgdb")[min(row.get_selected(), 2)]
            ),
        )
        artwork.add(source)
        key = Adw.EntryRow(title="SteamGridDB API key", text=store.settings.steamgriddb_key)
        key.connect("notify::text", lambda row, _: store.update(steamgriddb_key=row.get_text().strip()))
        artwork.add(key)
        page.add(artwork)

        runners = Adw.PreferencesGroup(
            title="Runners", description="Wine and Proton are detected automatically, but you can override them."
        )
        self.wine_path = self._path_row(
            "Wine executable",
            "wine_path",
            filters=[file_filter("Wine", "wine", "wine64", "*")],
        )
        runners.add(self.wine_path)
        self.proton_path = self._path_row(
            "Proton script",
            "proton_path",
            filters=[file_filter("Proton", "proton", "*")],
        )
        runners.add(self.proton_path)
        self.prefix_path = self._path_row("Default Wine prefix", "prefix_path", folder=True)
        runners.add(self.prefix_path)
        self.steam_path = self._path_row("Steam installation", "steam_path", folder=True)
        runners.add(self.steam_path)

        manage = Adw.ActionRow(
            title="Community runner builds",
            subtitle="Install Proton GE, Wine GE, Proton CachyOS and pick them per game.",
        )
        manage_button = text_button("Manage", self._manage_runners)
        manage_button.add_css_class("pill")
        manage.add_suffix(manage_button)
        runners.add(manage)

        gamemode = Adw.SwitchRow(title="Use GameMode", subtitle="Optimize your system while a game is running.")
        gamemode.set_active(store.settings.use_gamemode)
        gamemode.connect("notify::active", lambda row, _: store.update(use_gamemode=row.get_active()))
        runners.add(gamemode)
        mangohud = Adw.SwitchRow(title="Use MangoHud", subtitle="Show performance stats in supported games.")
        mangohud.set_active(store.settings.use_mangohud)
        mangohud.connect("notify::active", lambda row, _: store.update(use_mangohud=row.get_active()))
        runners.add(mangohud)

        self.detection = Adw.ActionRow(title="Detected runners", subtitle="Checking…")
        refresh = icon_button(
            "view-refresh-symbolic",
            "Re-detect runners",
            lambda *_: self.refresh_detection(),
        )
        self.detection.add_suffix(refresh)
        runners.add(self.detection)
        page.add(runners)

        downloads = Adw.PreferencesGroup(title="Downloads", description="Manage the built-in download queue.")
        self.downloads_dir = self._path_row("Download folder", "downloads_dir", folder=True)
        downloads.add(self.downloads_dir)
        parallel = Adw.SpinRow(
            title="Concurrent downloads",
            subtitle="How many files to download at the same time.",
            adjustment=Gtk.Adjustment(value=store.settings.max_parallel_downloads, lower=1, upper=8, step_increment=1, page_increment=1),
            digits=0,
        )
        parallel.connect("notify::value", lambda row, _: store.update(max_parallel_downloads=int(row.get_value())))
        downloads.add(parallel)
        page.add(downloads)

        about = Adw.PreferencesGroup(title="About")
        info = Adw.ActionRow(title=APP_NAME, subtitle=f"Version {VERSION} · GTK4 / libadwaita")
        about.add(info)
        note = Adw.ActionRow(
            title="Made for Linux",
            subtitle="A native launcher for games you own and the tools you already use.",
        )
        about.add(note)
        page.add(about)

        scroll = Gtk.ScrolledWindow(hexpand=True, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.set_child(page)
        self.append(scroll)
        self.refresh_detection()

    # -- helpers ----------------------------------------------------------
    def _manage_runners(self, *_args) -> None:
        if self.on_manage_runners:
            self.on_manage_runners()
        else:
            self.toast("Open the Runners page to manage builds")

    def _path_row(
        self,
        title: str,
        key: str,
        folder: bool = False,
        filters: list[Gtk.FileFilter] | None = None,
    ) -> Adw.EntryRow:
        row = Adw.EntryRow(title=title, text=getattr(self.store.settings, key))
        row.set_tooltip_text(display_path(getattr(self.store.settings, key)))
        initial = getattr(self.store.settings, key)

        def chosen(path: str) -> None:
            row.set_text(path)
            self.store.update(**{key: path})
            row.set_tooltip_text(display_path(path))
            self.refresh_detection()

        def changed(*_args) -> None:
            value = row.get_text().strip()
            if value != getattr(self.store.settings, key):
                self.store.update(**{key: value})
                row.set_tooltip_text(display_path(value))
                self.refresh_detection()

        row.connect("notify::text", changed)
        row.add_suffix(
            icon_button(
                "folder-open-symbolic" if folder else "document-open-symbolic",
                "Choose path",
                lambda *_: pick_path(self, f"Choose {title.lower()}", chosen, folder=folder, filters=filters, initial=initial),
            )
        )
        return row

    def refresh_detection(self) -> None:
        info = detect_runners(self.store)
        self.detection.set_tooltip_text(info.summary)
