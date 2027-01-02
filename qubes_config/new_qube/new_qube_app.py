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
"""
New Qube program.
"""

# pylint: disable=import-error
import subprocess
import sys
from typing import Optional, Dict, Any
import importlib.resources
import logging

import qubesadmin
import qubesadmin.events
import qubesadmin.exc
import qubesadmin.vm
from .application_selector import ApplicationBoxHandler
from .template_handler import TemplateHandler, TemplateSelector
from .network_selector import NetworkSelector
from .advanced_handler import AdvancedHandler
from ..widgets.gtk_utils import (
    load_icon,
    show_error,
    load_theme,
    show_dialog_with_icon,
    RESPONSES_OK,
)
from ..widgets.gtk_widgets import (
    ProgressBarDialog,
    ImageListModeler,
    ViewportHandler,
)

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk, GObject, GLib, Gio

import gettext

t = gettext.translation("desktop-linux-manager", fallback=True)
_ = t.gettext


logger = logging.getLogger("qubes-new-qube")
WHONIX_QUBE_NAME = "sys-whonix"


class CreateNewQube(Gtk.Application):
    """
    Main Gtk.Application for new qube widget.
    """

    def __init__(self, qapp):
        """
        :param qapp: qubesadmin.Qubes object
        """
        super().__init__(
            application_id="org.qubesos.newqube",
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )
        self.qapp: qubesadmin.Qubes = qapp
        self.open_at: str | None = None

        self.builder: Optional[Gtk.Builder] = None
        self.main_window: Optional[Gtk.Window] = None
        self.template_selector: Optional[TemplateSelector] = None

        self.add_main_option(
            "open-at",
            ord("o"),
            GLib.OptionFlags.NONE,
            GLib.OptionArg.STRING,
            "Open new qube tool at provided qube type (application, template, "
            "standalone, named-disposable, disposable-template)",
            "qube-type",
        )

        self.progress_bar_dialog = ProgressBarDialog(
            self, _("Loading available applications...")
        )

    def do_activate(self, *args, **kwargs):
        """
        Method called whenever this program is run; it executes actual setup
        only at true first start, in other cases just presenting the main window
        to user.
        """
        self.register_signals()
        self.perform_setup()
        assert self.main_window
        self.main_window.show()
        if (
            self.main_window.get_allocated_width()
            > self.main_window.get_screen().get_width()
        ):
            width = int(self.main_window.get_screen().get_width() * 0.9)
        else:
            # try to have at least 1100 pixels
            width = min(int(self.main_window.get_screen().get_width() * 0.9), 800)
        if (
            self.main_window.get_allocated_height()
            > self.main_window.get_screen().get_height() * 0.9
        ):
            height = int(self.main_window.get_screen().get_height() * 0.9)
        else:
            height = self.main_window.get_allocated_height()
        self.main_window.resize(width, height)

        match self.open_at:
            case "application":
                self.qube_type_app.set_active(True)
            case "template":
                self.qube_type_template.set_active(True)
            case "standalone":
                self.qube_type_standalone.set_active(True)
            case "named-disposable":
                self.qube_type_disposable.set_active(True)
            case "disposable-template":
                self.qube_type_dvm_template.set_active(True)
            case _:
                self.qube_type_app.set_active(True)

        self.hold()

    def perform_setup(self):
        # pylint: disable=attribute-defined-outside-init
        """
        The function that performs actual widget realization and setup. Should
        be only called once, in the main instance of this application.
        """
        self.builder = Gtk.Builder()
        glade_ref = importlib.resources.files("qubes_config") / "new_qube.glade"
        with importlib.resources.as_file(glade_ref) as path:
            self.builder.add_from_file(str(path))

        self.main_window = self.builder.get_object("main_window")
        self.qube_name: Gtk.Entry = self.builder.get_object("qube_name")
        self.qube_label_combo: Gtk.ComboBox = self.builder.get_object("qube_label")

        load_theme(
            widget=self.main_window,
            package_name="qubes_config",
            light_file_name="qubes-new-qube-light.css",
            dark_file_name="qubes-new-qube-dark.css",
        )

        self.progress_bar_dialog.show_all()
        self.progress_bar_dialog.update_progress(0.1)

        self.template_handler = TemplateHandler(self.builder, self.qapp)

        self.progress_bar_dialog.update_progress(0.1)

        self.qube_type_app: Gtk.RadioButton = self.builder.get_object("qube_type_app")
        self.qube_type_template: Gtk.RadioButton = self.builder.get_object(
            "qube_type_template"
        )
        self.qube_type_standalone: Gtk.RadioButton = self.builder.get_object(
            "qube_type_standalone"
        )
        self.qube_type_disposable: Gtk.RadioButton = self.builder.get_object(
            "qube_type_disposable"
        )
        self.qube_type_dvm_template: Gtk.RadioButton = self.builder.get_object(
            "qube_type_dvm_template"
        )

        self.tooltips = {
            "qube_type_app": self.builder.get_object("qube_type_app_q"),
            "qube_type_template": self.builder.get_object("qube_type_template_q"),
            "qube_type_standalone": self.builder.get_object("qube_type_standalone_q"),
            "qube_type_disposable": self.builder.get_object("qube_type_disposable_q"),
            "qube_type_dvm_template": self.builder.get_object(
                "qube_type_dvm_template_q"
            ),
        }

        qube_type_buttons = [
            self.qube_type_app,
            self.qube_type_template,
            self.qube_type_standalone,
            self.qube_type_disposable,
            self.qube_type_dvm_template,
        ]
        for btn in qube_type_buttons:
            btn.connect("toggled", self._type_selected)
            btn.connect(
                "key-press-event",
                self._on_type_key_press,
                qube_type_buttons,
            )

        label_dict = {}
        for label in self.qapp.labels:
            label_dict[str(label)] = {
                "icon": f"appvm-{label}",
                "object": str(label),
            }

        self.qube_label_modeler = ImageListModeler(
            combobox=self.qube_label_combo, value_list=label_dict
        )

        self.qube_name.connect("changed", self._name_changed)
        self.qube_name.connect("focus-out-event", self._name_changed)

        self.progress_bar_dialog.update_progress(0.1)

        self.network_selector = NetworkSelector(self.builder, self.qapp)

        self.progress_bar_dialog.update_progress(0.1)

        self.app_box_handler = ApplicationBoxHandler(
            self.builder, self.template_handler
        )

        self.progress_bar_dialog.update_progress(0.1)

        self.advanced_handler = AdvancedHandler(self.builder, self.qapp)

        self.progress_bar_dialog.update_progress(0.1)

        self.create_button: Gtk.Button = self.builder.get_object("create_button")
        self.create_button.connect("clicked", self._do_create_qube)

        self.cancel_button: Gtk.Button = self.builder.get_object("cancel_button")
        self.cancel_button.connect("clicked", self._quit)

        self.viewport_handler = ViewportHandler(
            self.main_window, [self.builder.get_object("main_scrolled_window")]
        )

        self.main_window.connect("delete-event", self._quit)

        self.progress_bar_dialog.update_progress(1)
        self.progress_bar_dialog.hide()

        self.main_window.set_focus(self.qube_name)

    def _quit(self, *_args):
        self.quit()

    @staticmethod
    def _on_type_key_press(widget, event, buttons):
        if event.keyval not in (Gdk.KEY_Up, Gdk.KEY_Down):
            return False
        if widget not in buttons:
            return False
        idx = buttons.index(widget)
        step = -1 if event.keyval == Gdk.KEY_Up else 1
        target = buttons[(idx + step) % len(buttons)]
        target.grab_focus()
        target.set_active(True)
        return True

    @staticmethod
    def register_signals():
        """Register necessary Gtk signals"""
        GObject.signal_new(
            "template-changed",
            Gtk.Window,
            GObject.SignalFlags.RUN_LAST,
            None,
            (str,),
        )

    def _name_changed(self, entry: Gtk.Entry, event=None):
        # pylint: disable=unused-argument
        if not entry.get_text():
            self.create_button.set_sensitive(False)
            self.qube_name.get_style_context().add_class("invalid_entry")
        else:
            self.create_button.set_sensitive(True)
            self.qube_name.get_style_context().remove_class("invalid_entry")

    def _type_selected(self, button: Gtk.RadioButton):
        button_name = button.get_name()
        if not button.get_active():
            self.tooltips[button_name].set_from_pixbuf(
                load_icon("qubes-question", 20, 20)
            )
            return
        self.template_handler.change_vm_type(button_name)

        if button_name == "qube_type_template":
            self.network_selector.network_none.set_active(True)
        else:
            self.network_selector.network_default.set_active(True)

        self.tooltips[button_name].set_from_pixbuf(load_icon("qubes-question", 20, 20))

    def _do_create_qube(self, *_args):
        label = self.qube_label_modeler.get_selected()
        name = self.qube_name.get_text()

        if not label or not name:
            raise ValueError

        if self.qube_type_template.get_active():
            klass = "TemplateVM"
        elif self.qube_type_standalone.get_active():
            klass = "StandaloneVM"
        elif self.qube_type_disposable.get_active():
            klass = "DispVM"
        else:
            klass = "AppVM"

        properties: Dict[str, Any] = {
            "provides_network": self.advanced_handler.get_provides_network()
        }
        selected_netvm = self.network_selector.get_selected_netvm()
        if (
            not (klass == "TemplateVM" and selected_netvm is None)
            and selected_netvm != qubesadmin.DEFAULT
        ):
            properties["netvm"] = selected_netvm
        if (
            klass == "StandaloneVM"
            and not self.template_handler.get_selected_template()
        ):
            properties["virt_mode"] = "hvm"
            properties["kernel"] = None

        if self.advanced_handler.get_init_ram():
            properties["memory"] = self.advanced_handler.get_init_ram()

        if self.qube_type_dvm_template.get_active():
            properties["template_for_dispvms"] = True

        vm = None
        err = None

        try:
            vm = self._create_qube(
                vmclass=klass,
                name=name,
                label=label,
                template=self.template_handler.get_selected_template(),
                properties=properties,
                pool=self.advanced_handler.get_pool(),
            )
        except qubesadmin.exc.QubesException as qex:
            err = str(qex)
        except Exception as ex:  # pylint: disable=broad-except
            err = repr(ex)

        if err or not vm:
            show_error(
                self.main_window,
                _("Could not create qube"),
                _("An error occurred: {error}").format(error=err),
            )
            return

        apps = self.app_box_handler.get_selected_apps()

        if self.qube_type_dvm_template.get_active():
            vm.features["appmenus-dispvm"] = True

        if apps:
            with subprocess.Popen(
                ["qvm-appmenus", "--set-whitelist", "-", "--update", vm.name],
                stdin=subprocess.PIPE,
            ) as p:
                p.communicate("\n".join(apps).encode())
                if p.returncode != 0:
                    show_error(
                        self.main_window,
                        _("Failed to select applications"),
                        _("An error occurred: {error}").format(error=err),
                    )
                    return
        show_dialog_with_icon(
            self.main_window,
            _("Qube created"),
            _("Qube <b>{name}</b> created successfully!").format(
                name=GLib.markup_escape_text(vm.name)
            ),
            RESPONSES_OK,
            "qubes-ok",
        )

        if self.advanced_handler.get_launch_settings():
            try:
                subprocess.check_call(["qubes-vm-settings", str(vm)])
            except (subprocess.CalledProcessError, OSError) as ex:
                show_error(
                    self.main_window,
                    _("Could not open qube settings"),
                    _("An error occurred: {error}").format(error=ex),
                )
        if self.advanced_handler.get_install_system():
            try:
                subprocess.check_call(["qubes-vm-boot-from-device", str(vm)])
            except (subprocess.CalledProcessError, OSError) as ex:
                show_error(
                    self.main_window,
                    _("Could not boot qube from device"),
                    _("An error occurred: {error}").format(error=ex),
                )

        self.quit()

    def _create_qube(
        self, vmclass, name, label, template, properties, pool
    ) -> qubesadmin.vm.QubesVM:
        if vmclass in ["StandaloneVM", "TemplateVM"] and template is not None:
            args = {"ignore_volumes": ["private"]}
            if pool:
                args["pool"] = pool

            vm = self.qapp.clone_vm(template, name, vmclass, **args)
            vm.label = label
            for k, v in properties.items():
                setattr(vm, k, v)
        else:
            args = {"name": name, "label": label, "template": template}
            if pool:
                args["pool"] = pool

            vm = self.qapp.add_new_vm(vmclass, **args)
            for k, v in properties.items():
                setattr(vm, k, v)

        return vm

    def do_command_line(self, command_line):
        """
        Handle CLI arguments. This method overrides default do_command_line
        from Gtk.Application (and due to pygtk being dynamically generated
        pylint is confused about its arguments).
        """
        # pylint: disable=arguments-differ
        Gtk.Application.do_command_line(self, command_line)
        options = command_line.get_options_dict()
        options = options.end().unpack()
        if "open-at" in options:
            self.open_at = options["open-at"]
        else:
            self.open_at = None
        self.activate()
        return 0


def main():
    """
    Start the app
    """
    qapp = qubesadmin.Qubes()
    app = CreateNewQube(qapp)
    app.run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
