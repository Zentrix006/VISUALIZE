"""GTK4 desktop prototype for VISUALIZE."""

from pathlib import Path
import math
import ipaddress
import json
import socket
import sys
import subprocess
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, Gio, GLib, GObject, Gtk, Pango

from .collector import ReadOnlyCollector
from .map_view import MapView
from .compact import CompactWindow


CSS = Path(__file__).with_name("style.css")
CAPABILITY_NAMES = (
    "CAP_CHOWN", "CAP_DAC_OVERRIDE", "CAP_DAC_READ_SEARCH", "CAP_FOWNER", "CAP_FSETID",
    "CAP_KILL", "CAP_SETGID", "CAP_SETUID", "CAP_SETPCAP", "CAP_LINUX_IMMUTABLE",
    "CAP_NET_BIND_SERVICE", "CAP_NET_BROADCAST", "CAP_NET_ADMIN", "CAP_NET_RAW", "CAP_IPC_LOCK",
    "CAP_IPC_OWNER", "CAP_SYS_MODULE", "CAP_SYS_RAWIO", "CAP_SYS_CHROOT", "CAP_SYS_PTRACE",
    "CAP_SYS_PACCT", "CAP_SYS_ADMIN", "CAP_SYS_BOOT", "CAP_SYS_NICE", "CAP_SYS_RESOURCE",
    "CAP_SYS_TIME", "CAP_SYS_TTY_CONFIG", "CAP_MKNOD", "CAP_LEASE", "CAP_AUDIT_WRITE",
    "CAP_AUDIT_CONTROL", "CAP_SETFCAP", "CAP_MAC_OVERRIDE", "CAP_MAC_ADMIN", "CAP_SYSLOG",
    "CAP_WAKE_ALARM", "CAP_BLOCK_SUSPEND", "CAP_AUDIT_READ", "CAP_PERFMON", "CAP_BPF",
    "CAP_CHECKPOINT_RESTORE",
)


class SocketRecord(GObject.Object):
    """GObject wrapper used by the virtualized GtkColumnView model."""

    __gtype_name__ = "VisualizeSocketRecord"

    def __init__(self, record):
        super().__init__()
        self.record = record


def make_label(text, css_class=None, xalign=0):
    label = Gtk.Label(label=text, xalign=xalign)
    label.set_wrap(False)
    if css_class:
        label.add_css_class(css_class)
    return label


class RateSparkline(Gtk.DrawingArea):
    def __init__(self):
        super().__init__()
        self.values = []
        self.set_content_height(32)
        self.set_hexpand(True)
        self.set_draw_func(self.draw)

    def set_values(self, values):
        self.values = [max(0.0, float(value)) for value in values if value is not None]
        self.queue_draw()

    def draw(self, _area, cr, width, height):
        if len(self.values) < 2:
            return
        maximum = max(self.values) or 1.0
        cr.set_source_rgba(0.28, 0.78, 0.94, 0.9)
        cr.set_line_width(1.5)
        for index, value in enumerate(self.values):
            x = width * index / (len(self.values) - 1)
            y = height - (height - 3) * value / maximum
            if index == 0:
                cr.move_to(x, y)
            else:
                cr.line_to(x, y)
        cr.stroke()


class VisualizeWindow(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="VISUALIZE")
        self.set_default_size(1280, 900)
        self.set_hide_on_close(True)
        self.set_size_request(1050, 680)
        self.connections = []
        self.connections_by_id = {}
        self.selected = None
        self.updating_list = False
        self.rate_history = {}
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

        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_placeholder_text("Search app, IP, port…")
        self.search_entry.set_width_chars(22)
        self.search_entry.connect("search-changed", self.on_global_search)

        self.evidence_toggle = Gtk.ToggleButton(label="Evidence only")
        self.evidence_toggle.add_css_class("header-filter")
        self.evidence_toggle.connect("toggled", self.on_filter_changed)

        menu_button = Gtk.MenuButton(label="⋯")
        menu_button.set_tooltip_text("Investigation tools")
        menu_button.set_popover(self.build_tools_popover())
        header.pack_end(menu_button)

        self.activity_button = Gtk.MenuButton(label="Activity")
        self.activity_button.set_popover(self.build_activity_popover())
        header.pack_end(self.activity_button)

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

    def build_activity_popover(self):
        popover = Gtk.Popover()
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        content.set_margin_top(16)
        content.set_margin_bottom(16)
        content.set_margin_start(16)
        content.set_margin_end(16)
        content.append(make_label("NETWORK ACTIVITY", "section-title", 0))
        self.popover_counts = make_label("OUT 00  ·  IN 00  ·  LISTEN 00", "compact-counts", 0)
        content.append(self.popover_counts)
        self.popover_rates = make_label("Interface RX —  ·  TX —", "detail-muted", 0)
        content.append(self.popover_rates)
        self.popover_helper = make_label("Read-only · Helper inactive", "detail-muted", 0)
        content.append(self.popover_helper)
        open_button = Gtk.Button(label="Open Investigator")
        open_button.add_css_class("expand-button")
        open_button.connect("clicked", self.open_investigator)
        content.append(open_button)
        popover.set_child(content)
        return popover

    def build_tools_popover(self):
        popover = Gtk.Popover()
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for edge in ("top", "bottom", "start", "end"):
            getattr(content, "set_margin_" + edge)(14)
        content.append(make_label("INVESTIGATION TOOLS", "section-title", 0))
        content.append(make_label("Refresh · expanded 1 s / compact 5 s", "detail-muted", 0))
        content.append(make_label("Local MMDB · not configured", "detail-muted", 0))
        export = Gtk.Button(label="Save audit snapshot…")
        export.connect("clicked", self.export_snapshot)
        content.append(export)
        popover.set_child(content)
        return popover

    def open_investigator(self, _button):
        self.activity_button.popdown()
        self.get_application().compact_mode = False
        self.present()

    def show_activity_popover(self):
        self.present()
        self.activity_button.set_active(True)
        self.activity_button.get_popover().popup()

    def build_layout(self):
        shell = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        shell.add_css_class("app-shell")
        shell.append(self.build_rail())

        workspace = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        workspace.set_wide_handle(True)
        left_center = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL)
        left_center.set_wide_handle(True)
        left_center.set_start_child(self.build_connection_table())
        lower = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        lower.set_wide_handle(True)
        lower.set_start_child(self.build_map_column())
        lower.set_end_child(self.build_hop_chain())
        lower.set_position(660)
        left_center.set_end_child(lower)
        left_center.set_position(400)
        workspace.set_start_child(left_center)
        inspector_scroll = Gtk.ScrolledWindow()
        inspector_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        inspector_scroll.set_min_content_width(325)
        inspector_scroll.set_child(self.build_inspector())
        workspace.set_end_child(inspector_scroll)
        workspace.set_shrink_end_child(False)
        workspace.set_position(880)
        workspace.set_hexpand(True)
        workspace.set_vexpand(True)
        shell.append(workspace)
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

    def build_connection_table(self):
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        panel.add_css_class("table-panel")
        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        toolbar.add_css_class("table-toolbar")
        title = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        title.append(make_label("LIVE CONNECTIONS", "map-title", 0))
        title.append(make_label("TCP + UDP · ACTIVE NETWORK NAMESPACE", "section-subtitle", 0))
        toolbar.append(title)
        spacer = Gtk.Box(hexpand=True)
        toolbar.append(spacer)
        self.connection_count = make_label("00 / 00", "count-chip")
        self.connection_count.set_valign(Gtk.Align.CENTER)
        toolbar.append(self.connection_count)
        panel.append(toolbar)

        filters = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        filters.add_css_class("connection-filters")
        self.search_entry.set_hexpand(True)
        filters.append(self.search_entry)
        filters.append(self.evidence_toggle)
        panel.append(filters)

        self.socket_store = Gio.ListStore.new(SocketRecord)
        self.socket_filter = Gtk.CustomFilter.new(self.filter_socket)
        self.filtered_sockets = Gtk.FilterListModel.new(self.socket_store, self.socket_filter)
        self.socket_sort = Gtk.SortListModel.new(self.filtered_sockets, None)
        self.socket_selection = Gtk.SingleSelection.new(self.socket_sort)
        self.socket_selection.set_autoselect(False)
        self.socket_selection.set_can_unselect(True)
        self.socket_selection.connect("notify::selected-item", self.on_socket_selection)
        self.socket_table = Gtk.ColumnView.new(self.socket_selection)
        self.socket_table.add_css_class("socket-table")
        self.socket_table.set_show_row_separators(True)
        self.socket_table.set_show_column_separators(False)
        self.add_socket_column("DIRECTION / STATE", self.format_direction_state, 130, "direction")
        self.add_socket_column("PROTOCOL", self.format_protocol, 80, "protocol")
        self.add_socket_column("APPLICATION / PID", self.format_process, 145, "app")
        self.add_socket_column("REMOTE ENDPOINT", self.format_remote, 180, "remote")
        self.add_socket_column("RX / TX RATE", self.format_rate, 145, "rate")
        self.add_socket_column("LOCAL ENDPOINT", self.format_local, 190, "local")
        self.add_socket_column("FIRST / LAST SEEN", self.format_seen, 190, "seen")
        self.socket_sort.set_sorter(self.socket_table.get_sorter())
        table_scroll = Gtk.ScrolledWindow(vexpand=True)
        table_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        table_scroll.set_child(self.socket_table)
        panel.append(table_scroll)
        return panel

    def add_socket_column(self, title, formatter, width, sort_field):
        factory = Gtk.SignalListItemFactory.new()
        if sort_field == "direction":
            factory.connect("setup", self.setup_direction_cell)
            factory.connect("bind", self.bind_direction_cell)
        else:
            factory.connect("setup", self.setup_column_cell)
            factory.connect("bind", self.bind_column_cell, formatter)
        column = Gtk.ColumnViewColumn.new(title, factory)
        column.set_fixed_width(width)
        column.set_resizable(True)
        column.set_sorter(Gtk.CustomSorter.new(self.make_comparator(sort_field)))
        self.socket_table.append_column(column)

    def setup_direction_cell(self, _factory, list_item):
        cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        cell.set_margin_start(8)
        cell.set_margin_end(8)
        cell.set_valign(Gtk.Align.CENTER)
        direction = make_label("", "direction-badge", 0)
        state = make_label("", "socket-state-label", 0)
        cell.append(direction)
        cell.append(state)
        list_item.set_child(cell)

    def bind_direction_cell(self, _factory, list_item):
        item = list_item.get_item().record
        labels = list_item.get_child()
        direction_label = labels.get_first_child()
        state_label = direction_label.get_next_sibling()
        direction = {"Outgoing": "OUTGOING", "Incoming": "INCOMING", "Listening": "LISTENING", "Local": "LOCAL"}.get(item["direction"], "UNKNOWN")
        direction_label.set_text(direction)
        state_label.set_text(item["state"])
        state_label.set_tooltip_text(item["state"])
        tooltip = f"{direction} · {item['state']}"
        labels.set_tooltip_text(tooltip)

    def setup_column_cell(self, _factory, list_item):
        cell = make_label("", "table-cell", 0)
        cell.set_ellipsize(Pango.EllipsizeMode.END)
        cell.set_margin_start(8)
        cell.set_margin_end(8)
        list_item.set_child(cell)

    def bind_column_cell(self, _factory, list_item, formatter):
        record = list_item.get_item().record
        cell = list_item.get_child()
        value = formatter(record)
        cell.set_text(value)
        tooltip = self.rate_unknown_reason(record) if value == "Unknown" else value
        cell.set_tooltip_text(tooltip)
        cell.remove_css_class("value-unknown")
        if "Unknown" in value or value == "—":
            cell.add_css_class("value-unknown")

    @staticmethod
    def make_comparator(field):
        def compare(left, right, _data=None):
            a, b = left.record, right.record
            if field == "direction":
                values = (a["direction"], a["state"], b["direction"], b["state"])
                lhs, rhs = (values[0], values[1]), (values[2], values[3])
            elif field == "protocol":
                lhs, rhs = (a["protocol"], a["family"]), (b["protocol"], b["family"])
            elif field == "local":
                lhs, rhs = (a["local_ip"], a["local_port"]), (b["local_ip"], b["local_port"])
            elif field == "remote":
                lhs, rhs = (a["remote_ip"], a["remote_port"]), (b["remote_ip"], b["remote_port"])
            elif field == "app":
                lhs, rhs = a["app"].lower(), b["app"].lower()
            elif field == "seen":
                lhs, rhs = a.get("first_seen", 0), b.get("first_seen", 0)
            else:
                lhs, rhs = a.get("traffic_bytes_s") or -1, b.get("traffic_bytes_s") or -1
            return Gtk.Ordering.SMALLER if lhs < rhs else Gtk.Ordering.LARGER if lhs > rhs else Gtk.Ordering.EQUAL
        return compare

    @staticmethod
    def format_direction_state(item):
        direction = {"Outgoing": "OUT", "Incoming": "IN", "Listening": "LISTEN", "Local": "LOCAL"}.get(item["direction"], "UNKNOWN")
        return f"{direction} · {item['state']}"

    @staticmethod
    def format_protocol(item):
        family_name = "IPv4" if item["family"] == socket.AF_INET else "IPv6"
        return f"{item['protocol']} / {family_name.replace('IPv', 'v')}"

    @staticmethod
    def format_local(item):
        address = f"[{item['local_ip']}]" if item["family"] == 10 else item["local_ip"]
        return f"{address}:{item['local_port']}"

    @staticmethod
    def format_remote(item):
        if not item["remote_port"]:
            return "*:*"
        address = f"[{item['remote_ip']}]" if item["family"] == 10 else item["remote_ip"]
        return f"{address}:{item['remote_port']}"

    @staticmethod
    def format_process(item):
        if item.get("pid") is None:
            return f"Unknown · UID {item.get('uid', '?')}"
        return f"{item['app']}\nPID {item['pid']}"

    def format_seen(self, item):
        return f"First  {self.format_time(item.get('first_seen'))}\nLast   {self.format_time(item.get('last_seen'))}"

    @staticmethod
    def format_rate(item):
        if item.get("protocol") != "TCP":
            return "Unknown"
        if item.get("state") == "LISTEN":
            return "Unknown"
        if item.get("rx_bytes_s") is None or item.get("tx_bytes_s") is None:
            return "Unknown"
        return (
            f"RX {VisualizeWindow.format_bytes_rate(item['rx_bytes_s'])}\n"
            f"TX {VisualizeWindow.format_bytes_rate(item['tx_bytes_s'])}"
        )

    @staticmethod
    def rate_unknown_reason(item):
        if item.get("protocol") != "TCP":
            return "UDP per-socket counters are not available from this read-only collector."
        if item.get("state") == "LISTEN":
            return "Listening sockets do not transfer per-socket payload data."
        return "Waiting for a second TCP sample or kernel counters are unavailable."

    def build_hop_chain(self):
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        panel.set_size_request(220, -1)
        panel.add_css_class("hop-panel")
        panel.append(make_label("ROUTE HOPS", "section-title", 0))
        unavailable = make_label("Trace data is not available yet", "detail-muted", 0)
        unavailable.set_wrap(True)
        unavailable.set_max_width_chars(20)
        panel.append(unavailable)
        self.hop_list = Gtk.ListBox()
        self.hop_list.add_css_class("hop-list")
        panel.append(self.hop_list)
        notice = make_label("Traceroute probes are separate from app traffic and only approximate its path.", "detail-muted", 0)
        notice.set_wrap(True)
        notice.set_max_width_chars(20)
        panel.append(notice)
        return panel

    def build_map_column(self):
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        column.add_css_class("map-column")

        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        toolbar.add_css_class("map-toolbar")
        title_group = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        title_group.append(make_label("SYSTEM MAP", "map-title", 0))
        title_group.append(make_label("Connection topology · select a node", "map-subtitle", 0))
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
        panel.set_size_request(325, -1)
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
        for text_label in (self.service_name, self.service_domain):
            text_label.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
            text_label.set_max_width_chars(28)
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
        self.rate_sparkline = RateSparkline()
        traffic.append(self.rate_sparkline)
        panel.append(traffic)

        evidence = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        evidence.add_css_class("detail-section")
        evidence.append(make_label("EVIDENCE SIGNALS", "detail-section-title", 0))
        evidence.append(make_label("Local indicators · not a safety verdict", "detail-muted", 0))
        self.evidence_list = Gtk.ListBox()
        self.evidence_list.add_css_class("evidence-list")
        evidence.append(self.evidence_list)
        panel.append(evidence)

        actions = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        actions.add_css_class("detail-section")
        actions.append(make_label("ACTIONS", "detail-section-title", 0))
        self.trust_app = Gtk.CheckButton(label="Trust this app")
        self.trust_app.set_sensitive(False)
        self.trust_app.set_tooltip_text("Trust persistence is not implemented yet.")
        self.trust_endpoint = Gtk.CheckButton(label="Trust this endpoint")
        self.trust_endpoint.set_sensitive(False)
        self.trust_endpoint.set_tooltip_text("Trust persistence is not implemented yet.")
        actions.append(self.trust_app)
        actions.append(self.trust_endpoint)
        self.lookup_button = Gtk.Button(label="Lookup online reputation")
        self.lookup_button.set_sensitive(False)
        self.lookup_button.set_tooltip_text("Online lookup is not implemented; no data will be sent.")
        actions.append(self.lookup_button)
        panel.append(actions)

        spacer = Gtk.Box()
        spacer.set_vexpand(True)
        panel.append(spacer)

        self.action_button = Gtk.Button(label="App blocking requires the helper")
        self.action_button.add_css_class("simulate-button")
        self.action_button.set_sensitive(False)
        panel.append(self.action_button)
        panel.append(make_label("Helper inactive · monitoring remains read-only", "action-note", 0.5))
        return panel

    def refresh_connection_list(self):
        active_count = sum(item.get("active", False) for item in self.connections)
        self.connection_count.set_text(f"{len(self.connections)} sockets · {active_count} active")
        self.connections_by_id = {item["id"]: item for item in self.connections}
        self.updating_list = True
        self.socket_store.remove_all()
        for item in self.connections:
            self.socket_store.append(SocketRecord(item))
        self.socket_filter.changed(Gtk.FilterChange.DIFFERENT)
        if self.selected:
            for index in range(self.socket_sort.get_n_items()):
                if self.socket_sort.get_item(index).record["id"] == self.selected["id"]:
                    self.socket_selection.set_selected(index)
                    break
        self.updating_list = False
    @staticmethod
    def format_time(timestamp):
        if timestamp is None:
            return "Unknown"
        return datetime.fromtimestamp(timestamp).astimezone().strftime("%H:%M:%S")

    @staticmethod
    def capability_names(value):
        try:
            mask = int(value, 16)
        except (TypeError, ValueError):
            return []
        return [name for bit, name in enumerate(CAPABILITY_NAMES) if mask & (1 << bit)]

    @classmethod
    def capability_summary(cls, value):
        names = cls.capability_names(value)
        if not names:
            return "None" if value not in (None, "Unknown") else "Unknown"
        shown = ", ".join(names[:4])
        return f"{shown} +{len(names) - 4} more" if len(names) > 4 else shown

    def filter_socket(self, socket_record, _data=None):
        query = self.search_entry.get_text().strip().lower()
        connection = socket_record.record
        if self.evidence_toggle.get_active() and not self.evidence_signals(connection):
            return False
        if not query:
            return True
        searchable = " ".join(str(connection.get(field, "")) for field in (
            "direction", "protocol", "state", "local_ip", "local_port", "remote_ip",
            "remote_port", "app", "exe", "service", "dns_name", "asn", "provider",
            "location", "uid", "pid",
        )).lower()
        return query in searchable

    def on_global_search(self, _entry):
        self.socket_filter.changed(Gtk.FilterChange.DIFFERENT)

    def on_filter_changed(self, _widget):
        self.socket_filter.changed(Gtk.FilterChange.DIFFERENT)

    def on_socket_selection(self, _selection, _param):
        if self.updating_list:
            return
        item = self.socket_selection.get_selected_item()
        if item:
            connection = item.record
            if connection:
                self.select_connection(connection, from_list=True)

    def select_connection(self, connection, from_list=False):
        self.selected = connection
        if not from_list and hasattr(self, "socket_selection"):
            for index in range(self.socket_sort.get_n_items()):
                if self.socket_sort.get_item(index).record["id"] == connection["id"]:
                    self.updating_list = True
                    self.socket_selection.set_selected(index)
                    self.updating_list = False
                    break
        self.map_view.selected_id = connection["id"]
        self.map_view.queue_draw()
        self.refresh_details()

    def add_detail_row(self, key, value):
        row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        row.add_css_class("detail-row")
        row.append(make_label(key, "detail-key", 0))
        value_label = make_label(value, "detail-value", 0)
        value_label.set_max_width_chars(28)
        value_label.set_wrap(True)
        value_label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        value_label.set_tooltip_text(value)
        value_label.set_hexpand(True)
        value_label.set_selectable(True)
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
        self.add_detail_row("Cgroup v2", item.get("cgroup", "Unknown"))
        cap_summary = self.capability_summary(item.get("cap_eff", "Unknown"))
        self.add_detail_row("Effective capabilities", cap_summary)
        self.add_detail_row("First / last seen", f"{self.format_time(item.get('first_seen'))} / {self.format_time(item.get('last_seen'))}")
        self.add_detail_row("Latency / route", "Unknown · route tracing not implemented")
        self.refresh_evidence(item)
        self.rate_sparkline.set_values(self.rate_history.get(item["id"], []))
        self.action_button.set_label("App blocking requires the helper")
        self.action_button.set_sensitive(False)

    def evidence_signals(self, item):
        signals = []
        if item.get("pid") is None:
            signals.append("Process owner is unavailable")
        path = item.get("exe", "")
        if path.startswith(("/tmp/", "/var/tmp/", "/dev/shm/")):
            signals.append("Executable is running from a temporary writable location")
        if item.get("uid") == 0:
            signals.append("Process belongs to UID 0")
        elevated = set(self.capability_names(item.get("cap_eff", "Unknown"))) & {
            "CAP_DAC_READ_SEARCH", "CAP_NET_ADMIN", "CAP_NET_RAW", "CAP_SYS_ADMIN", "CAP_SYS_PTRACE"
        }
        if elevated:
            signals.append("Effective elevated capabilities: " + ", ".join(sorted(elevated)))
        if item.get("direction") == "Listening" and item.get("local_ip") in {"0.0.0.0", "::"}:
            signals.append("Service listens on all local interfaces")
        return signals

    def refresh_evidence(self, item):
        while self.evidence_list.get_first_child():
            self.evidence_list.remove(self.evidence_list.get_first_child())
        signals = self.evidence_signals(item)
        if not signals:
            signals = ["No local signals available for this socket"]
        for signal in signals:
            row = Gtk.Label(label="•  " + signal, xalign=0)
            row.add_css_class("evidence-row")
            row.set_wrap(True)
            self.evidence_list.append(row)

    def export_snapshot(self, button):
        dialog = Gtk.FileChooserNative.new(
            "Save investigation snapshot", self, Gtk.FileChooserAction.SAVE, "Save", "Cancel"
        )
        dialog.set_current_name("visualize-audit-snapshot.json")
        dialog.connect("response", self.on_export_response)
        dialog.show()
        popover = button.get_ancestor(Gtk.Popover)
        if popover:
            popover.popdown()

    def on_export_response(self, dialog, response):
        if response == Gtk.ResponseType.ACCEPT:
            path = dialog.get_file().get_path()
            snapshot = {
                "format": "visualize-audit-snapshot-v1",
                "exported_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                "scope": "active network namespace; local read-only observation",
                "interfaces": self.snapshot.get("interfaces", {}),
                "connections": self.connections,
                "route_traces": {"status": "unavailable", "reason": "Route tracing is not implemented."},
                "active_cgroup_blocks": {"status": "unavailable", "reason": "Privileged helper is not installed."},
                "limitations": [
                    "Route traces, online reputation lookups, and cgroup blocks are not implemented.",
                    "Missing process, rate, and location fields are represented as unknown.",
                ],
            }
            try:
                with open(path, "w", encoding="utf-8") as stream:
                    json.dump(snapshot, stream, indent=2, ensure_ascii=False)
                self.status_text.set_text("SNAPSHOT SAVED")
            except OSError as error:
                self.status_text.set_text(f"EXPORT FAILED · {error.strerror}")
        dialog.destroy()

    def apply_snapshot(self, snapshot):
        old_id = self.selected["id"] if self.selected else None
        self.snapshot = snapshot
        self.connections = snapshot["connections"]
        active_ids = set()
        for item in self.connections:
            identifier = item["id"]
            active_ids.add(identifier)
            if item.get("traffic_bytes_s") is not None:
                self.rate_history.setdefault(identifier, deque(maxlen=60)).append(item["traffic_bytes_s"])
        if len(self.rate_history) > 1000:
            self.rate_history = {key: value for key, value in self.rate_history.items() if key in active_ids}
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
        self.update_activity_summary()
        self.map_view.queue_draw()

    def update_activity_summary(self):
        outbound = sum(item.get("active") and item.get("direction") == "Outgoing" for item in self.connections)
        inbound = sum(item.get("active") and item.get("direction") == "Incoming" for item in self.connections)
        listening = sum(item.get("direction") == "Listening" for item in self.connections)
        self.popover_counts.set_text(f"OUT {outbound:02}  ·  IN {inbound:02}  ·  LISTEN {listening:02}")
        rates = self.snapshot.get("interfaces", {})
        self.popover_rates.set_text(
            f"Default route {rates.get('default_interface', 'Unknown')}  ·  "
            f"Total RX {self.format_bytes_rate(rates.get('rx_bytes_s'))}  ·  TX {self.format_bytes_rate(rates.get('tx_bytes_s'))}"
        )
        names = rates.get("interfaces", [])
        if names:
            self.popover_rates.set_text(self.popover_rates.get_text() + f"  ·  {', '.join(names)}")

    @staticmethod
    def format_bytes_rate(value):
        if value is None:
            return "Unknown"
        if value >= 1024 * 1024:
            return f"{value / (1024 * 1024):.1f} MB/s"
        if value >= 1024:
            return f"{value / 1024:.1f} KB/s"
        return f"{value:.0f} B/s"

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
        self.compact_mode = True
        self.compact_window.refresh()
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
            self.compact_mode = True
            self.compact_window.refresh()
            self.compact_window.present()
        return True

    def stop_tray(self, _app):
        self.executor.shutdown(wait=False, cancel_futures=True)
        if self.tray.poll() is None:
            self.tray.terminate()

    def on_full_close(self, _window):
        _window.set_visible(False)
        self.compact_mode = True
        self.compact_window.refresh()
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
