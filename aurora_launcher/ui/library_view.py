"""The library grid: search, filtering, sorting and game cards."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402

from ..library import LibraryManager  # noqa: E402
from ..models import Game  # noqa: E402
from .game_card import GameCard  # noqa: E402
from .helpers import icon_button  # noqa: E402

CATEGORIES = (
    ("all", "All games"),
    ("favorites", "Favorites"),
    ("recent", "Recently played"),
    ("windows", "Windows games"),
    ("linux", "Linux games"),
)
SORTS = (
    ("title", "Title A–Z"),
    ("recent", "Recently played"),
    ("added", "Date added"),
    ("playtime", "Most played"),
)


class LibraryView(Gtk.Box):
    def __init__(
        self,
        library: LibraryManager,
        cache_dir: Path,
        on_play: Callable[[Game], None],
        on_details: Callable[[Game], None],
        on_add: Callable,
        on_import: Callable,
        on_edit: Callable[[Game], None],
        on_remove: Callable[[Game], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.library = library
        self.cache_dir = cache_dir
        self.on_play = on_play
        self.on_details = on_details
        self.on_edit = on_edit
        self.on_remove = on_remove
        self._cards: dict[str, GameCard] = {}
        self.add_css_class("aurora-library-view")

        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        toolbar.add_css_class("aurora-library-toolbar")
        self.search = Gtk.SearchEntry(placeholder_text="Search your library…", hexpand=True)
        self.search.connect("search-changed", lambda _entry: self.refresh())
        toolbar.append(self.search)

        self.category = Gtk.DropDown.new_from_strings([label for _key, label in CATEGORIES])
        self.category.set_tooltip_text("Filter games")
        self.category.connect("notify::selected", lambda *_: self.refresh())
        toolbar.append(self.category)

        self.sort = Gtk.DropDown.new_from_strings([label for _key, label in SORTS])
        self.sort.set_tooltip_text("Sort games")
        self.sort.connect("notify::selected", lambda *_: self.refresh())
        toolbar.append(self.sort)
        toolbar.append(
            icon_button(
                "folder-symbolic",
                "Import games from a folder",
                lambda *_: on_import(),
            )
        )
        self.append(toolbar)

        self.stack = Gtk.Stack()
        self.stack.set_hexpand(True)
        self.stack.set_vexpand(True)

        scrolled = Gtk.ScrolledWindow(hexpand=True, vexpand=True)
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.flow = Gtk.FlowBox(
            row_spacing=18,
            column_spacing=18,
            min_children_per_line=3,
            max_children_per_line=4,
            selection_mode=Gtk.SelectionMode.NONE,
            homogeneous=False,
            valign=Gtk.Align.START,
            halign=Gtk.Align.CENTER,
        )
        self.flow.add_css_class("aurora-game-grid")
        scrolled.set_child(self.flow)
        self.stack.add_named(scrolled, "grid")

        empty = Adw.StatusPage(
            title="Your library is empty",
            description="Use the + button in the header to add a game, or import a folder. Aurora can launch native games, Wine games and Proton games.",
            icon_name="applications-games-symbolic",
        )
        self.empty_page = empty
        self.stack.add_named(empty, "empty")
        self.append(self.stack)

        self.library.connect("changed", lambda *_: self.refresh())
        self.refresh()

    # -- public -----------------------------------------------------------
    def focus_search(self) -> None:
        self.search.grab_focus()

    def refresh(self) -> None:
        category = CATEGORIES[self.category.get_selected()][0]
        sort = SORTS[self.sort.get_selected()][0]
        games = self.library.query(self.search.get_text(), category, sort)
        while child := self.flow.get_first_child():
            self.flow.remove(child)
        self._cards.clear()

        for game in games:
            card = GameCard(
                game,
                self.cache_dir,
                self.on_play,
                self.on_details,
                self.on_edit,
                self.on_remove,
            )
            self._cards[game.id] = card
            self.flow.append(card)

        self.stack.set_visible_child_name("grid" if games else "empty")
        if not games and self.library.games:
            self.empty_page.set_title("No games match this view")
            self.empty_page.set_description("Try a different filter or clear your search.")
            self.empty_page.set_child(None)
        elif not games:
            self.empty_page.set_title("Your library is empty")
            self.empty_page.set_description(
                "Use the + button in the header to add a game, or import a folder. Aurora can launch native games, Wine games and Proton games."
            )
            self.empty_page.set_child(None)

    def update_running(self, running_ids: list[str]) -> None:
        for game_id, card in self._cards.items():
            card.set_running(game_id in running_ids)
