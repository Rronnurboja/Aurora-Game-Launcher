"""Application entry point: actions, styling and lifecycle."""

from __future__ import annotations

import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gio", "2.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GLib", "2.0")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from .artwork import app_icon  # noqa: E402
from .config import APP_ID, APP_NAME, VERSION, SettingsStore, cache_home, config_home  # noqa: E402
from .downloads import DownloadManager  # noqa: E402
from .library import LibraryManager  # noqa: E402
from .runner import LaunchEngine  # noqa: E402
from .runners import RunnerInstaller  # noqa: E402
from .ui.window import AuroraWindow  # noqa: E402


class AuroraApplication(Adw.Application):
    def __init__(self) -> None:
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.store = SettingsStore()
        self.library = LibraryManager(self.store)
        self.engine = LaunchEngine(self.library, self.store)
        self.runner_installer = RunnerInstaller(self.store)
        self.downloads = DownloadManager(self.store)
        self.window: AuroraWindow | None = None
        self.open_add_on_start = False

    # -- lifecycle --------------------------------------------------------
    def do_startup(self) -> None:
        Gtk.Application.do_startup(self)
        # Generate and register the app icon before windows are created.
        icon = app_icon(config_home())
        display = Gdk.Display.get_default()
        if display:
            Gtk.IconTheme.get_for_display(display).add_search_path(str(icon.parent))
        Gtk.Window.set_default_icon_name(APP_ID)
        self._load_css()
        self._install_actions()
        manager = Adw.StyleManager.get_default()
        mapping = {
            "system": Adw.ColorScheme.DEFAULT,
            "light": Adw.ColorScheme.FORCE_LIGHT,
            "dark": Adw.ColorScheme.FORCE_DARK,
        }
        manager.set_color_scheme(mapping.get(self.store.settings.theme, Adw.ColorScheme.DEFAULT))

    def do_activate(self) -> None:
        if not self.window:
            self.window = AuroraWindow(
                self,
                self.library,
                self.store,
                self.engine,
                self.runner_installer,
                self.downloads,
                cache_home() / "covers",
            )
        self.window.present()
        if self.open_add_on_start:
            self.open_add_on_start = False
            self.window.open_add_dialog()

    def do_shutdown(self) -> None:
        self.store.save()
        self.downloads.shutdown()
        Adw.Application.do_shutdown(self)

    # -- setup ------------------------------------------------------------
    def _load_css(self) -> None:
        path = Path(__file__).with_name("resources") / "style.css"
        if not path.is_file() or not Gdk.Display.get_default():
            return
        provider = Gtk.CssProvider()
        try:
            provider.load_from_path(str(path))
        except GLib.Error as error:
            print(f"Aurora: could not load stylesheet: {error}", file=sys.stderr)
            return
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

    def _install_actions(self) -> None:
        menu = Gio.Menu()
        menu.append("Add game", "app.add-game")
        menu.append("Search library", "app.search")
        menu.append("About Aurora", "app.about")
        menu.append("Quit", "app.quit")
        self.set_menubar(menu)

        for name, callback in (
            ("quit", lambda *_: self.quit()),
            ("add-game", lambda *_: self.window and self.window.open_add_dialog()),
            ("search", lambda *_: self.window and self.window.focus_search()),
            ("about", lambda *_: self._show_about()),
        ):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", callback)
            self.add_action(action)

        self.set_accels_for_action("app.quit", ["<Control>q"])
        self.set_accels_for_action("app.add-game", ["<Control>n"])
        self.set_accels_for_action("app.search", ["<Control>f"])

    def _show_about(self) -> None:
        dialog = Adw.AboutDialog(
            application_name=APP_NAME,
            application_icon=APP_ID,
            version=VERSION,
            developer_name="Aurora contributors",
            comments="A native Linux launcher for the games you own and the tools you already use.",
            copyright="© 2026 Aurora contributors",
            license_type=Gtk.License.GPL_3_0,
            website="https://github.com/aurora-launcher/aurora",
        )
        dialog.add_credit_section("Built with", ["GTK 4", "libadwaita", "PyGObject"])
        dialog.present(self.window)
