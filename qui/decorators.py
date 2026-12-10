#!/usr/bin/env python3
"""Decorators wrap a `qui.models.PropertiesModel` in a class
containing helpful representation methods.
"""

# pylint: disable=wrong-import-position,import-error

import gi  # isort:skip

gi.require_version("Gtk", "3.0")  # isort:skip
from gi.repository import Gtk, Pango, GLib, GdkPixbuf  # isort:skip
from qubesadmin import exc
from qubesadmin.utils import size_to_human

import gettext
import logging

t = gettext.translation("desktop-linux-manager", fallback=True)
_ = t.gettext

logger = logging.getLogger("qui-domains")

#: Icon pixel size at the default 96 DPI; scaled up by :func:`icon_size`.
BASE_ICON_SIZE = 16


def icon_size() -> int:
    """Icon pixel size matching the current DPI-scaled text.

    GTK scales fonts by the Xft DPI but loads these themed icons at a fixed
    pixel size, so on a high-DPI display the icons stay tiny while the text
    grows. Scale the base size by the same DPI ratio so icons track the text.
    """
    settings = Gtk.Settings.get_default()
    xft_dpi = settings.get_property("gtk-xft-dpi") if settings else -1
    # gtk-xft-dpi is the DPI times 1024, or -1 when unset.
    dpi = xft_dpi / 1024 if xft_dpi and xft_dpi > 0 else 96
    return max(1, round(BASE_ICON_SIZE * dpi / 96))


class PropertiesDecorator:
    """Base class for all decorators"""

    # pylint: disable=too-few-public-methods

    def __init__(self, obj, margins=(5, 5)) -> None:
        self.obj = obj
        self.margin_left = margins[0]
        self.margin_right = margins[1]
        super().__init__()

    def set_margins(self, widget):
        """Helper for setting the default margins on a widget"""
        widget.set_margin_left(self.margin_left)
        widget.set_margin_right(self.margin_right)


class DomainDecorator(PropertiesDecorator):
    """Useful methods for qube data representation"""

    def __init__(self, vm, margins=(5, 5)) -> None:
        super().__init__(vm, margins)
        self.vm = vm

    class VMName(Gtk.Box):
        def __init__(self, vm):
            super(DomainDecorator.VMName, self).__init__()
            self.vm = vm

            self.template_name = None
            self.next_template = None
            self.netvm_name = None
            self.cur_storage = None
            self.max_storage = None
            self.storage_error_logged = False

            self.updates_available = False
            self.outdated = False
            self.is_preload = False

            self.label = Gtk.Label(xalign=0)
            if self.vm:
                self.label.set_label(self.vm.name)
                if self.vm.klass != "AdminVM":
                    # disk usage is read on the first tooltip query
                    self.label.set_has_tooltip(True)
                    self.label.connect("query-tooltip", self.on_query_tooltip)
            else:
                self.label.set_markup(_("<b>Qube</b>"))
            self.pack_start(self.label, False, False, 0)

            self.outdated_icon = create_icon("outdated")
            self.updateable_icon = create_icon("software-update-available")
            self.preload_icon = create_icon("qubes-preloaded")

            self.outdated_icon.set_no_show_all(True)
            self.updateable_icon.set_no_show_all(True)
            self.preload_icon.set_no_show_all(True)

            self.updateable_icon.set_tooltip_text(_("Updates available"))
            self.outdated_icon.set_tooltip_text(
                _("Qube must be restarted to reflect changes in template")
            )
            self.preload_icon.set_tooltip_text(_("Preloaded disposable qube"))

            self.update_outdated(False)
            self.update_updateable()
            self.update_preload()
            self.update_template()

            self.pack_start(self.outdated_icon, False, False, 3)
            self.pack_start(self.updateable_icon, False, True, 3)
            self.pack_start(self.preload_icon, False, False, 3)

        def update_template(self):
            self.update_tooltip(template_changed=True)

        def update_preload(self):
            if self.vm is None:
                return
            try:
                is_preload = getattr(self.vm, "is_preload", False)
            except exc.QubesException:
                # no access to VM features
                is_preload = False
            self.preload_icon.set_visible(is_preload)
            self.is_preload = is_preload
            self.update_tooltip()

        def update_outdated(self, state):
            self.outdated_icon.set_visible(state)
            self.outdated = state
            self.update_tooltip()

        def update_updateable(self):
            if self.vm is None or not getattr(self.vm, "updateable", False):
                return
            try:
                updates_state = self.vm.features.get("updates-available", False)
            except exc.QubesException:
                # no access to VM features
                updates_state = False
            self.updateable_icon.set_visible(updates_state)
            self.updates_available = updates_state
            self.update_tooltip()

        def update_tooltip(
            self,
            netvm_changed=False,
            storage_changed=False,
            template_changed=False,
        ):

            if self.vm is None:
                return

            tooltip = f"<b>{self.vm.name}</b>"

            if self.vm.klass == "AdminVM":

                tooltip += _("\nAdministrative qube")

            else:
                if template_changed:
                    self.template_name = self.vm.get_active_template()
                    template_prop = getattr(self.vm, "template", None)
                    if (
                        hasattr(self.vm, "active_template")
                        and self.template_name != template_prop
                    ):
                        self.next_template = template_prop
                        self.update_outdated(True)
                    else:
                        self.next_template = None
                    self.template_name = (
                        _("None") if not self.template_name else str(self.template_name)
                    )

                if not self.netvm_name or netvm_changed:
                    self.netvm_name = getattr(self.vm, "netvm", _("permission denied"))
                    self.netvm_name = (
                        _("None") if not self.netvm_name else str(self.netvm_name)
                    )

                if storage_changed:
                    try:
                        cur_storage = self.vm.get_disk_utilization() / 1024**3
                    except (exc.QubesDaemonNoResponseError, KeyError):
                        cur_storage = 0

                    try:
                        max_storage = self.vm.volumes["private"].size / 1024**3
                    except (exc.QubesDaemonNoResponseError, KeyError):
                        max_storage = 0
                    # both or neither, if qubesd stops answering in between
                    self.cur_storage, self.max_storage = cur_storage, max_storage
                elif self.cur_storage is None:
                    # not read yet, on_query_tooltip() will do it
                    return

                if self.max_storage == 0:
                    perc_storage = 0
                else:
                    perc_storage = self.cur_storage / self.max_storage

                if self.next_template:
                    tooltip += _(
                        "\nActive Template: <b>{active_template}</b>"
                        "\nNext Template: <b>{next_template}</b>"
                    ).format(
                        active_template=self.template_name,
                        next_template=self.next_template,
                    )
                else:
                    tooltip += _("\nTemplate: <b>{template}</b>").format(
                        template=self.template_name
                    )
                tooltip += _(
                    "\nNetworking: <b>{netvm}</b>"
                    "\nPrivate storage: <b>{current_storage:.2f}GB/"
                    "{max_storage:.2f}GB ({perc_storage:.1%})</b>"
                ).format(
                    netvm=self.netvm_name,
                    current_storage=self.cur_storage,
                    max_storage=self.max_storage,
                    perc_storage=perc_storage,
                )

                if self.outdated:
                    tooltip += _("\n\nRestart qube to apply changes from template.")

                if self.updates_available:
                    tooltip += _("\n\nUpdates available.")

            self.label.set_tooltip_markup(tooltip)

        def on_query_tooltip(self, *_args):
            if self.cur_storage is None:
                try:
                    self.update_tooltip(storage_changed=True)
                except exc.QubesException as ex:
                    # no tooltip rather than a wrong one, try again on the
                    # next query; this runs on every pointer motion
                    if not self.storage_error_logged:
                        logger.warning(
                            "Cannot read the disk usage of %s: %s", self.vm.name, ex
                        )
                        self.storage_error_logged = True
            # let Gtk show the tooltip markup set by update_tooltip()
            return False

    def name(self):
        namebox = DomainDecorator.VMName(self.vm)
        return namebox

    class VMCPU(Gtk.Box):
        def __init__(self):
            super(DomainDecorator.VMCPU, self).__init__()

            self.cpu_label = Gtk.Label(xalign=1)
            self.cpu_label.set_width_chars(6)
            self.pack_start(self.cpu_label, True, True, 0)

        def update_state(self, cpu=0, header=False):
            if header:
                markup = _("<b>CPU</b>")
            elif cpu > 0:
                # pylint: disable=consider-using-f-string
                markup = "{:3d}%".format(cpu)
            else:
                color = (
                    self.cpu_label.get_style_context()
                    .get_color(Gtk.StateFlags.INSENSITIVE)
                    .to_color()
                )
                markup = f'<span color="{color.to_string()}">0%</span>'

            self.cpu_label.set_markup(markup)

    class VMMem(Gtk.Box):
        def __init__(self):
            super(DomainDecorator.VMMem, self).__init__()
            self.mem_label = Gtk.Label(xalign=1)
            self.pack_start(self.mem_label, True, True, 0)

        def update_state(self, memory=0, header=False):
            if header:
                markup = _("<b>RAM</b>")
            else:
                markup = f"{str(int(memory/1024))} MiB"

            self.mem_label.set_markup(markup)

    def memory(self):
        mem_widget = DomainDecorator.VMMem()
        self.set_margins(mem_widget)

        return mem_widget

    def cpu(self):
        cpu_widget = DomainDecorator.VMCPU()
        self.set_margins(cpu_widget)

        return cpu_widget

    def icon(self) -> Gtk.Image:
        """Returns a `Gtk.Image` containing the colored lock icon"""
        if self.vm is None:  # should not be called
            return None
        try:
            # this is a temporary, emergency fix for unexecpected conflict with
            # qui-devices rewrite
            icon = getattr(self.vm, "icon", self.vm.label.icon)
        except exc.QubesDaemonCommunicationError:
            # no permission to access icon
            icon = "appvm-black"
        size = icon_size()
        icon_vm = Gtk.IconTheme.get_default().load_icon(
            icon, size, Gtk.IconLookupFlags.FORCE_SIZE
        )
        icon_img = Gtk.Image.new_from_pixbuf(icon_vm)
        return icon_img

    def netvm(self) -> Gtk.Label:
        netvm = getattr(self.vm, "netvm", _("permission denied"))
        if netvm is None:
            label = Gtk.Label(_("No"), xalign=0)
        else:
            label = Gtk.Label(str(netvm), xalign=0)

        self.set_margins(label)
        return label


def device_hbox(device) -> Gtk.Box:
    """Returns a :class:`Gtk.Box` containing the device name & icon.."""
    if device.devclass == "block":
        icon = "drive-removable-media"
    elif device.devclass == "mic":
        icon = "audio-input-microphone"
    elif device.devclass == "usb":
        icon = "generic-usb"
    else:
        icon = "emblem-important"
    dev_icon = create_icon(icon)

    name_label = Gtk.Label(xalign=0)
    name = f"{device.backend_domain}:{device.port_id} - {device.description}"
    if device.attachments:
        dev_list = ", ".join(list(device.attachments))
        name_label.set_markup(f"<b>{name} ({dev_list})</b>")
    else:
        name_label.set_text(name)
    name_label.set_max_width_chars(64)
    name_label.set_ellipsize(Pango.EllipsizeMode.END)

    size_label = Gtk.Label(xalign=1)
    if device.devclass == "block" and "size" in device.data:
        size_label.set_text(size_to_human(int(device.data["size"])))

    hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
    hbox.pack_start(name_label, True, True, 0)
    hbox.pack_start(size_label, False, True, 5)
    hbox.pack_start(dev_icon, False, True, 0)
    return hbox


def device_domain_hbox(vm, attached: bool) -> Gtk.Box:
    hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)

    # hbox.pack_start(label, True, True, 5)

    if attached:
        eject_icon = create_icon("media-eject")
        hbox.pack_start(eject_icon, False, False, 5)
    else:
        add_icon = create_icon("list-add")
        hbox.pack_start(add_icon, False, False, 5)

    name = Gtk.Label(xalign=0)
    if attached:
        name.set_markup(f"<b>{vm.vm_name}</b>")
    else:
        name.set_text(vm.vm_name)

    hbox.pack_start(name, True, True, 5)
    return hbox


def create_icon(name) -> Gtk.Image:
    """Create an icon from string; tries for both the normal and -symbolic
    variants, because some themes only have the symbolic variant. If not
    found, outputs a blank icon."""

    names = [name, f"{name}-symbolic"]
    size = icon_size()
    pixbuf = None
    for icon_name in names:
        try:
            pixbuf = Gtk.IconTheme.get_default().load_icon(
                icon_name, size, Gtk.IconLookupFlags.FORCE_SIZE
            )
            break
        except (TypeError, GLib.Error):
            continue
    if not pixbuf:
        pixbuf = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, size, size)
        pixbuf.fill(0x000)

    return Gtk.Image.new_from_pixbuf(pixbuf)
