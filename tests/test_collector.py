import socket
import struct
import unittest

from visualize.collector import (
    _direction,
    _location_label,
    parse_diag_datagram,
    TCP_INFO_BYTES_ACKED_OFFSET,
    TCP_INFO_BYTES_RECEIVED_OFFSET,
)


def netlink_record(family, state, source, destination, protocol, sequence=7):
    if family == socket.AF_INET:
        source = socket.inet_pton(family, source) + b"\0" * 12
        destination = socket.inet_pton(family, destination) + b"\0" * 12
    else:
        source = socket.inet_pton(family, source)
        destination = socket.inet_pton(family, destination)
    sockid = struct.pack("!HH", 443, 51515) + source + destination
    sockid += struct.pack("=I", 3) + struct.pack("=II", 11, 12)
    body = struct.pack("=BBBB", family, state, 0, 0) + sockid
    body += struct.pack("=III", 0, 0, 0) + struct.pack("=II", 1000, 222)
    assert len(body) == 72
    message = struct.pack("=IHHII", 16 + len(body), 20, 0, sequence, 0) + body
    return message


class DiagParserTests(unittest.TestCase):
    def test_ipv4_tcp_endpoint_and_metadata(self):
        records, done = parse_diag_datagram(
            netlink_record(socket.AF_INET, 1, "192.0.2.5", "198.51.100.9", socket.IPPROTO_TCP), 7
        )
        self.assertFalse(done)
        self.assertEqual(len(records), 1)
        record = records[0]
        self.assertEqual(record["local_ip"], "192.0.2.5")
        self.assertEqual(record["remote_ip"], "198.51.100.9")
        self.assertEqual((record["local_port"], record["remote_port"]), (443, 51515))
        self.assertEqual((record["uid"], record["inode"]), (1000, 222))

    def test_ipv6_state_and_dump_terminator(self):
        record = netlink_record(socket.AF_INET6, 13, "2001:db8::1", "2001:db8::2", socket.IPPROTO_UDP)
        terminator = struct.pack("=IHHII", 16, 3, 0, 7, 0)
        records, done = parse_diag_datagram(record + terminator, 7)
        self.assertTrue(done)
        self.assertEqual(records[0]["local_ip"], "2001:db8::1")
        self.assertEqual(records[0]["state"], "BOUND_INACTIVE")

    def test_tcp_info_counter_offsets_are_defined(self):
        self.assertEqual(TCP_INFO_BYTES_RECEIVED_OFFSET, TCP_INFO_BYTES_ACKED_OFFSET + 8)

    def test_direction_and_offline_location_labels(self):
        accepted = {
            "protocol": socket.IPPROTO_TCP, "state": "ESTABLISHED", "family": socket.AF_INET,
            "local_ip": "192.0.2.10", "local_port": 443,
            "remote_ip": "198.51.100.4", "remote_port": 52000,
        }
        listeners = {(socket.AF_INET, socket.IPPROTO_TCP, "0.0.0.0", 443)}
        self.assertEqual(_direction(accepted, listeners), "Incoming")
        self.assertEqual(_direction(accepted, set()), "Outgoing")
        self.assertEqual(_location_label("127.0.0.1"), "Localhost")
        self.assertEqual(_location_label("192.168.1.5"), "Private network")


if __name__ == "__main__":
    unittest.main()
