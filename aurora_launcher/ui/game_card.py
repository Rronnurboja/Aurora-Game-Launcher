"""A game tile displayed in the library grid."""

from __future__ import annotations

from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GLib", "2.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from ..artwork import cover_path, load_pixbuf  # noqa: E402
from ..models import Game  # noqa: E402
from .helpers import icon_button  # noqa: E402


class GameCard(Gtk.FlowBoxChild):
    def __init__(
        self,
        game: Game,
        cache_dir: Path,
        on_play,
        on_details,
        on_edit,
        on_remove,
        running: bool = False,
    ) -> None:
        super().__init__()
        self.game = game
        self.cache_dir = cache_dir
        self.on_play = on_play
        self.on_details = on_details
        self.on_edit = on_edit
        self.on_remove = on_remove
        self._running = False
        self.add_css_class("aurora-game-card-child")
        self.set_halign(Gtk.Align.CENTER)
        self.set_valign(Gtk.Align.START)
        self.set_hexpand(False)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        card.add_css_class("aurora-game-card")
        card.set_size_request(210, -1)
        card.set_hexpand(False)
        card.set_halign(Gtk.Align.CENTER)

        overlay = Gtk.Overlay()
        overlay.add_css_class("aurora-cover")
        overlay.set_size_request(210, 300)
        overlay.set_hexpand(False)
        overlay.set_halign(Gtk.Align.FILL)

        artwork = cover_path(game, cache_dir)
        pixbuf = load_pixbuf(artwork, 420, 600) if artwork else None
        picture = Gtk.Picture(
            content_fit=Gtk.ContentFit.COVER,
            hexpand=True,
            vexpand=True,
            halign=Gtk.Align.FILL,
        )
        if pixbuf:
            picture.set_pixbuf(pixbuf)
        overlay.set_child(picture)

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, hexpand=True)
        top.set_halign(Gtk.Align.FILL)
        top.set_valign(Gtk.Align.START)
        badge = Gtk.Label(label=game.runner_label)
        badge.add_css_class("aurora-badge")
        top.append(badge)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, hexpand=True, spacing=2)
        actions.set_halign(Gtk.Align.END)
        if game.favorite:
            star = Gtk.Image(icon_name="star-filled-symbolic", icon_size=Gtk.IconSize.NORMAL)
            star.add_css_class("aurora-favorite-icon")
            actions.append(star)
        edit = icon_button(
            "document-edit-symbolic",
            f"Edit {game.title}",
            lambda *_: self.on_edit(self.game),
        )
        edit.add_css_class("aurora-card-edit")
        actions.append(edit)
        remove = icon_button(
            "user-trash-symbolic",
            f"Remove {game.title}",
            lambda *_: self.on_remove(self.game),
        )
        remove.add_css_class("aurora-card-remove")
        actions.append(remove)
        top.append(actions)
        overlay.add_overlay(top)

        bottom = Gtk.Box(hexpand=True, halign=Gtk.Align.FILL, valign=Gtk.Align.END)
        self.play_button = Gtk.Button(
            icon_name="media-playback-start-symbolic",
            tooltip_text=f"Play {game.title}",
            has_frame=False,
        )
        self.play_button.add_css_class("aurora-card-play")
        self.play_button.connect("clicked", self._play)
        bottom.append(self.play_button)
        overlay.add_overlay(bottom)

        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        info.add_css_class("aurora-card-info")
        info.set_size_request(210, -1)
        title = Gtk.Label(
            label=game.title or "Untitled",
            ellipsize=3,  # Pango.EllipsizeMode.END
            xalign=0,
        )
        title.add_css_class("aurora-card-title")
        subtitle_text = game.developer or game.source.replace("_", " ").title() or "Local game"
        subtitle = Gtk.Label(label=subtitle_text, ellipsize=3, xalign=0)
        subtitle.add_css_class("aurora-card-subtitle")
        info.append(title)
        info.append(subtitle)

        # Left click opens details; right click opens edit.
        cover_click = Gtk.GestureClick(button=Gdk.BUTTON_PRIMARY)
        cover_click.connect("released", self._on_primary_click)
        picture.add_controller(cover_click)

        info_click = Gtk.GestureClick(button=Gdk.BUTTON_PRIMARY)
        info_click.connect("released", self._on_primary_click)
        info.add_controller(info_click)

        secondary = Gtk.GestureClick(button=Gdk.BUTTON_SECONDARY)
        secondary.connect("released", self._on_secondary_click)
        card.add_controller(secondary)

        card.append(overlay)
        card.append(info)
        self.set_child(card)
        self.set_running(running)

    def _play(self, *_args) -> None:
        self.on_play(self.game)

    def _on_primary_click(self, _gesture: Gtk.GestureClick, n_press: int, _x: float, _y: float) -> None:
        # Ignore double-clicks; a single click should open details.
        # Defer navigation to idle so it doesn't conflict with FlowBox focus/click
        # handling (which can make the pushed page pop immediately).
        if n_press == 1:
            GLib.idle_add(self._open_details)

    def _open_details(self) -> bool:
        self.on_details(self.game)
        return False

    def _on_secondary_click(self, _gesture: Gtk.GestureClick, _n: int, _x: float, _y: float) -> None:
        self.on_edit(self.game)

    def set_running(self, running: bool) -> None:
        if self._running == running:
            return
        self._running = running
        self.play_button.set_icon_name(
            "media-playback-stop-symbolic" if running else "media-playback-start-symbolic"
        )
        self.play_button.set_tooltip_text("Stop" if running else f"Play {self.game.title}")
        if running:
            self.add_css_class("aurora-running")
        else:
            self.remove_css_class("aurora-running")
