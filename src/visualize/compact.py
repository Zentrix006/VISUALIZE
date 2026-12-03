"""Map-first desktop widget with an explicit handoff to the investigator."""
import math

from gi.repository import Gtk, Pango
from .collector import _format_rate
from .map_view import MapView


def label(text, style):
    widget = Gtk.Label(label=text, xalign=0)
    widget.add_css_class(style)
    return widget


class CompactWindow(Gtk.ApplicationWindow):
    def __init__(self, app, full_window):
        super().__init__(application=app, title="VISUALIZE · Network activity")
        self.full_window = full_window
        self.selected_id = None
        self.set_default_size(480, 660)
        header = Gtk.HeaderBar()
        header.set_title_widget(label("VISUALIZE", "brand-name"))
        self.set_titlebar(header)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        for edge in ("top", "bottom", "start", "end"):
            getattr(box, "set_margin_" + edge)(20)
        heading = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        heading.append(label("Your network", "compact-title"))
        self.summary = label("Waiting for the first sample…", "compact-subtitle")
        heading.append(self.summary)
        box.append(heading)

        counts = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, homogeneous=True)
        self.count_values = []
        for name in ("Outgoing", "Incoming", "Listening"):
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
            card.add_css_class("metric-card")
            card.append(label(name, "metric-caption"))
            value = label("—", "metric-number")
            card.append(value)
            counts.append(card)
            self.count_values.append(value)
        box.append(counts)

        self.map_view = MapView([], self.select, compact=True)
        frame = Gtk.Frame()
        frame.add_css_class("widget-map")
        frame.set_child(self.map_view)
        box.append(frame)

        self.endpoint = label("Select a node to preview its connection", "widget-endpoint")
        self.endpoint.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        self.endpoint.set_hexpand(True)
        self.endpoint_note = label("Cyan: outgoing   ·   Amber: incoming", "compact-subtitle")
        self.endpoint_note.set_ellipsize(Pango.EllipsizeMode.END)
        preview = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        preview.append(self.endpoint)
        preview.append(self.endpoint_note)
        box.append(preview)

        rates = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, homogeneous=True)
        self.rate_values = []
        for name in ("↓ Receive · all interfaces", "↑ Send · all interfaces"):
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            card.add_css_class("metric-card")
            card.append(label(name, "metric-caption"))
            value = label("—", "metric-rate")
            card.append(value)
            rates.append(card)
            self.rate_values.append(value)
        box.append(rates)
        self.helper_status = label("Read-only · helper inactive", "compact-subtitle")
        box.append(self.helper_status)
        expand = Gtk.Button(label="Open investigator  →")
        expand.add_css_class("expand-button")
        expand.connect("clicked", self.expand)
        box.append(expand)
        quit_button = Gtk.Button(label="Quit VISUALIZE")
        quit_button.add_css_class("compact-quit")
        quit_button.connect("clicked", lambda *_: app.quit())
        box.append(quit_button)
        self.set_child(box)
        self.set_hide_on_close(True)
        self.connect("map", lambda *_: self.refresh())

    def refresh(self):
        connections = self.full_window.connections
        interfaces = self.full_window.snapshot.get("interfaces", {})
        default = interfaces.get("default_interface", "Unknown")
        self.summary.set_text(f"Live connections · default route: {default}")
        counts = (
            sum(bool(item.get("active")) and item.get("direction") == "Outgoing" for item in connections),
            sum(bool(item.get("active")) and item.get("direction") == "Incoming" for item in connections),
            sum(item.get("direction") == "Listening" for item in connections),
        )
        for widget, value in zip(self.count_values, counts):
            widget.set_text(str(value))
        for widget, key in zip(self.rate_values, ("rx_bytes_s", "tx_bytes_s")):
            widget.set_text(_format_rate(interfaces.get(key)))
        nodes = self.full_window.make_map_nodes(connections)
        # Keep the widget legible; the investigator contains every endpoint.
        selected = next((node for node in nodes if node["id"] == self.selected_id), None)
        shown = nodes[:12]
        if selected and selected not in shown:
            shown[-1] = selected
        for index, node in enumerate(shown):
            angle = math.tau * index / max(1, len(shown)) - math.pi / 2
            node["position"] = (0.5 + 0.40 * math.cos(angle), 0.5 + 0.36 * math.sin(angle))
        self.map_view.connections = shown
        self.map_view.selected_id = self.selected_id
        self.map_view.total_endpoints = len(nodes)
        self.map_view.queue_draw()
        if selected:
            self.show_preview(selected)
        elif self.selected_id:
            self.selected_id = None
            self.endpoint.set_text("Connection ended · choose another node")
            self.endpoint_note.set_text("Open investigator for the full socket inventory")

    def show_preview(self, connection):
        endpoint = self.full_window.format_remote(connection)
        self.endpoint.set_text(endpoint)
        self.endpoint.set_tooltip_text(endpoint)
        self.endpoint_note.set_text(f"{connection['app']} · {connection['protocol']} · {connection['direction']}")
        self.endpoint_note.set_tooltip_text(self.endpoint_note.get_text())

    def select(self, connection):
        self.selected_id = connection["id"]
        self.full_window.select_connection(connection)
        self.show_preview(connection)

    def expand(self, _button):
        self.get_application().compact_mode = False
        self.set_visible(False)
        self.full_window.present()
