"""Minimal StatusNotifierItem bridge for Xfce's Status Tray plugin."""

import signal
import sys
from pathlib import Path

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib


OBJECT_PATH = "/StatusNotifierItem"
WATCHER = "org.kde.StatusNotifierWatcher"
INTERFACE = "org.kde.StatusNotifierItem"
ICON_NAME = (
    "visualize"
    if Path(sys.prefix, "share/icons/hicolor/scalable/apps/visualize.svg").is_file()
    else "network-transmit-receive"
)
INTROSPECTION = """
<node>
  <interface name="org.kde.StatusNotifierItem">
    <method name="Activate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
    <method name="SecondaryActivate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
    <method name="ContextMenu"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
    <method name="Scroll"><arg type="i" direction="in"/><arg type="s" direction="in"/></method>
    <signal name="NewStatus"><arg type="s"/></signal>
    <property name="Category" type="s" access="read"/>
    <property name="Id" type="s" access="read"/>
    <property name="Title" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="WindowId" type="u" access="read"/>
    <property name="IconName" type="s" access="read"/>
    <property name="IconPixmap" type="a(iiay)" access="read"/>
    <property name="OverlayIconName" type="s" access="read"/>
    <property name="OverlayIconPixmap" type="a(iiay)" access="read"/>
    <property name="AttentionIconName" type="s" access="read"/>
    <property name="AttentionIconPixmap" type="a(iiay)" access="read"/>
    <property name="AttentionMovieName" type="s" access="read"/>
    <property name="ToolTip" type="(sa(iiay)ss)" access="read"/>
    <property name="ItemIsMenu" type="b" access="read"/>
    <property name="Menu" type="o" access="read"/>
  </interface>
</node>
"""


def emit(command):
    print(command, flush=True)


def main():
    connection = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    node = Gio.DBusNodeInfo.new_for_xml(INTROSPECTION)

    def method_call(_connection, _sender, _path, _interface, method, _parameters, invocation):
        if method == "SecondaryActivate":
            emit("expand")
        elif method in {"Activate", "ContextMenu"}:
            emit("open")
        invocation.return_value(GLib.Variant("()", ()))

    def get_property(_connection, _sender, _path, _interface, name):
        values = {
            "Category": GLib.Variant("s", "SystemServices"),
            "Id": GLib.Variant("s", "visualize-network-investigator"),
            "Title": GLib.Variant("s", "VISUALIZE"),
            "Status": GLib.Variant("s", "Active"),
            "WindowId": GLib.Variant("u", 0),
            "IconName": GLib.Variant("s", ICON_NAME),
            "IconPixmap": GLib.Variant("a(iiay)", []),
            "OverlayIconName": GLib.Variant("s", ""),
            "OverlayIconPixmap": GLib.Variant("a(iiay)", []),
            "AttentionIconName": GLib.Variant("s", ""),
            "AttentionIconPixmap": GLib.Variant("a(iiay)", []),
            "AttentionMovieName": GLib.Variant("s", ""),
            "ToolTip": GLib.Variant("(sa(iiay)ss)", (
                ICON_NAME, [], "VISUALIZE", "Inspect live network connections"
            )),
            "ItemIsMenu": GLib.Variant("b", False),
            "Menu": GLib.Variant("o", "/"),
        }
        return values[name]

    connection.register_object(OBJECT_PATH, node.interfaces[0], method_call, get_property, None)
    registered = False

    def watcher_appeared(bus, _name, _owner):
        nonlocal registered
        if registered:
            return
        registered = True
        try:
            bus.call_sync(
                WATCHER,
                "/StatusNotifierWatcher",
                WATCHER,
                "RegisterStatusNotifierItem",
                GLib.Variant("(s)", (OBJECT_PATH,)),
                None,
                Gio.DBusCallFlags.NONE,
                2000,
                None,
            )
        except GLib.Error as error:
            registered = False
            print(f"VISUALIZE tray registration failed: {error.message}", file=sys.stderr, flush=True)

    def watcher_vanished(_bus, _name):
        nonlocal registered
        registered = False

    Gio.bus_watch_name_on_connection(
        connection,
        WATCHER,
        Gio.BusNameWatcherFlags.NONE,
        watcher_appeared,
        watcher_vanished,
    )
    loop = GLib.MainLoop()
    signal.signal(signal.SIGTERM, lambda *_: loop.quit())
    loop.run()


if __name__ == "__main__":
    main()
