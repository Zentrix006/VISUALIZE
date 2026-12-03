"""Custom GTK4 drawing area for the interactive connection map."""

import math
import cairo

from gi.repository import Gdk, GLib, Gtk


BG = (0.035, 0.055, 0.075)
GRID = (0.11, 0.16, 0.20)
CYAN = (0.28, 0.78, 0.98)
CYAN_SOFT = (0.16, 0.48, 0.64)
MUTED = (0.49, 0.58, 0.65)
WHITE = (0.88, 0.93, 0.96)
GREEN = (0.31, 0.83, 0.66)
ORANGE = (0.98, 0.66, 0.31)
ORANGE_SOFT = (0.61, 0.39, 0.22)


class MapView(Gtk.DrawingArea):
    def __init__(self, connections, on_select, compact=False):
        super().__init__()
        self.compact = compact
        self.connections = connections
        self.on_select = on_select
        self.selected_id = connections[0]["id"] if connections else None
        self.hovered_id = None
        self.phase = 0.0
        self.last_frame = 0
        self.set_content_width(320 if compact else 500)
        self.set_content_height(220 if compact else 300)
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.set_draw_func(self.draw)

        click = Gtk.GestureClick.new()
        click.set_button(0)
        click.connect("released", self.handle_click)
        self.add_controller(click)

        motion = Gtk.EventControllerMotion.new()
        motion.connect("motion", self.handle_motion)
        self.add_controller(motion)

        self.add_tick_callback(self.tick)

    def tick(self, _widget, _clock):
        frame_time = _clock.get_frame_time()
        interval = 166_000 if self.compact else 66_000
        if self.connections and frame_time - self.last_frame >= interval:
            self.last_frame = frame_time
            self.phase = (self.phase + 0.035) % 1.0
            self.queue_draw()
        return GLib.SOURCE_CONTINUE

    def animate(self):
        self.phase = (self.phase + 0.012) % 1.0
        self.queue_draw()
        return GLib.SOURCE_CONTINUE

    def point_for(self, connection, width, height):
        x, y = connection["position"]
        return width * (0.08 + x * 0.84), height * (0.08 + y * 0.84)

    @staticmethod
    def text(cr, value, x, y, size=12, color=WHITE, bold=False):
        cr.select_font_face(
            "Inter" if bold else "Sans",
            0,
            1 if bold else 0,
        )
        cr.set_font_size(size)
        cr.set_source_rgba(*color, 0.96)
        cr.move_to(x, y)
        cr.show_text(value)

    @staticmethod
    def bezier_point(p0, p1, p2, p3, t):
        u = 1 - t
        return (
            u**3 * p0[0] + 3 * u**2 * t * p1[0] + 3 * u * t**2 * p2[0] + t**3 * p3[0],
            u**3 * p0[1] + 3 * u**2 * t * p1[1] + 3 * u * t**2 * p2[1] + t**3 * p3[1],
        )

    def draw(self, _area, cr, width, height):
        cr.set_source_rgb(*BG)
        cr.paint()
        self.draw_grid(cr, width, height)

        center = (width * 0.5, height * 0.51)
        for index, connection in enumerate(self.connections):
            if not self.is_visible(connection) or not connection.get("has_remote", True):
                continue
            endpoint = self.point_for(connection, width, height)
            self.draw_link(cr, center, endpoint, connection, index)

        for connection in self.connections:
            if self.is_visible(connection):
                self.draw_node(cr, self.point_for(connection, width, height), connection)
        self.draw_system(cr, center)

        if self.compact:
            count = getattr(self, "total_endpoints", len(self.connections))
            caption = f"{len(self.connections)} OF {count} ENDPOINTS" if count > 12 else f"{count} REMOTE ENDPOINTS"
            self.text(cr, caption, 14, 22, 10, MUTED, True)
            if not count:
                self.text(cr, "No remote connections observed", 14, height - 16, 11, MUTED)
        else:
            self.text(cr, f"TOPOLOGY · {len(self.connections)} REMOTE ENDPOINTS", 24, 30, 10, MUTED, True)

    @staticmethod
    def is_visible(connection):
        return connection.get("active", connection.get("state") == "Active") or connection.get("direction") == "Listening"

    def draw_grid(self, cr, width, height):
        if self.compact:
            self.draw_radar_grid(cr, width, height)
            return
        cr.set_line_width(1)
        cr.set_source_rgba(*GRID, 0.36)
        for x in range(0, int(width), 52):
            cr.move_to(x, 0)
            cr.line_to(x, height)
        for y in range(0, int(height), 52):
            cr.move_to(0, y)
            cr.line_to(width, y)
        cr.stroke()

        # Soft concentric guides make the local-system focus clear without
        # suggesting that the map is a geographic projection.
        cx, cy = width * 0.5, height * 0.51
        cr.set_source_rgba(*CYAN_SOFT, 0.18)
        cr.set_line_width(1)
        for radius in (90, 175, 260):
            cr.arc(cx, cy, radius, 0, math.tau)
            cr.stroke()

    def draw_radar_grid(self, cr, width, height):
        cx, cy = width * 0.5, height * 0.51
        glow = cairo.RadialGradient(cx, cy, 5, cx, cy, width * 0.55)
        glow.add_color_stop_rgba(0, 0.06, 0.22, 0.29, 0.55)
        glow.add_color_stop_rgba(1, 0.02, 0.04, 0.065, 0)
        cr.set_source(glow)
        cr.paint()
        cr.set_line_width(0.6)
        cr.set_source_rgba(*CYAN_SOFT, 0.13)
        for x in range(0, int(width), 28):
            cr.move_to(x, 0)
            cr.line_to(x, height)
        for y in range(0, int(height), 28):
            cr.move_to(0, y)
            cr.line_to(width, y)
        cr.stroke()
        radius = min(width * 0.4, height * 0.41)
        cr.save()
        cr.translate(cx, cy)
        cr.scale(1.7, 1)
        for ratio in (0.48, 0.78, 1.0):
            cr.set_source_rgba(*CYAN, 0.11)
            cr.arc(0, 0, radius * ratio, 0, math.tau)
            cr.stroke()
        cr.set_source_rgba(*CYAN, 0.36)
        for index in range(60):
            angle = math.tau * index / 60
            inner = radius + (2 if index % 5 else 0)
            outer = radius + (5 if index % 5 else 7)
            cr.move_to(inner * math.cos(angle), inner * math.sin(angle))
            cr.line_to(outer * math.cos(angle), outer * math.sin(angle))
        cr.stroke()
        cr.restore()
        # Static instrument marks: no sweep implying packet detection.
        cr.set_source_rgba(*CYAN, 0.55)
        cr.set_line_width(1.2)
        for x, y, sx, sy in ((8, 8, 1, 1), (width - 8, 8, -1, 1), (8, height - 8, 1, -1), (width - 8, height - 8, -1, -1)):
            cr.move_to(x, y + sy * 12)
            cr.line_to(x, y)
            cr.line_to(x + sx * 12, y)
        cr.stroke()

    def draw_link(self, cr, start, end, connection, index):
        dx, dy = end[0] - start[0], end[1] - start[1]
        distance = math.hypot(dx, dy) or 1
        bend = (index % 2 * 2 - 1) * min(48, distance * 0.12)
        normal = (-dy / distance, dx / distance)
        p1 = (start[0] + dx * 0.33 + normal[0] * bend, start[1] + dy * 0.33 + normal[1] * bend)
        p2 = (start[0] + dx * 0.72 + normal[0] * bend, start[1] + dy * 0.72 + normal[1] * bend)
        selected = connection["id"] == self.selected_id
        base = ORANGE if connection.get("direction") == "Incoming" else CYAN
        color = base if selected else (ORANGE_SOFT if connection.get("direction") == "Incoming" else CYAN_SOFT)

        cr.new_path()
        cr.move_to(*start)
        cr.curve_to(*p1, *p2, *end)
        cr.set_line_width(8 if selected else 4)
        cr.set_source_rgba(*color, 0.10 if selected else 0.07)
        cr.stroke()

        cr.new_path()
        cr.move_to(*start)
        cr.curve_to(*p1, *p2, *end)
        cr.set_line_width(2.1 if selected else 1.25)
        cr.set_source_rgba(*color, 0.96 if selected else 0.68)
        cr.stroke()

        t = (self.phase + index * 0.17) % 1.0
        if connection.get("direction") == "Incoming":
            t = 1 - t
        particle = self.bezier_point(start, p1, p2, end, t)
        cr.arc(*particle, 2.5 if selected else 1.8, 0, math.tau)
        cr.set_source_rgba(*WHITE, 0.94)
        cr.fill()

    def draw_node(self, cr, point, connection):
        x, y = point
        selected = connection["id"] == self.selected_id
        radius = 10 if selected else 7

        cr.arc(x, y, radius + 8, 0, math.tau)
        cr.set_source_rgba(*CYAN, 0.10 if selected else 0.045)
        cr.fill()
        if self.compact:
            for index in range(6):
                angle = math.tau * index / 6
                point = (x + radius * math.cos(angle), y + radius * math.sin(angle))
                if index == 0:
                    cr.move_to(*point)
                else:
                    cr.line_to(*point)
            cr.close_path()
        else:
            cr.arc(x, y, radius, 0, math.tau)
        cr.set_source_rgba(0.035, 0.09, 0.13, 0.98)
        cr.fill_preserve()
        cr.set_line_width(2 if selected else 1.4)
        node_color = ORANGE if connection.get("direction") in {"Listening", "Incoming"} else CYAN
        cr.set_source_rgba(*node_color, 0.98 if selected else 0.75)
        cr.stroke()

        if self.compact or (len(self.connections) > 10 and not selected and connection["id"] != self.hovered_id):
            return
        label = connection.get("domain") or connection.get("local_ip", "Unknown endpoint")
        cr.select_font_face("Inter", 0, 1 if selected else 0)
        cr.set_font_size(12)
        label_width = cr.text_extents(label).width
        label_x = x - label_width - 14 if x > self.get_width() * 0.70 else x + 14
        rate_x = x - cr.text_extents(connection["traffic"]).width - 14 if x > self.get_width() * 0.70 else x + 14
        self.text(cr, label, label_x, y - 9, 12, WHITE if selected else MUTED, selected)
        self.text(cr, connection["traffic"], rate_x, y + 10, 10, CYAN, False)

    def draw_system(self, cr, point):
        x, y = point
        cr.arc(x, y, 42, 0, math.tau)
        cr.set_source_rgba(*CYAN, 0.09)
        cr.fill()

        cr.save()
        cr.translate(x, y)
        cr.rotate(math.pi / 4)
        cr.rectangle(-22, -22, 44, 44)
        cr.set_source_rgba(0.055, 0.12, 0.17, 1)
        cr.fill_preserve()
        cr.set_line_width(2)
        cr.set_source_rgba(*CYAN, 0.95)
        cr.stroke()
        cr.restore()

        cr.set_source_rgba(*CYAN, 0.92)
        cr.arc(x, y, 6, 0, math.tau)
        cr.fill()
        if self.compact:
            self.text(cr, "THIS SYSTEM", x - 37, y + 52, 10, WHITE, True)
        else:
            self.text(cr, "THIS SYSTEM", x - 37, y + 58, 10, WHITE, True)
            self.text(cr, "Linux host", x - 26, y + 74, 9, MUTED)

    def handle_click(self, _gesture, _press_count, x, y):
        width, height = self.get_width(), self.get_height()
        for connection in reversed(self.connections):
            if not self.is_visible(connection):
                continue
            nx, ny = self.point_for(connection, width, height)
            if math.hypot(nx - x, ny - y) <= 24:
                self.selected_id = connection["id"]
                self.on_select(connection)
                self.queue_draw()
                if _gesture and _gesture.get_current_button() == 3:
                    popover = Gtk.Popover()
                    popover.set_parent(self)
                    rect = Gdk.Rectangle()
                    rect.x, rect.y, rect.width, rect.height = int(x), int(y), 1, 1
                    popover.set_pointing_to(rect)
                    action = Gtk.Button(label="App blocking requires the helper")
                    action.set_sensitive(False)
                    popover.set_child(action)
                    popover.connect("closed", lambda widget: widget.unparent())
                    popover.popup()
                return

    def handle_motion(self, _controller, x, y):
        width, height = self.get_width(), self.get_height()
        nearest = None
        nearest_distance = 24
        for connection in self.connections:
            if not self.is_visible(connection):
                continue
            point = self.point_for(connection, width, height)
            distance = math.hypot(point[0] - x, point[1] - y)
            if distance <= nearest_distance:
                nearest, nearest_distance = connection, distance
        hit = nearest is not None
        new_hovered = nearest["id"] if nearest else None
        if new_hovered != self.hovered_id:
            self.hovered_id = new_hovered
            if nearest:
                self.set_tooltip_text(f"{nearest['domain']} · {nearest['service']} · {nearest['direction']} · {nearest['app']}")
            else:
                self.set_tooltip_text(None)
            self.queue_draw()
        self.set_cursor_from_name("pointer" if hit else "default")
