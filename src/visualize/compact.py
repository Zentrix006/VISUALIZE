"""Compact tray panel; summarizes the full window's live snapshot."""
from gi.repository import Gtk
from .collector import _format_rate


def label(text, style):
    widget = Gtk.Label(label=text, xalign=0)
    widget.add_css_class(style)
    return widget


class CompactWindow(Gtk.ApplicationWindow):
    def __init__(self, app, full_window):
        super().__init__(application=app, title="VISUALIZE · Connections")
        self.full_window = full_window
        self.set_default_size(460, 640)
        header = Gtk.HeaderBar()
        header.set_title_widget(label("VISUALIZE", "brand-name"))
        self.set_titlebar(header)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        for edge in ("top", "bottom", "start", "end"):
            getattr(box, "set_margin_" + edge)(20)
        box.append(label("Network activity", "compact-title"))
        self.summary = label("", "compact-subtitle")
        box.append(self.summary)
        self.direction_counts = label("OUT 00   ·   IN 00   ·   LISTEN 00", "compact-counts")
        box.append(self.direction_counts)
        self.interface_rates = label("Interface RX/TX · waiting for sample", "compact-subtitle")
        box.append(self.interface_rates)
        self.helper_status = label("Helper unavailable · read-only monitoring", "compact-subtitle")
        box.append(self.helper_status)
        self.rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        scroll = Gtk.ScrolledWindow(vexpand=True)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_child(self.rows)
        box.append(scroll)
        expand = Gtk.Button(label="Open network map  →")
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
        while self.rows.get_first_child():
            self.rows.remove(self.rows.get_first_child())
        connections = [item for item in self.full_window.connections if item.get("active")]
        interfaces = self.full_window.snapshot.get("interfaces", {})
        rx = interfaces.get("rx_bytes_s")
        tx = interfaces.get("tx_bytes_s")
        route_interface = interfaces.get("default_interface", "Unknown")
        self.interface_rates.set_text(f"Default route {route_interface}  ·  total RX {_format_rate(rx)}  ·  TX {_format_rate(tx)}")
        self.summary.set_text(f"{len(connections)} active sockets · live read only")
        outbound = sum(item.get("active") and item.get("direction") == "Outgoing" for item in self.full_window.connections)
        inbound = sum(item.get("active") and item.get("direction") == "Incoming" for item in self.full_window.connections)
        listening = sum(item.get("direction") == "Listening" for item in self.full_window.connections)
        self.direction_counts.set_text(f"OUT {outbound:02}   ·   IN {inbound:02}   ·   LISTEN {listening:02}")
        if not connections:
            self.rows.append(label("No active sockets reported.", "compact-subtitle"))
        for connection in connections[:6]:
            row = Gtk.Button()
            row.add_css_class("compact-row")
            content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
            text.append(label(connection["service"], "connection-name"))
            text.append(label(connection.get("direction", "Outgoing") + " · " + connection["app"], "connection-domain"))
            content.append(text)
            content.append(label(connection["traffic"], "rate"))
            row.set_child(content)
            row.connect("clicked", self.select, connection)
            self.rows.append(row)
        if len(connections) > 6:
            self.rows.append(label(f"+ {len(connections) - 6} more · open the map to inspect all", "compact-subtitle"))

    def select(self, _button, connection):
        self.full_window.select_connection(connection)
        self.expand(None)

    def expand(self, _button):
        app = self.get_application()
        app.compact_mode = False
        self.set_visible(False)
        self.full_window.present()
