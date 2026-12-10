"""Domains widget tests using real GTK menus and mock Qubes objects."""

# pylint: disable=protected-access,redefined-outer-name

import pytest

from qubesadmin import exc
from qubesadmin.tests.mock_app import MockDispatcher, MockQube, MockQubes
import qui.tray.domains as domains_widget


@pytest.fixture
def widget_factory(monkeypatch):
    """Build menus without registering a desktop application or sending notices."""
    monkeypatch.setattr(domains_widget.DomainTray, "register", lambda self: True)
    monkeypatch.setattr(
        domains_widget.DomainTray, "send_notification", lambda *_args: None
    )
    monkeypatch.setattr(
        domains_widget.DomainTray, "withdraw_notification", lambda *_args: None
    )
    monkeypatch.setattr(domains_widget.GLib, "timeout_add_seconds", lambda *_args: 0)
    monkeypatch.setattr(
        domains_widget.qui.decorators.DomainDecorator,
        "icon",
        lambda self: domains_widget.Gtk.Image(),
    )
    widgets = []

    def create(*, running=True, guivm="dom0", gui="1", local_name="dom0", halted=()):
        qapp = MockQubes()
        qapp._local_name = local_name
        qapp._qubes["untrusted"] = MockQube(
            name="untrusted",
            qapp=qapp,
            running=running,
            guivm=guivm,
            features={"gui": gui},
        )
        for name in halted:
            qapp._qubes[name] = MockQube(name=name, qapp=qapp, usage=0.25)
        for mock_vm in qapp._qubes.values():
            mock_vm.features["expert-mode"] = None
            mock_vm.features.setdefault("gui", None)
        qapp.update_vm_calls()
        dispatcher = MockDispatcher(qapp)
        stats_dispatcher = MockDispatcher(qapp, api_method="admin.vm.Stats")
        widget = domains_widget.DomainTray(
            "org.qubes.ui.tray.Domains.test", qapp, dispatcher, stats_dispatcher
        )
        widgets.append(widget)
        widget.widget_icon.set_visible(False)
        widget.initialize_menu()
        return widget

    yield create

    for widget in widgets:
        widget._disconnect_signals(None)
        widget.fullscreen_window_hack.clear_widget()
        widget.tray_menu.destroy()


def assert_actions(widget, visible, debug_visible):
    """Check the displayed actions, including after recursive menu display."""
    item = widget.menu_items[widget.qapp.domains["untrusted"]]
    assert item.get_visible()
    submenu = item.get_submenu()
    assert isinstance(submenu, domains_widget.StartedMenu)
    for _ in range(2):
        for action in (submenu.open_file_manager, submenu.run_terminal):
            assert action.get_visible() is visible
            if visible:
                assert action.get_child().get_visible()
                assert action.label.get_visible()
        assert submenu.debug_console.get_visible() is debug_visible
        widget.tray_menu.show_all()


@pytest.mark.parametrize("running", [True, False], ids=["widget-start", "vm-start"])
@pytest.mark.parametrize(
    "guivm,gui,visible,debug_visible",
    [
        ("dom0", "1", True, False),
        ("dom0", "", False, True),
        ("", "1", False, True),
        ("dom0", None, True, True),
    ],
    ids=["graphical", "gui-disabled", "no-guivm", "gui-unset"],
)
def test_gui_actions_on_start(
    widget_factory, running, guivm, gui, visible, debug_visible, caplog
):
    widget = widget_factory(running=running, guivm=guivm, gui=gui)
    if not running:
        vm = widget.qapp.domains["untrusted"]
        assert not widget.menu_items[vm].get_visible()
        widget.dispatcher.handle("untrusted", "domain-pre-start")
        widget.qapp._qubes["untrusted"].running = True
        widget.qapp.update_vm_calls()
        widget.dispatcher.handle("untrusted", "domain-start")
    assert_actions(widget, visible, debug_visible)
    assert not caplog.records


@pytest.mark.parametrize("event", ["property-set:guivm", "property-reset:guivm"])
def test_gui_actions_on_guivm_change(widget_factory, event, caplog):
    widget = widget_factory()
    assert_actions(widget, True, False)
    mock_vm = widget.qapp._qubes["untrusted"]
    for guivm, visible in [("", False), ("dom0", True)]:
        if event == "property-reset:guivm":
            mock_vm.set_property_default("guivm", guivm)
        else:
            mock_vm.guivm = guivm
        mock_vm.update_calls()
        widget.dispatcher.handle("untrusted", event, name="guivm")
        assert_actions(widget, visible, not visible)
    assert not caplog.records


def test_gui_actions_on_feature_change(widget_factory, caplog):
    widget = widget_factory()
    assert_actions(widget, True, False)
    for gui, event, visible, debug_visible in [
        ("", "domain-feature-set:gui", False, True),
        ("1", "domain-feature-set:gui", True, False),
        ("", "domain-feature-set:gui", False, True),
        (None, "domain-feature-delete:gui", True, True),
    ]:
        widget.qapp._qubes["untrusted"].features["gui"] = gui
        widget.qapp.update_vm_calls()
        if gui is not None:
            widget.dispatcher.handle("untrusted", event, feature="gui", value=gui)
        else:
            widget.dispatcher.handle("untrusted", event, feature="gui")
        assert_actions(widget, visible, debug_visible)
    assert not caplog.records


@pytest.mark.parametrize(
    "event,kwargs",
    [
        ("property-set:debug", {"name": "debug"}),
        ("property-set:guivm", {"name": "guivm"}),
        ("domain-feature-set:gui", {"feature": "gui", "value": "1"}),
    ],
)
def test_change_of_qube_without_row(widget_factory, event, kwargs, caplog):
    widget = widget_factory()
    widget.qapp._qubes["remote"] = MockQube(
        name="remote", qapp=widget.qapp, klass="RemoteVM"
    )
    widget.qapp.update_vm_calls()
    widget.dispatcher.handle("remote", event, **kwargs)
    assert "remote" not in [str(vm) for vm in widget.menu_items]
    assert_actions(widget, True, False)
    assert not caplog.records


def test_local_gui_domain_like_dom0(widget_factory, monkeypatch):
    widget = widget_factory(local_name="untrusted")
    item = widget.menu_items[widget.qapp.domains["untrusted"]]
    assert item.get_submenu() is None
    unpaused = []
    monkeypatch.setattr(
        domains_widget.qubesadmin.vm.QubesVM,
        "unpause",
        lambda vm: unpaused.append(vm.name),
    )
    widget.do_unpause_all(None)
    assert unpaused
    assert "untrusted" not in unpaused


WORK_TOOLTIP = (
    "<b>work</b>"
    "\nTemplate: <b>fedora-36</b>"
    "\nNetworking: <b>sys-firewall</b>"
    "\nPrivate storage: <b>0.75GB/1.00GB (75.0%)</b>"
)


def start_qube(widget, name):
    """Start a qube that was halted at widget start, return its row's label."""
    widget.dispatcher.handle(name, "domain-pre-start")
    widget.qapp._qubes[name].running = True
    widget.qapp.update_vm_calls()
    widget.dispatcher.handle(name, "domain-start")
    return widget.menu_items[widget.qapp.domains[name]].name.label


def query_tooltip(label):
    return label.emit("query-tooltip", 0, 0, False, domains_widget.Gtk.Tooltip())


def test_storage_read_on_first_tooltip_query(widget_factory):
    halted = ["personal", "work"]
    widget = widget_factory(halted=halted)
    assert not [
        call
        for call in widget.qapp.actual_calls
        if call[0] in halted and call[1].startswith("admin.vm.volume.")
    ]

    label = start_qube(widget, "work")
    # Gtk emits query-tooltip only if this is set
    assert label.get_has_tooltip()
    # called only if the widget's handler returns False (Gtk then shows the markup)
    left_to_gtk = []
    label.connect("query-tooltip", lambda *_args: left_to_gtk.append(True))
    widget.qapp.actual_calls.clear()
    assert query_tooltip(label)
    assert left_to_gtk
    assert label.get_tooltip_markup() == WORK_TOOLTIP
    assert {call[1] for call in widget.qapp.actual_calls} == {
        "admin.vm.volume.List",
        "admin.vm.volume.Info",
    }
    # kept: the next query reads nothing
    widget.qapp.actual_calls.clear()
    assert query_tooltip(label)
    assert not widget.qapp.actual_calls


def test_storage_of_empty_qube_not_read_again(widget_factory):
    # "untrusted" runs at widget start, so it was read then: 0 bytes
    widget = widget_factory()
    assert widget.qapp.domains["untrusted"].get_disk_utilization() == 0
    label = widget.menu_items[widget.qapp.domains["untrusted"]].name.label
    mock_vm = widget.qapp._qubes["untrusted"]
    mock_vm.netvm = "sys-net"
    mock_vm.update_calls()
    widget.qapp.actual_calls.clear()
    widget.dispatcher.handle(
        "untrusted", "property-set:netvm", name="netvm", newvalue="sys-net"
    )
    assert query_tooltip(label)
    # the tooltip follows the change without reading the disk usage again
    assert "Networking: <b>sys-net</b>" in label.get_tooltip_markup()
    assert not [
        call
        for call in widget.qapp.actual_calls
        if call[1].startswith("admin.vm.volume.")
    ]


def test_storage_tooltip_while_qubesd_is_down(widget_factory, caplog, capfd):
    widget = widget_factory(halted=["work"])
    label = start_qube(widget, "work")
    answering = widget.qapp.qubesd_call
    calls = []

    def stops_answering(*args, **kwargs):
        # qubesd stops after the disk usage, before the private volume size
        calls.append(args)
        if len(calls) > 5:
            raise exc.QubesDaemonCommunicationError("Failed to connect to qubesd")
        return answering(*args, **kwargs)

    widget.qapp.qubesd_call = stops_answering
    for _ in range(3):
        assert not query_tooltip(label)
    # no tooltip rather than half-read numbers, one log line, no traceback
    assert label.get_tooltip_markup() is None
    assert [record.getMessage() for record in caplog.records] == [
        "Cannot read the disk usage of work: Failed to connect to qubesd"
    ]
    assert "Traceback" not in capfd.readouterr().err

    # qubesd is back: the next query shows the right tooltip
    del widget.qapp.qubesd_call
    assert query_tooltip(label)
    assert label.get_tooltip_markup() == WORK_TOOLTIP


def test_disconnect_guivm_reset_handler(widget_factory):
    widget = widget_factory()
    widget.emit("shutdown")
    assert not widget.dispatcher.handlers.get("property-reset:guivm")
    # Restore the registrations so fixture cleanup can disconnect them normally.
    widget.register_events()
