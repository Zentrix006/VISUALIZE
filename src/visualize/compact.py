"""Map-first desktop widget with an explicit handoff to the investigator."""
import math
from collections import deque

from gi.repository import Gtk, Pango
from .collector import _format_rate
from .map_view import MapView


class TrafficHistory(Gtk.DrawingArea):
    """A bounded, sample-driven sparkline; gaps remain unknown."""

    def __init__(self):
        super().__init__()
        self.values = deque(maxlen=48)
        self.set_content_height(24)
        self.set_hexpand(True)
        self.set_draw_func(self.draw_history)

    def sample(self, value):
        self.values.append(value)
        self.queue_draw()

    def draw_history(self, _area, cr, width, height):
        cr.set_source_rgba(0.3, 0.7, 0.85, 0.14)
        cr.set_line_width(1)
        cr.move_to(0, height - 1)
        cr.line_to(width, height - 1)
        cr.stroke()
        values = list(self.values)
        maximum = max((value for value in values if value is not None), default=0) or 1
        cr.set_source_rgba(0.32, 0.82, 0.95, 0.85)
        cr.set_line_width(1.4)
        connected = False
        for index, value in enumerate(values):
            if value is None:
                connected = False
                continue
            x = width * index / max(1, len(values) - 1)
            y = height - 2 - (height - 5) * max(0, value) / maximum
            if connected:
                cr.line_to(x, y)
            else:
                cr.move_to(x, y)
            connected = True
        cr.stroke()


def label(text, style):
    widget = Gtk.Label(label=text, xalign=0)
    widget.add_css_class(style)
    return widget


class CompactWindow(Gtk.ApplicationWindow):
    def __init__(self, app, full_window):
        super().__init__(application=app, title="VISUALIZE · Network activity")
        self.full_window = full_window
        self.selected_id = None
        self.last_sample = None
        self.add_css_class("network-widget")
        self.set_default_size(500, 760)
        header = Gtk.HeaderBar()
        header.add_css_class("widget-header")
        header.set_title_widget(label("VISUALIZE", "brand-name"))
        self.set_titlebar(header)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        for edge in ("top", "bottom", "start", "end"):
            getattr(box, "set_margin_" + edge)(20)
        heading = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        eyebrow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        eyebrow.append(label("WORKSTATION / NETWORK", "widget-eyebrow"))
        eyebrow.append(Gtk.Box(hexpand=True))
        self.live_status = label("●  STARTING", "widget-live")
        eyebrow.append(self.live_status)
        heading.append(eyebrow)
        heading.append(label("Connection radar", "compact-title"))
        self.summary = label("Waiting for the first sample…", "compact-subtitle")
        heading.append(self.summary)
        box.append(heading)

        counts = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, homogeneous=True)
        self.count_values = []
        for name, style in (("↗ Outgoing", "outgoing-metric"), ("↙ Incoming", "incoming-metric"), ("◉ Listening", "listening-metric")):
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
            card.add_css_class("metric-card")
            card.add_css_class(style)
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

        self.endpoint = label("Select a connection", "widget-endpoint")
        self.endpoint.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        self.endpoint.set_hexpand(True)
        self.endpoint_note = label("Cyan: outgoing   ·   Amber: incoming", "compact-subtitle")
        self.endpoint_note.set_ellipsize(Pango.EllipsizeMode.END)
        preview = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        preview.add_css_class("endpoint-preview")
        preview.append(label("ENDPOINT INSPECTOR", "widget-eyebrow"))
        preview.append(self.endpoint)
        preview.append(self.endpoint_note)
        box.append(preview)

        rates = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, homogeneous=True)
        self.rate_values = []
        self.rate_charts = []
        for name in ("↓ Receive · all interfaces", "↑ Send · all interfaces"):
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            card.add_css_class("metric-card")
            card.append(label(name, "metric-caption"))
            value = label("—", "metric-rate")
            card.append(value)
            chart = TrafficHistory()
            card.append(chart)
            chart.set_tooltip_text("Recent whole-interface rate samples. Each chart scales independently; missing samples leave gaps.")
            self.rate_charts.append(chart)
            rates.append(card)
            self.rate_values.append(value)
        box.append(rates)
        self.helper_status = label("◈  Read-only monitoring  ·  Helper inactive", "widget-footnote")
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
        self.connect("close-request", self.on_close_request)
        self.connect("map", lambda *_: self.refresh())

    def on_close_request(self, _window):
        self.set_visible(False)
        return True

    def refresh(self):
        connections = self.full_window.connections
        interfaces = self.full_window.snapshot.get("interfaces", {})
        default = interfaces.get("default_interface", "Unknown")
        self.summary.set_text(f"Live connections · default route: {default}")
        sampled = bool(self.full_window.snapshot.get("connections") is not None)
        self.live_status.set_text("●  MONITORING" if sampled else "●  STARTING")
        counts = (
            sum(bool(item.get("active")) and item.get("direction") == "Outgoing" for item in connections),
            sum(bool(item.get("active")) and item.get("direction") == "Incoming" for item in connections),
            sum(item.get("direction") == "Listening" for item in connections),
        )
        for widget, value in zip(self.count_values, counts):
            widget.set_text(str(value))
        for widget, key in zip(self.rate_values, ("rx_bytes_s", "tx_bytes_s")):
            widget.set_text(_format_rate(interfaces.get(key)))
        if self.full_window.snapshot is not self.last_sample:
            self.last_sample = self.full_window.snapshot
            for chart, key in zip(self.rate_charts, ("rx_bytes_s", "tx_bytes_s")):
                chart.sample(interfaces.get(key))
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
