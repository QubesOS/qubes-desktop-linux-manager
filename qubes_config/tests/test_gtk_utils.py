# -*- encoding: utf8 -*-
#
# The Qubes OS Project, http://www.qubes-os.org
#
# Copyright (C) 2020 Marta Marczykowska-Górecka
#                               <marmarta@invisiblethingslab.com>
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
"""Tests for gtk utils"""

import asyncio
import json
from unittest.mock import patch, call, Mock

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, Gtk, Gdk

from ..widgets.gtk_utils import (
    load_icon,
    load_icon_at_gtk_size,
    ask_question,
    show_error,
    is_theme_light,
    copy_to_global_clipboard,
    show_dialog_with_icon_async,
    RESPONSES_OK,
)


def test_load_icon():
    """Test loading icon methods; tests if they don't error out and
    return a pixbuf of correct size"""
    # load from existing file
    icon_from_file = load_icon_at_gtk_size("../icons/question_icon.svg")
    # load from an existing icon
    icon_from_name = load_icon("xterm")
    # load from missing name
    icon_from_error = load_icon("qwertyuiop")

    assert (24, 24) == (icon_from_file.get_height(), icon_from_file.get_width())
    assert (24, 24) == (icon_from_name.get_height(), icon_from_name.get_width())
    assert (24, 24) == (
        icon_from_error.get_height(),
        icon_from_error.get_width(),
    )

    assert isinstance(icon_from_file, GdkPixbuf.Pixbuf)
    assert isinstance(icon_from_name, GdkPixbuf.Pixbuf)
    assert isinstance(icon_from_error, GdkPixbuf.Pixbuf)


def test_ask_question():
    """Simple test to see if the function does something
    and if the function correctly executes run and destroy (instead of,
    e.g., just show)"""
    window = Gtk.Window()

    with patch("gi.repository.Gtk.Dialog") as mock_dialog:
        ask_question(window, "Text", "Text")
        assert call.new().run() in mock_dialog.mock_calls
        assert call.new().destroy() in mock_dialog.mock_calls

    with patch("gi.repository.Gtk.Dialog") as mock_dialog:
        show_error(window, "Text", "Text")
        assert call.new().run() in mock_dialog.mock_calls
        assert call.new().destroy() in mock_dialog.mock_calls


def test_show_dialog_with_icon_async_without_running_loop():
    captured = {}
    mock_dialog = Mock()
    mock_dialog.connect.side_effect = captured.setdefault

    with patch(
        "qubes_config.widgets.gtk_utils._setup_dialog",
        return_value=mock_dialog,
    ):
        coro = show_dialog_with_icon_async(
            None, "Title", "Text", RESPONSES_OK, "qubes-info"
        )

        # step to `await future`: must reach it (fallback loop) instead of
        # raising RuntimeError('no running event loop')
        pending = coro.send(None)
        assert asyncio.isfuture(pending)

        captured["response"](mock_dialog, Gtk.ResponseType.OK)  # click

        try:
            coro.send(None)
        except StopIteration as stop:
            assert stop.value == Gtk.ResponseType.OK
            mock_dialog.destroy.assert_called_once()
        else:
            raise AssertionError("coroutine did not finish after response")


def test_get_theme():
    """test getting light/dark theme"""
    # first test dark theme
    screen = Gdk.Screen.get_default()
    provider = Gtk.CssProvider()
    provider.load_from_data(b"""
label {
    background: black;
    color: red;
}
""")
    Gtk.StyleContext.add_provider_for_screen(
        screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )

    label = Gtk.Label()

    assert not is_theme_light(label)

    # and a simple light theme

    screen = Gdk.Screen.get_default()
    provider = Gtk.CssProvider()
    provider.load_from_data(b"""
label {
    background: white;
    color: blue;
}""")
    Gtk.StyleContext.add_provider_for_screen(
        screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )

    label = Gtk.Label()

    assert is_theme_light(label)


def test_copy_to_global_clipboard(tmp_path):
    paths = {
        "APPVIEWER_LOCK": tmp_path / "appviewer.lock",
        "DATA": tmp_path / "qubes-clipboard.bin",
        "METADATA": tmp_path / "qubes-clipboard.bin.metadata",
        "FROM": tmp_path / "qubes-clipboard.bin.source",
        "XEVENT": tmp_path / "qubes-clipboard.bin.xevent",
    }
    image_copy_in_qube = '{\n"vmname":"work",\n"data_type":1\n}\n'
    paths["METADATA"].write_text(image_copy_in_qube)

    with patch.multiple(
        "qubes_config.widgets.gtk_utils",
        **{key: str(path) for key, path in paths.items()},
    ), patch("gi.repository.Gtk.get_current_event_time", return_value=4242):
        copy_to_global_clipboard("zażółć")

    assert paths["DATA"].read_text(encoding="utf-8") == "zażółć"
    assert paths["FROM"].read_text() == "dom0"
    assert paths["XEVENT"].read_text() == "4242"
    metadata = json.loads(paths["METADATA"].read_text())
    assert metadata["vmname"] == "dom0"
    assert metadata["successful"] == 1
    assert metadata["copy_action"] == 1
    assert metadata["data_type"] == 0
    assert metadata["sent_size"] == len("zażółć".encode("utf-8"))
    assert metadata["xevent_timestamp"] == 4242
