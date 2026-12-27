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
# pylint: disable=missing-module-docstring
# pylint: disable=missing-function-docstring
# pylint: disable=missing-class-docstring
# pylint: disable=protected-access

import time
from unittest.mock import patch

from qubesadmin.tests.mock_app import MockQube
from ..global_config.global_config import (
    GlobalConfig,
    ClipboardHandler,
    VMCollection,
    Qubes,
    PolicyHandler,
)
from ..global_config.settings_search import SettingsSearch
from ..global_config.basics_handler import BasicSettingsHandler
from qubesadmin.tests import TestVMCollection, QubesTest

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gtk

# this entire file has a peculiar arrangement with mock signal registration:
# to enable tests from this file to run alone,
# a test_builder fixture is requested because it will try to register
# signals in "test" mode


show_dialog_with_icon_path = (
    "qubes_config.global_config.global_config.show_dialog_with_icon"
)


@patch("qubesadmin.app.VMCollection", TestVMCollection)
def test_vmcollection_global_config(test_qapp):
    test_qapp._qubes["disp123"] = MockQube(
        name="disp123",
        qapp=test_qapp,
        klass="DispVM",
        auto_cleanup=True,
    )
    # this dispvm will die suddenly in the middle of Global Config running
    test_qapp._qubes["disp666"] = MockQube(
        name="disp666",
        qapp=test_qapp,
        klass="DispVM",
    )

    test_qapp.update_vm_calls()

    collection = VMCollection(test_qapp)
    test_qapp.expected_calls[
        ("disp666", "admin.vm.property.Get", "auto_cleanup", None)
    ] = b"2\x00QubesNoSuchPropertyError\x00\x00DispVM suddenly died!\x00"
    for vm in collection:
        assert vm.name != "disp123"
        assert vm.name != "disp666"


@patch("qubesadmin.Qubes", QubesTest)
def test_qubes_global_config():
    app = Qubes()
    app.domains = {}
    assert app.domains == {}


@patch("subprocess.check_output")
@patch("qubes_config.global_config.global_config.show_error")
def test_global_config_init(
    mock_error, mock_subprocess, test_qapp, test_policy_manager, test_builder
):
    mock_subprocess.return_value = b""
    app = GlobalConfig(test_qapp, test_policy_manager)
    # do not call do_activate - it will make Gtk confused and, in case
    # of errors, spawn an entire screenful of windows
    app.perform_setup()
    assert test_builder

    # switch across pages, nothing should happen
    while (
        app.main_notebook.get_nth_page(app.main_notebook.get_current_page()).get_name()
        != "thisdevice"
    ):
        app.main_notebook.next_page()

    # find clipboard
    app.main_notebook.set_current_page(0)

    while (
        app.main_notebook.get_nth_page(app.main_notebook.get_current_page()).get_name()
        != "clipboard"
    ):
        app.main_notebook.next_page()

    clipboard_page_num = app.main_notebook.get_current_page()
    handler = app.get_current_page()
    assert isinstance(handler, ClipboardHandler)

    assert handler.copy_combo.get_active_id() == "default (Ctrl+Shift+C)"
    handler.copy_combo.set_active_id("Ctrl+Win+C")

    # Search must respect the same unsaved-changes prompt as clicking a tab.
    app.main_window.show()
    with patch(show_dialog_with_icon_path) as mock_ask:
        mock_ask.return_value = Gtk.ResponseType.CANCEL
        app.search.entry.set_text("memory balancing")
        app.search.entry.emit("activate")
        mock_ask.assert_called_once()
        assert app.search.current is None
        time.sleep(0.01)
        while Gtk.events_pending():
            Gtk.main_iteration()
        assert app.main_notebook.get_current_page() == clipboard_page_num
        assert handler.copy_combo.get_active_id() == "Ctrl+Win+C"
        app.search.entry.set_text("")

    # try to move away from page, we should get a warning
    with patch(show_dialog_with_icon_path) as mock_ask:
        mock_ask.return_value = Gtk.ResponseType.NO
        app.main_notebook.set_current_page(clipboard_page_num + 1)

    assert app.main_notebook.get_current_page() == clipboard_page_num + 1
    app.main_notebook.set_current_page(clipboard_page_num)

    assert handler.copy_combo.get_active_id() == "default (Ctrl+Shift+C)"
    handler.copy_combo.set_active_id("Ctrl+Win+C")

    # try to move away from page, we should get a warning
    with patch(show_dialog_with_icon_path) as mock_ask, patch(
        "qubes_config.global_config.basics_handler.apply_feature_change"
    ) as mock_apply:
        mock_ask.return_value = Gtk.ResponseType.YES
        app.main_notebook.set_current_page(clipboard_page_num + 1)
        mock_apply.assert_called_with(
            test_qapp.domains["dom0"],
            "gui-default-secure-copy-sequence",
            "Ctrl-Mod4-c",
        )

    mock_error.assert_not_called()


@patch("subprocess.check_output")
@patch("qubes_config.global_config.global_config.show_error")
def test_global_config_page_change(
    mock_error, mock_subprocess, test_qapp, test_policy_manager, test_builder
):
    mock_subprocess.return_value = b""
    app = GlobalConfig(test_qapp, test_policy_manager)
    # do not call do_activate - it will make Gtk confused and, in case
    # of errors, spawn an entire screenful of windows
    app.perform_setup()
    assert test_builder

    while (
        app.main_notebook.get_nth_page(app.main_notebook.get_current_page()).get_name()
        != "file"
    ):
        app.main_notebook.next_page()

    file_page_num = app.main_notebook.get_current_page()
    handler = app.get_current_page()
    assert isinstance(handler, PolicyHandler)

    # make a small change
    handler.enable_radio.set_active(True)
    handler.add_button.clicked()

    for child in handler.current_rows:
        if child.editing:
            child.activate()
            child.source_widget.model.select_value("sys-net")
            child.validate_and_save()

    for row in handler.current_rows:
        if row.rule.source == "sys-net":
            break
    else:
        assert False  # didn't find the change

    # try to switch pages but refuse to save changes
    with patch(show_dialog_with_icon_path) as mock_ask:
        mock_ask.return_value = Gtk.ResponseType.NO
        app.main_notebook.next_page()
        mock_ask.assert_called()

    # wait to make sure we don't accidentally catch the pre-corrected page
    while Gtk.events_pending():
        Gtk.main_iteration()
    time.sleep(1)

    assert app.main_notebook.get_current_page() == file_page_num + 1
    app.main_notebook.prev_page()

    # changes should not be made
    for row in handler.current_rows:
        assert row.rule.source != "sys-net"

    # make changes and try to stick to them
    handler.enable_radio.set_active(True)
    handler.add_button.clicked()

    for child in handler.current_rows:
        if child.editing:
            child.activate()
            child.source_widget.model.select_value("sys-net")
            child.validate_and_save()
            break
    else:
        assert False

    # file should not yet exist
    assert handler.policy_file_name not in test_policy_manager.policy_client.files

    # save changes
    with patch(show_dialog_with_icon_path) as mock_ask:
        mock_ask.return_value = Gtk.ResponseType.YES
        app.main_notebook.next_page()
        mock_ask.assert_called()

    while Gtk.events_pending():
        Gtk.main_iteration()
    time.sleep(0.1)

    # changes should have been done
    assert (
        "sys-net" in test_policy_manager.policy_client.files[handler.policy_file_name]
    )

    mock_error.assert_not_called()


@patch("subprocess.check_output")
@patch("qubes_config.global_config.global_config.show_error")
def test_global_config_failure(
    mock_error, mock_subprocess, test_qapp, test_policy_manager, test_builder
):
    mock_subprocess.return_value = b""
    app = GlobalConfig(test_qapp, test_policy_manager)
    # do not call do_activate - it will make Gtk confused and, in case
    # of errors, spawn an entire screenful of windows
    app.perform_setup()

    assert test_builder

    # we should be at first page
    assert app.main_notebook.get_current_page() == 0
    handler = app.get_current_page()
    assert isinstance(handler, BasicSettingsHandler)

    # change something manually
    handler.fullscreen_combo.set_active_id("disallow")

    # try to switch pages, error will occur on saving
    with patch(show_dialog_with_icon_path) as mock_ask, patch(
        "qubes_config.global_config.global_config.GLib.timeout_add"
    ) as mock_timeout:
        mock_ask.return_value = Gtk.ResponseType.YES
        app.main_notebook.next_page()
        mock_ask.assert_called()
        mock_error.assert_called()

        # and we called the timer to switch back to self; can't check
        # if switch was successful because we don't have the main
        # loop in these tests
        mock_timeout.assert_called()


@patch("subprocess.check_output")
@patch("qubes_config.global_config.global_config.show_error")
def test_global_config_broken_system(
    mock_error,
    mock_subprocess,
    test_qapp_broken,
    test_policy_manager,
    test_builder,
):
    mock_subprocess.return_value = b""
    app = GlobalConfig(test_qapp_broken, test_policy_manager)
    # do not call do_activate - it will make Gtk confused and, in case
    # of errors, spawn an entire screenful of windows
    app.perform_setup()
    assert test_builder

    # switch across pages, nothing should happen
    while (
        app.main_notebook.get_nth_page(app.main_notebook.get_current_page()).get_name()
        != "thisdevice"
    ):
        app.main_notebook.next_page()

    mock_error.assert_not_called()


@patch("subprocess.check_output")
@patch("qubes_config.global_config.global_config.show_error")
def test_global_config_open_at(
    mock_error, mock_subprocess, test_qapp, test_policy_manager, real_builder
):
    mock_subprocess.return_value = b""
    app = GlobalConfig(test_qapp, test_policy_manager)
    # do not call do_activate - it will make Gtk confused and, in case
    # of errors, spawn an entire screenful of windows
    app.perform_setup()
    assert real_builder

    with patch("builtins.print", side_effect=print) as mock_print:
        app.scroll_to_location("basics")
        mock_print.assert_not_called()
        app.scroll_to_location("basics#default_qubes")
        mock_print.assert_not_called()
        app.scroll_to_location("basics#window_management")
        mock_print.assert_not_called()
        app.scroll_to_location("basics#memory_balancing")
        mock_print.assert_not_called()
        app.scroll_to_location("basics#linux_kernel")
        mock_print.assert_not_called()

        app.scroll_to_location("usb")
        mock_print.assert_not_called()
        app.scroll_to_location("usb#usb_input")
        mock_print.assert_not_called()
        app.scroll_to_location("usb#u2f")
        mock_print.assert_not_called()

        app.scroll_to_location("updates")
        mock_print.assert_not_called()
        app.scroll_to_location("updates#dom0_updates")
        mock_print.assert_not_called()
        app.scroll_to_location("updates#check_for_updates")
        mock_print.assert_not_called()
        app.scroll_to_location("updates#update_proxy")
        mock_print.assert_not_called()
        app.scroll_to_location("updates#template_repositories")
        mock_print.assert_not_called()

        app.scroll_to_location("splitgpg")
        mock_print.assert_not_called()

        app.scroll_to_location("clipboard")
        mock_print.assert_not_called()
        app.scroll_to_location("clipboard#clipboard_shortcut")
        mock_print.assert_not_called()
        app.scroll_to_location("clipboard#clipboard_policy")
        mock_print.assert_not_called()

        app.scroll_to_location("file")
        mock_print.assert_not_called()
        app.scroll_to_location("file#filecopy_policy")
        mock_print.assert_not_called()

        app.scroll_to_location("disposables#open_in_disposable")
        mock_print.assert_not_called()
        app.scroll_to_location("disposables#open_url_in_disposable")
        mock_print.assert_not_called()
        app.scroll_to_location("disposables#preloading")
        mock_print.assert_not_called()

        app.scroll_to_location("thisdevice")
        mock_print.assert_not_called()

        # and check a faulty location
        app.scroll_to_location("error#words")
        mock_print.assert_called()

    mock_error.assert_not_called()


def click_spin_button(spin_button: Gtk.SpinButton, direction: Gtk.SpinType):
    # GTK parses the text before each step
    spin_button.update()
    spin_button.spin(direction, 0)


@patch("subprocess.check_output")
@patch("qubes_config.global_config.global_config.show_error")
def test_global_config_clipboard_size_plus(
    mock_error, mock_subprocess, test_qapp, test_policy_manager, test_builder
):
    mock_subprocess.return_value = b""
    app = GlobalConfig(test_qapp, test_policy_manager)
    app.perform_setup()
    assert test_builder

    handler = app.handlers["clipboard"]
    assert isinstance(handler, ClipboardHandler)
    text_spin = handler.text_size_spin
    image_spin = handler.image_size_spin
    assert "64 kB" in text_spin.get_text()
    assert "32 MiB" in image_spin.get_text()

    # PyGObject reports handler exceptions to sys.excepthook
    with patch("sys.excepthook") as mock_hook:
        click_spin_button(text_spin, Gtk.SpinType.STEP_FORWARD)
        image_spin.update()
        image_text = image_spin.get_text()
        click_spin_button(image_spin, Gtk.SpinType.STEP_FORWARD)

    mock_hook.assert_not_called()
    assert text_spin.get_text() == "65 kB"
    assert "32 MiB" in image_text
    assert image_spin.get_text() == "33 MiB"

    with patch(
        "qubes_config.global_config.basics_handler.apply_feature_change"
    ) as mock_apply:
        handler.save()
    mock_apply.assert_any_call(
        test_qapp.domains["dom0"], "gui-default-max-clipboard-size", 65000
    )
    mock_apply.assert_any_call(
        test_qapp.domains["dom0"],
        "gui-default-max-clipboard-image-size",
        33 * 1024 * 1024,
    )

    mock_error.assert_not_called()


@patch("subprocess.check_output")
@patch("qubes_config.global_config.global_config.show_error")
def test_global_config_clipboard_size_minus(
    mock_error, mock_subprocess, test_qapp, test_policy_manager, test_builder
):
    mock_subprocess.return_value = b""
    app = GlobalConfig(test_qapp, test_policy_manager)
    app.perform_setup()
    assert test_builder

    handler = app.handlers["clipboard"]
    assert isinstance(handler, ClipboardHandler)

    for spin_button, decreased in (
        (handler.text_size_spin, "63 kB"),
        (handler.image_size_spin, "31 MiB"),
    ):
        adjustment = spin_button.get_adjustment()
        assert adjustment.get_value() > adjustment.get_lower()
        click_spin_button(spin_button, Gtk.SpinType.STEP_BACKWARD)
        assert spin_button.get_text() == decreased

    with patch(
        "qubes_config.global_config.basics_handler.apply_feature_change"
    ) as mock_apply:
        handler.save()
    mock_apply.assert_any_call(
        test_qapp.domains["dom0"], "gui-default-max-clipboard-size", 63000
    )
    mock_apply.assert_any_call(
        test_qapp.domains["dom0"],
        "gui-default-max-clipboard-image-size",
        31 * 1024 * 1024,
    )

    mock_error.assert_not_called()


@patch("subprocess.check_output")
@patch("qubes_config.global_config.global_config.show_error")
def test_global_config_clipboard_alignment(
    mock_error, mock_subprocess, test_qapp, test_policy_manager, test_builder
):
    mock_subprocess.return_value = b""
    app = GlobalConfig(test_qapp, test_policy_manager)
    app.perform_setup()
    assert test_builder

    handler = app.handlers["clipboard"]
    notebook = app.main_notebook
    for page_num in range(notebook.get_n_pages()):
        if notebook.get_nth_page(page_num).get_name() == "clipboard":
            notebook.set_current_page(page_num)
    app.main_window.show()

    widgets = (
        handler.copy_combo,
        handler.paste_combo,
        handler.text_size_spin,
        handler.image_size_spin,
    )
    minimum = app.main_window.get_preferred_width().minimum_width
    # 921 px is the width on a 1024 px screen
    for width in (minimum, 921, 1000, 1100, 1280):
        allocation = app.main_window.get_allocation()
        allocation.width = max(width, minimum)
        app.main_window.size_allocate(allocation)
        starts = {
            widget.translate_coordinates(app.main_window, 0, 0)[0] for widget in widgets
        }
        assert len(starts) == 1, (width, starts)

    mock_error.assert_not_called()


def test_settings_search(real_builder):
    window = real_builder.get_object("main_window")
    notebook = real_builder.get_object("main_notebook")
    search = SettingsSearch(notebook)
    window.show()
    try:
        notebook.set_current_page(0)
        search.entry.set_text("  SHORTCUTS  clipboard ")
        assert notebook.get_current_page() == 0
        search.entry.emit("activate")
        page = notebook.get_nth_page(notebook.get_current_page())
        assert page.get_name() == "clipboard"
        assert search.current.get_text() == "Clipboard Shortcuts"
        match = search.current
        assert match.get_style_context().has_class("search-match")

        search.entry.emit("stop-search")
        assert not match.get_style_context().has_class("search-match")
        assert search.status.get_text() == ""
        match.hide()
        search.entry.set_text("clipboard shortcuts")
        assert (page, match) not in search._matches()
        search.entry.set_text("no-such-setting-8356")
        search.entry.emit("activate")
        assert not search._matches()
        assert not search.buttons[0].get_sensitive()

        search.entry.set_text("qube")
        matches = search._matches()
        assert len(matches) > 1
        search.entry.emit("previous-match")
        assert search.current == matches[-1][1]
        search.entry.emit("next-match")
        assert search.current == matches[0][1]
    finally:
        window.destroy()
