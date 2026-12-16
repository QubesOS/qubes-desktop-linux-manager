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
# pylint: disable=missing-function-docstring,protected-access
import subprocess
from unittest import mock

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf  # isort:skip

from qui import clipboard


def _png_bytes() -> bytes:
    pixbuf = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, 3, 2)
    pixbuf.fill(0xFF0000FF)
    ok, data = pixbuf.save_to_bufferv("png", [], [])
    assert ok
    return data


class FakeWlPaste:
    """Stands in for subprocess.run, serving a fixed clipboard."""

    def __init__(self, contents=None, fail_types=()):
        # contents: {mime type: bytes}; None means nothing copied
        self.contents = contents
        self.fail_types = fail_types
        self.calls = []

    def __call__(self, cmd, **kwargs):
        assert cmd[0] == "wl-paste"
        assert kwargs["timeout"] == clipboard.WL_PASTE_TIMEOUT
        args = cmd[1:]
        self.calls.append(args)
        if self.contents is None:
            return subprocess.CompletedProcess(cmd, 1, b"")
        if args == ["--list-types"]:
            out = "".join(t + "\n" for t in self.contents).encode()
            return subprocess.CompletedProcess(cmd, 0, out)
        mime_type = args[args.index("--type") + 1]
        if mime_type in self.fail_types:
            return subprocess.CompletedProcess(cmd, 1, b"")
        return subprocess.CompletedProcess(cmd, 0, self.contents[mime_type])


def _read(fake, xwayland=True, have_wl_paste=True):
    with mock.patch.object(clipboard, "is_xwayland", xwayland), mock.patch(
        "shutil.which", return_value="/usr/bin/wl-paste" if have_wl_paste else None
    ), mock.patch("subprocess.run", fake):
        return clipboard.read_wayland_clipboard()


def test_not_wayland_falls_back():
    fake = FakeWlPaste({"text/plain": b"x"})
    assert _read(fake, xwayland=False) is None
    assert not fake.calls


def test_no_wl_paste_falls_back():
    fake = FakeWlPaste({"text/plain": b"x"})
    assert _read(fake, have_wl_paste=False) is None
    assert not fake.calls


def test_wl_paste_failure_falls_back():
    fake = FakeWlPaste(None)
    assert _read(fake) is None


def test_wl_paste_missing_binary_falls_back():
    def run(*_args, **_kwargs):
        raise FileNotFoundError("wl-paste")

    assert _read(run) is None


def test_wl_paste_timeout_falls_back():
    def run(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

    assert _read(run) is None


def test_text_prefers_utf8():
    fake = FakeWlPaste(
        {
            "text/html": b"<b>no</b>",
            "TEXT": b"wrong",
            "text/plain;charset=utf-8": "grüße\n".encode(),
            "text/plain": b"wrong",
        }
    )
    assert _read(fake) == ("grüße\n", None)
    assert ["--no-newline", "--type", "text/plain;charset=utf-8"] in fake.calls


def test_text_x11_targets():
    fake = FakeWlPaste({"TARGETS": b"", "STRING": "café".encode("latin-1")})
    assert _read(fake) == ("café", None)


def test_text_skips_failing_type():
    fake = FakeWlPaste(
        {"UTF8_STRING": b"", "text/plain": b"fallback"},
        fail_types=("UTF8_STRING",),
    )
    assert _read(fake) == ("fallback", None)


def test_image_prefers_png():
    fake = FakeWlPaste({"image/bmp": b"not an image", "image/png": _png_bytes()})
    text, pixbuf = _read(fake)
    assert text is None
    assert (pixbuf.get_width(), pixbuf.get_height()) == (3, 2)
    assert fake.calls[1] == ["--type", "image/png"]


def test_text_wins_over_image():
    fake = FakeWlPaste({"image/png": _png_bytes(), "text/plain": b"caption"})
    assert _read(fake) == ("caption", None)


def test_undecodable_image_is_empty():
    fake = FakeWlPaste({"image/png": b"garbage"})
    assert _read(fake) == (None, None)


def test_unknown_types_are_empty():
    fake = FakeWlPaste({"application/x-qt-image": b"\0"})
    assert _read(fake) == (None, None)
