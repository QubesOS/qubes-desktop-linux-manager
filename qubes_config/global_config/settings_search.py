# -*- encoding: utf8 -*-
#
# The Qubes OS Project, http://www.qubes-os.org
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU Lesser General Public License as published by
# the Free Software Foundation; either version 2.1 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Lesser General Public License for more details.
#
# You should have received a copy of the GNU Lesser General Public License along
# with this program; if not, see <http://www.gnu.org/licenses/>.

"""Find visible settings in the Global Config notebook."""

import gettext

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib

_ = gettext.translation("desktop-linux-manager", fallback=True).gettext


def _labels(widget):
    """Walk the original UI before handlers populate it with user data."""
    if isinstance(widget, Gtk.Label):
        yield widget
    elif isinstance(widget, Gtk.Container):
        children = widget.get_children()
        if isinstance(widget, Gtk.Grid):
            children.sort(
                key=lambda child: widget.child_get_property(child, "top-attach")
            )
        for child in children:
            yield from _labels(child)


class SettingsSearch(Gtk.Box):
    """Search displayed text without switching pages until the user asks."""

    def __init__(self, notebook):
        super().__init__(spacing=6, margin=6)
        self.notebook = notebook
        self.labels: list[tuple[Gtk.ScrolledWindow, Gtk.Label, str]] = []
        for index in range(notebook.get_n_pages()):
            page = notebook.get_nth_page(index)
            if isinstance(page, Gtk.ScrolledWindow):
                self.labels.extend(
                    (page, label, label.get_text().casefold())
                    for label in _labels(page)
                )

        self.entry = Gtk.SearchEntry()
        self.entry.set_placeholder_text(_("Search settings"))
        self.entry.connect("changed", self.refresh)
        self.entry.connect("stop-search", lambda entry: entry.set_text(""))
        self.entry.connect("activate", self._move, 1)
        self.entry.connect("next-match", self._move, 1)
        self.entry.connect("previous-match", self._move, -1)
        self.pack_start(self.entry, True, True, 0)
        self.status = Gtk.Label()
        self.add(self.status)
        self.buttons = []
        for icon, tooltip, step in (
            ("go-up-symbolic", _("Previous match"), -1),
            ("go-down-symbolic", _("Next match"), 1),
        ):
            button = Gtk.Button.new_from_icon_name(icon, Gtk.IconSize.BUTTON)
            button.set_tooltip_text(tooltip)
            button.connect("clicked", self._move, step)
            self.buttons.append(button)
            self.add(button)
        self.current = None
        self.refresh()

    def _matches(self):
        words = self.entry.get_text().casefold().split()
        if not words:
            return []
        results = []
        for page, label, text in self.labels:
            if (
                all(word in text for word in words)
                and label.is_visible()
                and label.get_text().casefold() == text
            ):
                results.append((page, label))
        # Prefer concise settings names over long explanatory paragraphs.
        return sorted(results, key=lambda item: len(item[1].get_text()))

    def refresh(self, *_args):
        """Reset the match position and refresh the count."""
        entry = self.entry
        self._clear_selection()
        count = len(self._matches())
        for button in self.buttons:
            button.set_sensitive(bool(count))
        if count:
            self.status.set_text(f"0 / {count}")
        else:
            self.status.set_text(_("No matches") if entry.get_text().strip() else "")

    def _clear_selection(self):
        """Remove the highlight, including when a page switch is cancelled."""
        if self.current is not None:
            self.current.get_style_context().remove_class("search-match")
            self.current = None

    def _move(self, _widget, step):
        matches = self._matches()
        if not matches:
            self.refresh()
            return
        index = 0 if step > 0 else -1
        for pos, (_, label) in enumerate(matches):
            if label == self.current:
                index = pos + step
                break
        index %= len(matches)
        page, label = matches[index]
        self._clear_selection()
        self.current = label
        number = self.notebook.page_num(page)
        if number != self.notebook.get_current_page():
            self.notebook.set_current_page(number)
        if self.current is None:
            return
        label.get_style_context().add_class("search-match")
        self.status.set_text(f"{index + 1} / {len(matches)}")
        # Let GTK allocate the newly selected page before measuring the label.
        GLib.idle_add(self._scroll, page, label)

    def _scroll(self, page, label):
        if label == self.current and label.get_mapped():
            content = page.get_child().get_child()
            _, top = label.translate_coordinates(content, 0, 0)
            page.get_vadjustment().clamp_page(top, top + label.get_allocated_height())
        return GLib.SOURCE_REMOVE
