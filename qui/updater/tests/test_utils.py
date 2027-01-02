# -*- encoding: utf8 -*-
#
# The Qubes OS Project, http://www.qubes-os.org
#
# Copyright (C) 2022 Marta Marczykowska-Górecka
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
from types import SimpleNamespace
from unittest.mock import Mock

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gtk  # isort:skip

from qui.updater.utils import enable_treeview_keyboard_nav
from qui.utils import check_support
from qubesadmin.tests.mock_app import MockQubes, MockQube


def test_check_support():
    qapp = MockQubes()
    vm_supported = MockQube("test-qube-1", qapp, features={"os-eol": "2060-01-01"})
    vm_not_supported = MockQube("test-qube-2", qapp, features={"os-eol": "1990-01-01"})
    fedora_min = MockQube(
        "test-qube-3", qapp, features={"template-name": "fedora-36-minimal"}
    )
    fedora_xfce = MockQube(
        "test-qube-4", qapp, features={"template-name": "fedora-35-xfce"}
    )
    wrong_name = MockQube("test-qube-5", qapp, features={"template-name": "faedora-66"})
    debian_minimal = MockQube(
        "test-qube-6", qapp, features={"template-name": "debian-9-minimal"}
    )
    normal_debian = MockQube(
        "test-qube-7", qapp, features={"template-name": "debian-8"}
    )
    nothing_special = MockQube("test-qube-8", qapp)

    qapp.update_vm_calls()

    assert check_support(vm_supported)
    assert not check_support(vm_not_supported)

    assert not check_support(fedora_min)
    assert not check_support(fedora_xfce)
    assert check_support(wrong_name)
    assert not check_support(debian_minimal)
    assert not check_support(normal_debian)
    assert check_support(nothing_special)


def _setup_treeview_nav():
    handlers = {}
    treeview = Mock()
    treeview.connect.side_effect = handlers.__setitem__
    enable_treeview_keyboard_nav(treeview)
    return (
        treeview,
        handlers["key-press-event"],
        handlers["focus-in-event"],
    )


def test_enable_treeview_keyboard_nav_space_activates():
    treeview, on_key_press, _ = _setup_treeview_nav()
    path = Gtk.TreePath.new_first()
    col = Mock()
    treeview.get_cursor.return_value = (path, col)

    assert on_key_press(treeview, SimpleNamespace(keyval=Gdk.KEY_space, state=0))
    treeview.row_activated.assert_called_once_with(path, col)

    # Falls back to column 0 when get_cursor returns col=None.
    treeview.row_activated.reset_mock()
    fallback_col = Mock()
    treeview.get_cursor.return_value = (path, None)
    treeview.get_column.return_value = fallback_col
    assert on_key_press(treeview, SimpleNamespace(keyval=Gdk.KEY_space, state=0))
    treeview.row_activated.assert_called_once_with(path, fallback_col)


def test_enable_treeview_keyboard_nav_ignores_modifiers_and_other_keys():
    treeview, on_key_press, _ = _setup_treeview_nav()
    path = Gtk.TreePath.new_first()
    treeview.get_cursor.return_value = (path, Mock())

    for state in (
        Gdk.ModifierType.CONTROL_MASK,
        Gdk.ModifierType.MOD1_MASK,
    ):
        assert not on_key_press(
            treeview, SimpleNamespace(keyval=Gdk.KEY_space, state=state)
        )

    assert not on_key_press(treeview, SimpleNamespace(keyval=Gdk.KEY_Return, state=0))

    treeview.get_cursor.return_value = (None, None)
    assert not on_key_press(treeview, SimpleNamespace(keyval=Gdk.KEY_space, state=0))
    treeview.row_activated.assert_not_called()


def test_enable_treeview_keyboard_nav_focus_in():
    treeview, _, on_focus_in = _setup_treeview_nav()
    col0 = Mock()
    treeview.get_column.return_value = col0

    # Non-empty model without cursor sets initial cursor on row 0.
    treeview.get_cursor.return_value = (None, None)
    treeview.get_model.return_value = ["row1", "row2"]
    assert not on_focus_in(treeview, Mock())
    treeview.set_cursor.assert_called_once_with(Gtk.TreePath.new_first(), col0, False)

    # Empty model, None model, or already-set cursor leaves cursor untouched.
    treeview.set_cursor.reset_mock()
    treeview.get_model.return_value = []
    assert not on_focus_in(treeview, Mock())

    treeview.get_model.return_value = None
    assert not on_focus_in(treeview, Mock())

    treeview.get_model.return_value = ["row1"]
    treeview.get_cursor.return_value = (Gtk.TreePath.new_first(), col0)
    assert not on_focus_in(treeview, Mock())
    treeview.set_cursor.assert_not_called()
