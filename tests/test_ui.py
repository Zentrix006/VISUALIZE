import unittest

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from visualize.app import VisualizeWindow


class LiveWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Gtk.init()

    def test_live_snapshot_renders_and_selection_updates_details(self):
        window = VisualizeWindow(None)
        try:
            connection = {
                "id": "socket-1", "service": "HTTPS", "domain": "203.0.113.8",
                "state": "ESTABLISHED", "active": True, "direction": "Outgoing",
                "location": "Unknown", "provider": "UID 1000 · PID 12",
                "traffic": "Unknown rate", "traffic_bytes_s": None,
                "sent": "Unknown", "received": "Unknown", "address": "127.0.0.1:1234 → 203.0.113.8:443",
                "protocol": "TCP", "latency": "Unknown", "app": "test", "pid": 12,
                "uid": 1000, "exe": "/usr/bin/test", "local_ip": "127.0.0.1",
                "local_port": 1234, "remote_ip": "203.0.113.8", "remote_port": 443,
            }
            window.apply_snapshot({"connections": [connection], "interfaces": {"rx_bytes_s": None, "tx_bytes_s": None}})
            window.select_connection(connection)
            self.assertEqual(window.service_domain.get_text(), "203.0.113.8")
            self.assertEqual(window.location_value.get_text(), "Unknown")
            self.assertFalse(window.action_button.get_sensitive())
            self.assertEqual(window.service_state.get_text(), "●  ESTABLISHED")
        finally:
            window.close()

    def test_map_groups_same_remote_endpoint_and_hides_local_only_nodes(self):
        base = {
            "id": "one", "direction": "Outgoing", "protocol": "TCP",
            "remote_ip": "203.0.113.8", "remote_port": 443, "local_ip": "192.0.2.2",
            "local_port": 40000, "active": True, "has_remote": True,
            "domain": "203.0.113.8", "service": "HTTPS", "app": "browser",
            "position": (0.5, 0.5),
        }
        sibling = dict(base, id="two", local_port=40001)
        local = dict(base, id="local", remote_ip="127.0.0.1")
        listening = dict(base, id="listener", direction="Listening", active=False)

        nodes = VisualizeWindow.make_map_nodes([base, sibling, local, listening])

        self.assertEqual(len(nodes), 1)
        self.assertEqual(nodes[0]["socket_count"], 2)
        self.assertEqual(nodes[0]["id"], "one")


if __name__ == "__main__":
    unittest.main()
