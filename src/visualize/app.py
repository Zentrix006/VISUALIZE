"""GTK4 desktop prototype for VISUALIZE."""

from pathlib import Path
import math
import ipaddress
import sys
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, GLib, Gtk, Pango

from .collector import ReadOnlyCollector
from .map_view import MapView
from .compact import CompactWindow


CSS = Path(__file__).with_name("style.css")


def make_label(text, css_class=None, xalign=0):
    label = Gtk.Label(label=text, xalign=xalign)
    label.set_wrap(False)
    if css_class:
        label.add_css_class(css_class)
    return label


class VisualizeWindow(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="VISUALIZE")
        self.set_default_size(1280, 820)
        self.set_hide_on_close(True)
        self.set_size_request(1050, 680)
        self.connections = []
        self.selected = None
        self.snapshot = {"interfaces": {"rx_bytes_s": None, "tx_bytes_s": None}}

        self.install_css()
        self.set_titlebar(self.build_header())
        self.set_child(self.build_layout())
        self.refresh_details()
        self.refresh_connection_list()

    def install_css(self):
        settings = Gtk.Settings.get_default()
        settings.set_property("gtk-theme-name", "Adwaita")
        settings.set_property("gtk-application-prefer-dark-theme", True)
        provider = Gtk.CssProvider()
        provider.load_from_path(str(CSS))
        display = Gdk.Display.get_default()
        Gtk.StyleContext.add_provider_for_display(
            display,
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

    def build_header(self):
        header = Gtk.HeaderBar()
        header.add_css_class("topbar")

        brand = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        mark = make_label("V", "brand-mark")
        mark.set_valign(Gtk.Align.CENTER)
        brand.append(mark)
        wordmark = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        wordmark.append(make_label("VISUALIZE", "brand-name", 0))
        wordmark.append(make_label("NETWORK MAP", "brand-caption", 0))
        brand.append(wordmark)
        header.pack_start(brand)
        header.set_title_widget(Gtk.Label(label=""))

        status = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        status.set_valign(Gtk.Align.CENTER)
        status.append(make_label("●", "status-dot"))
        self.status_text = make_label("STARTING COLLECTOR", "status-text")
        status.append(self.status_text)
        status.append(make_label("·", "status-separator"))
        self.status_chip = make_label("READ ONLY", "demo-chip")
        status.append(self.status_chip)
        header.pack_end(status)
        return header

    def build_layout(self):
        shell = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        shell.add_css_class("app-shell")

        shell.append(self.build_rail())
        shell.append(self.build_sidebar())
        shell.append(self.build_map_column())
        inspector_scroll = Gtk.ScrolledWindow()
        inspector_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        inspector_scroll.set_min_content_width(310)
        inspector_scroll.set_child(self.build_inspector())
        shell.append(inspector_scroll)
        return shell

    def build_rail(self):
        rail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        rail.add_css_class("nav-rail")
        for symbol, tip, active in (
            ("⌘", "System map", True),
            ("◷", "Connection history", False),
            ("⚙", "Settings", False),
        ):
            button = Gtk.Button(label=symbol)
            button.set_tooltip_text(tip)
            button.add_css_class("rail-button")
            if active:
                button.add_css_class("rail-button-active")
            else:
                button.set_sensitive(False)
                button.set_tooltip_text(tip + " — coming later")
            rail.append(button)
        spacer = Gtk.Box()
        spacer.set_vexpand(True)
        rail.append(spacer)
        rail.append(make_label("0.1", "rail-version"))
        return rail

    def build_sidebar(self):
        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        sidebar.set_size_request(236, -1)
        sidebar.add_css_class("sidebar")
        sidebar.set_hexpand(False)

        heading = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        heading.add_css_class("section-heading")
        heading.append(make_label("CONNECTIONS", "section-title", 0))
        self.connection_count = make_label("06", "count-chip")
        heading.append(self.connection_count)
        sidebar.append(heading)
        sidebar.append(make_label("LIVE SOCKETS · ACTIVE NETWORK NAMESPACE", "section-subtitle", 0))

        self.connection_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        self.connection_list.set_margin_top(14)
        list_scroll = Gtk.ScrolledWindow(vexpand=True)
        list_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        list_scroll.set_child(self.connection_list)
        sidebar.append(list_scroll)

        note = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        note.add_css_class("sidebar-note")
        note.set_valign(Gtk.Align.END)
        note.set_vexpand(True)
        note.append(make_label("ABOUT LIVE MONITORING", "note-title", 0))
        copy = make_label("Local, read-only socket inventory. Process, route and location details can be unavailable.", "note-copy")
        copy.set_wrap(True)
        copy.set_max_width_chars(34)
        note.append(copy)
        sidebar.append(note)
        return sidebar

    def build_map_column(self):
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        column.add_css_class("map-column")

        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        toolbar.add_css_class("map-toolbar")
        title_group = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        title_group.append(make_label("SYSTEM MAP", "map-title", 0))
        title_group.append(make_label("Incoming and outgoing connections around your system", "map-subtitle", 0))
        toolbar.append(title_group)
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        toolbar.append(spacer)
        toolbar.append(make_label("●", "legend-dot"))
        toolbar.append(make_label("ACTIVE LINK", "legend-label"))
        column.append(toolbar)

        map_frame = Gtk.Frame()
        map_frame.add_css_class("map-frame")
        self.map_view = MapView(self.connections, self.select_connection)
        map_frame.set_child(self.map_view)
        map_frame.set_hexpand(True)
        map_frame.set_vexpand(True)
        column.append(map_frame)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        footer.add_css_class("map-footer")
        footer.append(make_label("INCOMING + OUTGOING", "footer-label"))
        footer.append(make_label("·", "footer-separator"))
        footer.append(make_label("SELECT A SERVICE TO INSPECT", "footer-label"))
        column.append(footer)
        return column

    def build_inspector(self):
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        panel.set_size_request(310, -1)
        panel.add_css_class("inspector")

        header = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        header.add_css_class("inspector-heading")
        header.append(make_label("SERVICE DETAILS", "section-title", 0))
        header.append(make_label("Selected remote endpoint", "section-subtitle", 0))
        panel.append(header)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        card.add_css_class("service-card")
        self.service_name = make_label("", "service-name", 0)
        self.service_domain = make_label("", "service-domain", 0)
        self.service_state = make_label("", "service-state", 0)
        card.append(self.service_name)
        card.append(self.service_domain)
        card.append(self.service_state)
        panel.append(card)

        location = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        location.add_css_class("detail-section")
        location.append(make_label("LOCATION", "detail-section-title", 0))
        self.location_value = make_label("", "location-value", 0)
        self.provider_value = make_label("", "detail-muted", 0)
        self.location_value.set_wrap(True)
        self.location_value.set_max_width_chars(34)
        self.provider_value.set_wrap(True)
        self.provider_value.set_max_width_chars(34)
        location.append(self.location_value)
        location.append(self.provider_value)
        panel.append(location)

        details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        details.add_css_class("detail-section")
        details.append(make_label("CONNECTION", "detail-section-title", 0))
        self.detail_rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        details.append(self.detail_rows)
        panel.append(details)

        traffic = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
        traffic.add_css_class("detail-section")
        traffic.append(make_label("TRAFFIC", "detail-section-title", 0))
        self.traffic_value = make_label("", "traffic-value", 0)
        traffic.append(self.traffic_value)
        self.traffic_bar = Gtk.ProgressBar()
        self.traffic_bar.set_fraction(0.62)
        self.traffic_bar.add_css_class("traffic-progress")
        traffic.append(self.traffic_bar)
        self.sent_value = make_label("", "detail-muted", 0)
        self.received_value = make_label("", "detail-muted", 0)
        traffic.append(self.sent_value)
        traffic.append(self.received_value)
        panel.append(traffic)

        spacer = Gtk.Box()
        spacer.set_vexpand(True)
        panel.append(spacer)

        self.action_button = Gtk.Button(label="App blocking requires the helper")
        self.action_button.add_css_class("simulate-button")
        self.action_button.set_sensitive(False)
        panel.append(self.action_button)
        panel.append(make_label("Read-only monitor · no network settings are changed", "action-note", 0.5))
        return panel

    def refresh_connection_list(self):
        child = self.connection_list.get_first_child()
        while child:
            next_child = child.get_next_sibling()
            self.connection_list.remove(child)
            child = next_child

        active_count = sum(item.get("active", False) for item in self.connections)
        self.connection_count.set_text(f"{active_count:02}")
        if not self.connections:
            self.connection_list.append(make_label("Waiting for socket data…", "connection-domain", 0))
            return
        for item in self.connections:
            row = Gtk.Button()
            row.add_css_class("connection-row")
            if self.selected and item["id"] == self.selected["id"]:
                row.add_css_class("connection-row-selected")
            row.connect("clicked", lambda _button, conn=item: self.select_connection(conn))

            content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            dot = make_label("●" if item.get("active") else "○", "connection-dot")
            if not item.get("active"):
                dot.add_css_class("connection-dot-muted")
            text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            text.set_hexpand(True)
            text.append(make_label(item["service"], "connection-name", 0))
            text.append(make_label(f"{item['direction']} · {item['domain']}", "connection-domain", 0))
            content.append(dot)
            content.append(text)
            row.set_child(content)
            self.connection_list.append(row)

    def select_connection(self, connection):
        self.selected = connection
        self.map_view.selected_id = connection["id"]
        self.map_view.queue_draw()
        self.refresh_details()
        self.refresh_connection_list()

    def add_detail_row(self, key, value):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row.add_css_class("detail-row")
        row.append(make_label(key, "detail-key", 0))
        value_label = make_label(value, "detail-value", 1)
        value_label.set_max_width_chars(28)
        value_label.set_ellipsize(Pango.EllipsizeMode.END)
        value_label.set_tooltip_text(value)
        value_label.set_hexpand(True)
        row.append(value_label)
        self.detail_rows.append(row)

    def refresh_details(self):
        item = self.selected
        if not item:
            self.service_name.set_text("Waiting for connections")
            self.service_domain.set_text("Live socket inventory will appear here")
            self.service_state.set_text("●  COLLECTING")
            self.location_value.set_text("Unknown")
            self.provider_value.set_text("Local offline enrichment is not configured")
            self.traffic_value.set_text("Unknown rate")
            self.traffic_bar.set_fraction(0)
            self.sent_value.set_text("↑  Unknown sent")
            self.received_value.set_text("↓  Unknown received")
            while self.detail_rows.get_first_child():
                self.detail_rows.remove(self.detail_rows.get_first_child())
            return
        self.service_name.set_text(item["service"])
        self.service_domain.set_text(item["domain"])
        self.service_state.set_text("●  " + item["state"].upper())
        self.service_state.remove_css_class("state-ended")
        if not item.get("active"):
            self.service_state.add_css_class("state-ended")
        self.location_value.set_text(item["location"])
        self.provider_value.set_text(item["provider"])
        self.traffic_value.set_text(item["traffic"])
        self.traffic_bar.set_fraction(min(1.0, (item.get("traffic_bytes_s") or 0) / (10 * 1024 * 1024)))
        self.sent_value.set_text("↑  " + item["sent"] + " sent")
        self.received_value.set_text("↓  " + item["received"] + " received")

        child = self.detail_rows.get_first_child()
        while child:
            next_child = child.get_next_sibling()
            self.detail_rows.remove(child)
            child = next_child
        self.add_detail_row("Direction", item.get("direction", "Outgoing"))
        self.add_detail_row("Application", item["app"])
        self.add_detail_row("Remote address", item["address"])
        self.add_detail_row("Protocol", item["protocol"])
        self.add_detail_row("PID / UID", f"{item.get('pid') or 'Unknown'} / {item.get('uid', 'Unknown')}")
        self.add_detail_row("Executable", item.get("exe", "Unknown"))
        self.add_detail_row("Local endpoint", f"{item['local_ip']}:{item['local_port']}")
        self.add_detail_row("Remote endpoint", f"{item['remote_ip']}:{item['remote_port']}" if item["remote_port"] else "None (bound socket)")
        self.add_detail_row("Latency / route", "Unknown · route tracing not implemented")
        self.action_button.set_label("App blocking requires the helper")
        self.action_button.set_sensitive(False)

    def apply_snapshot(self, snapshot):
        old_id = self.selected["id"] if self.selected else None
        self.snapshot = snapshot
        self.connections = snapshot["connections"]
        self.map_view.connections = self.make_map_nodes(self.connections)
        self.selected = next((item for item in self.connections if item["id"] == old_id), None)
        if self.selected is None and self.connections:
            self.selected = self.connections[0]
        if self.selected:
            self.map_view.selected_id = self.selected["id"]
        self.status_text.set_text("LIVE READ ONLY")
        self.status_chip.set_text("HOST NAMESPACE")
        self.refresh_connection_list()
        self.refresh_details()
        self.map_view.queue_draw()

    @staticmethod
    def make_map_nodes(connections):
        groups = {}
        for item in connections:
            if not item.get("active") or not item.get("has_remote"):
                continue
            try:
                address = ipaddress.ip_address(item["remote_ip"])
            except ValueError:
                continue
            if address.is_loopback or address.is_unspecified:
                continue
            endpoint = (item["direction"], item["protocol"], item["remote_ip"], item["remote_port"])
            groups.setdefault(endpoint, []).append(item)
        nodes = []
        for group in groups.values():
            node = dict(group[0])
            node["socket_count"] = len(group)
            if len(group) > 1:
                node["domain"] = f"{node['domain']}  +{len(group) - 1}"
                node["service"] = f"{node['service']} · {len(group)} sockets"
                apps = {item["app"] for item in group}
                if len(apps) > 1:
                    node["app"] = "Multiple apps"
            nodes.append(node)
        nodes.sort(key=lambda item: (item["direction"] == "Listening", item["domain"], item["remote_port"]))
        for index, node in enumerate(nodes):
            angle = (math.tau * index / max(1, len(nodes))) - math.pi / 2
            node["position"] = (0.5 + 0.42 * math.cos(angle), 0.5 + 0.42 * math.sin(angle))
        return nodes

    def show_collector_error(self, error):
        self.status_text.set_text("COLLECTOR RETRYING")
        self.status_chip.set_text(type(error).__name__.upper())


class VisualizeApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="dev.visualize.NetworkMap")
        self.collector = ReadOnlyCollector()
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="visualize-collector")
        self.collect_future = None
        self.compact_mode = True
        self.next_poll_at = 0.0

    def do_activate(self):
        if not hasattr(self, "full_window"):
            self.full_window = VisualizeWindow(self)
            self.compact_window = CompactWindow(self, self.full_window)
            self.full_window.connect("close-request", self.on_full_close)
            self.tray = subprocess.Popen(
                [sys.executable, "-m", "visualize.tray"], stdout=subprocess.PIPE,
                text=True,
            )
            GLib.io_add_watch(self.tray.stdout, GLib.IO_IN | GLib.IO_HUP, self.tray_command)
            self.connect("shutdown", self.stop_tray)
            GLib.timeout_add(250, self.collector_tick)
        self.compact_window.refresh()
        self.compact_mode = True
        self.compact_window.present()

    def tray_command(self, stream, condition):
        if condition & GLib.IO_HUP:
            return False
        command = stream.readline().strip()
        if command == "quit":
            self.quit()
        elif command == "expand":
            self.compact_mode = False
            self.full_window.present()
        else:
            self.compact_window.refresh()
            self.compact_window.present()
        return True

    def stop_tray(self, _app):
        self.executor.shutdown(wait=False, cancel_futures=True)
        if self.tray.poll() is None:
            self.tray.terminate()

    def on_full_close(self, _window):
        self.compact_mode = True
        self.compact_window.present()
        return True

    def collector_tick(self):
        if self.collect_future is not None and self.collect_future.done():
            try:
                snapshot = self.collect_future.result()
                self.full_window.apply_snapshot(snapshot)
                self.compact_window.refresh()
            except Exception as error:
                self.full_window.show_collector_error(error)
            self.collect_future = None
        now = time.monotonic()
        if self.collect_future is None and now >= self.next_poll_at:
            self.collect_future = self.executor.submit(self.collector.snapshot)
            self.next_poll_at = now + (5.0 if self.compact_mode else 1.0)
        return GLib.SOURCE_CONTINUE


def main():
    app = VisualizeApp()
    app.run(sys.argv)
