"""Domains widget tests using real GTK menus and mock Qubes objects."""

# pylint: disable=protected-access,redefined-outer-name

import pytest

import qui.tray.domains as domains_widget
from qubesadmin.tests.mock_app import MockDispatcher, MockQube, MockQubes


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

    def create(*, running=True, guivm="dom0", gui="1", local_name="dom0"):
        qapp = MockQubes()
        qapp._local_name = local_name
        qapp._qubes["untrusted"] = MockQube(
            name="untrusted",
            qapp=qapp,
            running=running,
            guivm=guivm,
            features={"gui": gui},
        )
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


def test_disconnect_guivm_reset_handler(widget_factory):
    widget = widget_factory()
    widget.emit("shutdown")
    assert not widget.dispatcher.handlers.get("property-reset:guivm")
    # Restore the registrations so fixture cleanup can disconnect them normally.
    widget.register_events()


def test_tint_pixbuf_keeps_shape():
    """tint_pixbuf recolors every pixel and scales but keeps the alpha mask."""
    pixbuf = domains_widget.GdkPixbuf.Pixbuf.new(
        domains_widget.GdkPixbuf.Colorspace.RGB, True, 8, 3, 2
    )
    pixbuf.fill(0x3B82F6FF)
    pixbuf.new_subpixbuf(0, 0, 1, 1).fill(0x3B82F600)
    rgba = domains_widget.Gdk.RGBA()
    rgba.parse("rgba(255, 255, 255, 0.5)")
    tinted = domains_widget.tint_pixbuf(pixbuf, rgba)
    stride = tinted.get_rowstride()
    pixels = tinted.get_pixels()
    for row in range(2):
        for col in range(3):
            pixel = pixels[row * stride + col * 4 : row * stride + col * 4 + 4]
            alpha = 0 if (row, col) == (0, 0) else 128
            assert tuple(pixel) == (255, 255, 255, alpha)


def test_action_icon_recolored_on_hover(widget_factory):
    """Submenu action icons use the text color while hovered, then revert."""
    widget = widget_factory()
    submenu = widget.menu_items[widget.qapp.domains["untrusted"]].get_submenu()
    item = submenu.run_terminal
    original = item.icon_cache.get_icon(item.icon_name)
    assert item.img.get_pixbuf() is original

    item.set_state_flags(domains_widget.Gtk.StateFlags.PRELIGHT, False)
    color = item.get_style_context().get_color(item.get_state_flags())
    hovered = item.img.get_pixbuf()
    assert hovered is item.icon_cache.get_tinted_icon(item.icon_name, color)
    assert tuple(hovered.get_pixels()[:3]) == tuple(
        round(c * 255) for c in (color.red, color.green, color.blue)
    )

    item.unset_state_flags(domains_widget.Gtk.StateFlags.PRELIGHT)
    assert item.img.get_pixbuf() is original
