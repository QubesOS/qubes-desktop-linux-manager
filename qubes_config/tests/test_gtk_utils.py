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
import builtins
import json
import os
import re
import stat
from unittest.mock import patch, call, Mock

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, Gtk, Gdk

from ..widgets import gtk_utils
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


import pytest


def _clipboard_paths(tmp_path):
    names = {
        "APPVIEWER_LOCK": "appviewer.lock",
        "DATA": "qubes-clipboard.bin",
        "DATA_IMAGE": "qubes-clipboard.bin.image",
        "METADATA": "qubes-clipboard.bin.metadata",
        "FROM": "qubes-clipboard.bin.source",
        "XEVENT": "qubes-clipboard.bin.xevent",
    }
    return {key: tmp_path / name for key, name in names.items()}


def test_copy_to_global_clipboard(tmp_path):
    paths = _clipboard_paths(tmp_path)
    # Pre-populate files left by an earlier image copy from a qube and verify
    # that .source is overwritten in place (same inode) as the final write.
    paths["DATA_IMAGE"].write_bytes(b"\xff" * 16)
    paths["FROM"].write_text("work", encoding="ascii")
    source_inode_before = paths["FROM"].stat().st_ino
    paths["METADATA"].write_text(
        '{\n"vmname":"work",\n"xevent_timestamp":5,\n"cleared":0,\n'
        '"data_type":1,\n"image_width":2,\n"image_height":2\n}\n',
        encoding="ascii",
    )

    real_open = builtins.open
    write_order = []

    def tracking_open(file, mode, *args, **kwargs):
        if "w" in mode:
            write_order.append(os.path.basename(str(file)))
        return real_open(file, mode, *args, **kwargs)

    prev_umask = os.umask(0o022)
    try:
        with patch.multiple(
            "qubes_config.widgets.gtk_utils",
            **{key: str(path) for key, path in paths.items()},
        ), patch(
            "qubes_config.widgets.gtk_utils.time.monotonic",
            return_value=123.456,
        ), patch(
            "builtins.open",
            side_effect=tracking_open,
        ):
            copy_to_global_clipboard("zażółć")
    finally:
        restored_umask = os.umask(prev_umask)
    assert restored_umask == 0o022

    assert write_order == [
        "qubes-clipboard.bin",
        "qubes-clipboard.bin.xevent",
        "qubes-clipboard.bin.metadata",
        "qubes-clipboard.bin.source",
    ]
    assert paths["FROM"].stat().st_ino == source_inode_before
    for key in ("APPVIEWER_LOCK", "DATA", "XEVENT"):
        assert stat.S_IMODE(paths[key].stat().st_mode) == 0o660

    assert paths["DATA"].read_bytes() == "zażółć".encode("utf-8")
    assert paths["FROM"].read_text(encoding="ascii") == "dom0"
    assert paths["XEVENT"].read_text(encoding="ascii") == "123456\n"
    assert paths["DATA_IMAGE"].read_bytes() == b""

    raw_metadata = paths["METADATA"].read_text(encoding="ascii")
    lines = raw_metadata.splitlines()
    assert lines[0] == "{" and lines[-1] == "}"
    assert all(len(line) < 255 for line in lines)
    for idx, line in enumerate(lines[1:-1]):
        if idx < len(lines) - 3:
            assert line.endswith(",")
            line = line[:-1]
        assert re.fullmatch(r'"[A-Za-z0-9_-]+":("dom0"|[0-9]+)', line), line

    metadata = json.loads(raw_metadata)
    assert metadata["vmname"] == "dom0"
    assert metadata["xevent_timestamp"] == 123456
    assert metadata["copy_action"] == 1
    assert metadata["paste_action"] == 0
    assert metadata["successful"] == 1
    assert metadata["cleared"] == 0
    assert metadata["data_type"] == 0
    assert metadata["sent_size"] == len("zażółć".encode("utf-8"))
    assert gtk_utils.MAX_CLIPBOARD_BUFFER_SIZE == 256000
    assert metadata["buffer_size"] == 256000


def test_copy_to_global_clipboard_wraparound_and_permissions(tmp_path):
    paths = _clipboard_paths(tmp_path)

    prev_umask = os.umask(0o077)
    try:
        with patch.multiple(
            "qubes_config.widgets.gtk_utils",
            **{key: str(path) for key, path in paths.items()},
        ), patch(
            "qubes_config.widgets.gtk_utils.time.monotonic",
            return_value=4294967.296 + 1.5,
        ):
            copy_to_global_clipboard("a" * 256000)
    finally:
        restored_umask = os.umask(prev_umask)
    assert restored_umask == 0o077

    metadata = json.loads(paths["METADATA"].read_text(encoding="ascii"))
    # the 32-bit millisecond clock of the X server wraps around
    assert metadata["xevent_timestamp"] == 1500
    assert metadata["sent_size"] == 256000
    assert paths["XEVENT"].read_text(encoding="ascii") == "1500\n"
    assert not paths["DATA_IMAGE"].exists()
    for key in ("APPVIEWER_LOCK", "DATA", "XEVENT", "METADATA", "FROM"):
        assert stat.S_IMODE(paths[key].stat().st_mode) == 0o660


def test_copy_to_global_clipboard_rejects_empty_and_oversized(tmp_path):
    paths = _clipboard_paths(tmp_path)
    paths["DATA"].write_bytes(b"existing")

    with patch.multiple(
        "qubes_config.widgets.gtk_utils",
        **{key: str(path) for key, path in paths.items()},
    ):
        with pytest.raises(ValueError):
            copy_to_global_clipboard("")
        # 90,000 3-byte UTF-8 characters = 270,000 bytes (> 256,000)
        with pytest.raises(ValueError):
            copy_to_global_clipboard("\u20ac" * 90000)
        with pytest.raises(ValueError):
            copy_to_global_clipboard("a" * (256000 + 1))

    assert paths["DATA"].read_bytes() == b"existing"
    assert not paths["METADATA"].exists()
