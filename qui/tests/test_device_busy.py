# coding=utf-8
#
# The Qubes OS Project, http://www.qubes-os.org
#
# Copyright (C) 2026  Piotr Bartman-Szwarc <prbartman@invisiblethingslab.com>
#
# This program is free software; you can redistribute it and/or
# modify it under the terms of the GNU General Public License
# as published by the Free Software Foundation; either version 2
# of the License, or (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program; if not, write to the Free Software
# Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301,
# USA.

# pylint: disable=redefined-outer-name,protected-access

import asyncio
from unittest import mock

import pytest

import qubesadmin.exc

from qui.devices import actionable_widgets, backend
from qui.devices.device_widget import DevicesTray


def make_qube(name):
    qube = mock.MagicMock()
    qube.name = name
    qube.__str__.return_value = name
    qube.klass = "AppVM"
    qube.devices_denied = ""
    qube.icon = "appvm-red"
    return qube


def make_dev_info(busy=None, attachment=None, port="sys-usb:sda"):
    info = mock.Mock()
    info.port = port
    info.port_id = port.split(":")[1]
    info.devclass = "block"
    info.device_id = "*"
    info.description = "Test disk"
    info.data = {}
    info.interfaces = []
    info.parent_device = None
    info.attachment = attachment
    info.backend_domain = make_qube("sys-usb")
    if busy is not None:
        info.busy = busy
    else:
        del info.busy
    return info


def run(coro):
    # asyncio.run() would leave later tests without a current event loop
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


@pytest.fixture
def device():
    return backend.Device(make_dev_info(), mock.Mock())


def collection(dev):
    return dev._backend_domain.vm_object.devices["block"]


def test_busy_from_device_info():
    assert backend.Device(make_dev_info(busy=True), mock.Mock()).busy
    assert not backend.Device(make_dev_info(busy=False), mock.Mock()).busy
    # old client without the busy state
    assert not backend.Device(make_dev_info(), mock.Mock()).busy


def test_refresh_busy(device):
    device.refresh_busy(make_dev_info(busy=True))
    assert device.busy
    device.refresh_busy(make_dev_info())
    assert not device.busy


def test_get_frontend(device):
    holder = make_qube("work")
    collection(device).get_exposed_devices.return_value = [
        make_dev_info(port="sys-usb:sdb", attachment=make_qube("other")),
        make_dev_info(attachment=holder),
    ]
    assert device._get_frontend() == backend.VM(holder)


def test_get_frontend_free_or_gone(device):
    collection(device).get_exposed_devices.return_value = [make_dev_info()]
    assert device._get_frontend() is None
    collection(device).get_exposed_devices.return_value = []
    assert device._get_frontend() is None
    collection(device).get_exposed_devices.side_effect = qubesadmin.exc.QubesException(
        "fail"
    )
    assert device._get_frontend() is None


def test_get_frontend_without_backend(device):
    device._backend_domain = None
    assert device._get_frontend() is None
    assert device._exclusive()


@pytest.fixture
def moving(device):
    with mock.patch.object(device, "_get_frontend") as front, mock.patch.object(
        device, "detach_from_vm", return_value=True
    ) as detach, mock.patch.object(device, "attach_to_vm") as attach:
        yield device, front, detach, attach


def test_move_detaches_first(moving):
    device, front, detach, attach = moving
    holder, target = backend.VM(make_qube("work")), backend.VM(make_qube("dev"))
    front.return_value = holder
    collection(device).exclusive = True
    manager = mock.Mock()
    manager.attach_mock(detach, "detach")
    manager.attach_mock(attach, "attach")

    device.move_to_vm(target)

    assert manager.mock_calls == [mock.call.detach(holder), mock.call.attach(target)]


def test_move_stops_when_detach_fails(moving):
    device, front, detach, attach = moving
    front.return_value = backend.VM(make_qube("work"))
    collection(device).exclusive = True
    detach.return_value = False

    device.move_to_vm(backend.VM(make_qube("dev")))

    attach.assert_not_called()


def test_move_shared_class_only_attaches(moving):
    device, front, detach, attach = moving
    front.return_value = backend.VM(make_qube("work"))
    collection(device).exclusive = False
    target = backend.VM(make_qube("dev"))

    device.move_to_vm(target)

    detach.assert_not_called()
    attach.assert_called_once_with(target)


def test_move_to_the_same_vm_only_attaches(moving):
    device, front, detach, attach = moving
    target = backend.VM(make_qube("work"))
    front.return_value = target
    collection(device).exclusive = True

    device.move_to_vm(target)

    detach.assert_not_called()
    # already attach to be handled
    attach.assert_called_once_with(target)


@pytest.mark.parametrize(
    "widget_class",
    [actionable_widgets.AttachWidget, actionable_widgets.AttachDisposableWidget],
)
@pytest.mark.parametrize("busy", [True, False])
def test_attach_widget_busy(widget_class, busy):
    vm = backend.VM(make_qube("work"))
    device = mock.Mock(busy=busy)
    device.is_valid_for_vm.return_value = True

    widget = widget_class(vm, device)

    assert widget.actionable is not busy
    assert ("in use" in widget.backend_label.get_text()) is busy


def test_device_list_changed_refreshes_once():
    tray = mock.Mock()
    tray.list_update_queue = set()
    vm = mock.Mock()
    info = make_dev_info(busy=True)
    vm.devices = {"block": mock.Mock()}
    vm.devices["block"].get_exposed_devices.return_value = [info]
    known = mock.Mock()
    tray.devices = {backend.Device.id_from_device(info): known}

    async def changes():
        with mock.patch("asyncio.sleep", mock.AsyncMock()):
            DevicesTray.device_list_changed(tray, vm, "device-list-change:block")
            # a second event is coalesced
            DevicesTray.device_list_changed(tray, vm, "device-list-change:block")
            assert tray.list_update_queue == {(vm, "block")}
            await DevicesTray.update_listed(tray, vm, "block")

    with mock.patch(
        "asyncio.create_task", side_effect=lambda coro: coro.close()
    ) as create_task:
        run(changes())

    assert create_task.call_count == 1
    assert not tray.list_update_queue
    known.update_description.assert_called_once_with(info)
    known.refresh_busy.assert_called_once_with(info)
