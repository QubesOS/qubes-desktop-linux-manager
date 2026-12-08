"""Disk space widget tests using mock Qubes objects."""

# pylint: disable=protected-access,redefined-outer-name

import pytest

import qui.tray.disk_space as disk_space_widget
from qubesadmin import exc
from qubesadmin.tests.mock_app import MockDispatcher, MockQube, MockQubes

LIST_CALL = ("dom0", "admin.vm.List", None, None)


def add_pool_info_calls(qapp):
    for call in list(qapp.expected_calls):
        if call[1] == "admin.pool.UsageDetails":
            qapp.expected_calls[("dom0", "admin.pool.Info", call[2], None)] = (
                b"0\x00driver=lvm_thin\n"
            )


@pytest.fixture
def widget_factory(monkeypatch):
    """Build the widget without registering a desktop application, sending
    notifications or starting the refresh timer."""
    monkeypatch.setattr(disk_space_widget.DiskSpace, "register", lambda self: True)
    notifications = []
    monkeypatch.setattr(
        disk_space_widget.DiskSpace,
        "send_notification",
        lambda _self, _id, notification: notifications.append(notification),
    )
    monkeypatch.setattr(
        disk_space_widget.GObject, "timeout_add_seconds", lambda *_args: 0
    )

    def create(qapp):
        add_pool_info_calls(qapp)
        widget = disk_space_widget.DiskSpace(qapp, MockDispatcher(qapp))
        widget.notifications = notifications
        return widget

    return create


def test_qube_created_later_is_checked(widget_factory):
    qapp = MockQubes()
    widget_start_list = qapp.expected_calls[LIST_CALL]
    MockQube(
        name="new-qube",
        qapp=qapp,
        running=True,
        usage=0.95,
        features={"disk-space-not-notify": None},
    )
    # qubesd lists the new qube only after the widget started
    new_list = qapp.expected_calls[LIST_CALL]
    qapp.expected_calls[LIST_CALL] = widget_start_list
    widget = widget_factory(qapp)
    assert not widget.vms_warned

    qapp.expected_calls[LIST_CALL] = new_list
    widget.dispatcher.handle(None, "domain-add", vm="new-qube")
    widget.refresh_icon()

    assert [vm.name for vm in widget.vms_warned] == ["new-qube"]
    assert "new-qube" in widget.icon.get_tooltip_markup()
    assert len(widget.notifications) == 1


@pytest.mark.usefixtures("widget_factory")
def test_main(monkeypatch):
    qapp = MockQubes()
    add_pool_info_calls(qapp)
    listened = []

    async def listen_for_events(dispatcher):
        listened.append(dispatcher)

    monkeypatch.setattr(disk_space_widget, "Qubes", lambda: qapp)
    monkeypatch.setattr(
        disk_space_widget.qubesadmin.events.EventsDispatcher,
        "listen_for_events",
        listen_for_events,
    )

    assert disk_space_widget.main() == 0
    # the widget checks the qubes of the app whose events it listens to
    assert [dispatcher.app for dispatcher in listened] == [qapp]
    assert ("dom0", "admin.pool.UsageDetails", "vm-pool", None) in qapp.actual_calls


def test_refresh_survives_qubesd_error(widget_factory, caplog):
    qapp = MockQubes()

    def qubesd_down(*_args, **_kwargs):
        raise exc.QubesDaemonCommunicationError("Failed to connect to qubesd service")

    def logged_errors():
        errors = [record.exc_info[0] for record in caplog.records if record.exc_info]
        caplog.clear()
        return errors

    # qubesd does not answer yet when the widget starts
    qapp.qubesd_call = qubesd_down
    widget = widget_factory(qapp)
    assert logged_errors() == [exc.QubesDaemonCommunicationError]
    assert widget.icon.get_icon_name() == "qui-disk-space"
    assert widget.icon.get_tooltip_markup() is not None

    # GLib removes the timer if the callback raises or does not return True
    assert widget.refresh_icon() is True
    assert logged_errors() == [exc.QubesDaemonCommunicationError]

    # qubesd is back and the pool is almost full
    del qapp.qubesd_call
    qapp.expected_calls[("dom0", "admin.pool.UsageDetails", "vm-pool", None)] = (
        b"0\x00data_size=100\ndata_usage=97\n"
    )
    assert widget.refresh_icon() is True
    assert widget.pool_warned
    assert widget.icon.get_icon_name() == "qui-disk-space-warn"
