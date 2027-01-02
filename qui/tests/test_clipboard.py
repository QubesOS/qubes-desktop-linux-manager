# The Qubes OS Project, https://www.qubes-os.org/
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
# with this program; if not, see <https://www.gnu.org/licenses/>.
"""Tests of the notifications about a too large global clipboard"""

from unittest import mock

import pytest

from qui import clipboard


def copy_message(**kwargs):
    """Return the text of the notification about copying"""
    metadata = {
        "vmname": "test-vm",
        "sent_size": 10,
        "buffer_size": 64000,
        "malformed_request": 0,
        "oversized_request": 0,
        "qrexec_clipboard": 0,
        "successful": 0,
        "cleared": 0,
        "data_type": clipboard.DATA_TYPE_TEXT,
    }
    metadata.update(kwargs)
    app = mock.Mock()
    handler = clipboard.EventHandler(pevent=None, loop=mock.Mock(), gtk_app=app)
    handler._copy(metadata)  # pylint: disable=protected-access
    app.update_clipboard_contents.assert_called_once()
    assert app.update_clipboard_contents.call_args.kwargs["icon"].startswith("dialog-")
    return app.update_clipboard_contents.call_args.kwargs["message"]


@pytest.mark.parametrize("size", [64001, clipboard.MAX_TEXT_SIZE])
def test_over_limit(size):
    message = copy_message(sent_size=size, oversized_request=1)
    assert f"send {size} bytes (" in message
    assert ") bytes" not in message
    assert "limit is 64000 bytes" in message
    assert "Global Config" in message
    assert "qvm-copy" in message


@pytest.mark.parametrize("limit", [64000, clipboard.MAX_TEXT_SIZE])
def test_over_maximum(limit):
    message = copy_message(
        sent_size=clipboard.MAX_TEXT_SIZE + 1,
        buffer_size=limit,
        oversized_request=1,
    )
    assert "more than 256000 bytes" in message
    assert "256001" not in message
    assert "Global Config" not in message
    assert "qvm-copy" in message


def test_image_over_limit():
    message = copy_message(
        sent_size=40000000,
        buffer_size=33554432,
        oversized_request=1,
        data_type=clipboard.DATA_TYPE_IMAGE,
    )
    assert "send 40000000 bytes (" in message
    assert "limit is 33554432 bytes" in message
    assert "Global Config" in message


def test_possible_truncation():
    message = copy_message(sent_size=64000, qrexec_clipboard=1, successful=1)
    assert "send 64000 bytes (" in message
    assert ") bytes" not in message
