"""Read-only Linux socket inventory through NETLINK_SOCK_DIAG."""

from __future__ import annotations

import ipaddress
import math
import os
import socket
import struct
import time
from pathlib import Path


NETLINK_SOCK_DIAG = 4
SOCK_DIAG_BY_FAMILY = 20
NLM_F_REQUEST = 1
NLM_F_DUMP = 0x300
NLMSG_ERROR = 2
NLMSG_DONE = 3
INET_DIAG_INFO = 2
TCP_INFO_EXT = 1 << (INET_DIAG_INFO - 1)
TCP_INFO_BYTES_ACKED_OFFSET = 120
TCP_INFO_BYTES_RECEIVED_OFFSET = 128
INET_DIAG_MSG_SIZE = 72
TCP_STATES = {
    1: "ESTABLISHED",
    2: "SYN_SENT",
    3: "SYN_RECV",
    4: "FIN_WAIT_1",
    5: "FIN_WAIT_2",
    6: "TIME_WAIT",
    7: "CLOSE",
    8: "CLOSE_WAIT",
    9: "LAST_ACK",
    10: "LISTEN",
    11: "CLOSING",
    12: "NEW_SYN_RECV",
    13: "BOUND_INACTIVE",
}


def _decode_tcp_info(data: bytes) -> tuple[int | None, int | None]:
    if len(data) < TCP_INFO_BYTES_RECEIVED_OFFSET + 8:
        return None, None
    return (
        struct.unpack_from("=Q", data, TCP_INFO_BYTES_ACKED_OFFSET)[0],
        struct.unpack_from("=Q", data, TCP_INFO_BYTES_RECEIVED_OFFSET)[0],
    )


def parse_diag_datagram(data: bytes, expected_seq: int) -> tuple[list[dict], bool]:
    """Parse one netlink datagram; return records and whether the dump ended."""
    records = []
    offset = 0
    done = False
    while offset + 16 <= len(data):
        length, msg_type, _flags, seq, _pid = struct.unpack_from("=IHHII", data, offset)
        if length < 16 or offset + length > len(data):
            raise ValueError("Malformed netlink message length")
        payload = data[offset + 16:offset + length]
        offset += (length + 3) & ~3
        if seq != expected_seq:
            continue
        if msg_type == NLMSG_DONE:
            done = True
            continue
        if msg_type == NLMSG_ERROR:
            if len(payload) >= 4:
                error = struct.unpack_from("=i", payload)[0]
                if error:
                    raise OSError(-error, os.strerror(-error))
            done = True
            continue
        if msg_type != SOCK_DIAG_BY_FAMILY or len(payload) < INET_DIAG_MSG_SIZE:
            continue

        family, state = payload[0], payload[1]
        sport = struct.unpack_from("!H", payload, 4)[0]
        dport = struct.unpack_from("!H", payload, 6)[0]
        if family == socket.AF_INET:
            source = str(ipaddress.ip_address(payload[8:12]))
            destination = str(ipaddress.ip_address(payload[24:28]))
        elif family == socket.AF_INET6:
            source = str(ipaddress.ip_address(payload[8:24]))
            destination = str(ipaddress.ip_address(payload[24:40]))
        else:
            continue
        ifindex = struct.unpack_from("=I", payload, 40)[0]
        cookie = struct.unpack_from("=II", payload, 44)
        uid, inode = struct.unpack_from("=II", payload, 64)

        bytes_acked = bytes_received = None
        attr_offset = INET_DIAG_MSG_SIZE
        while attr_offset + 4 <= len(payload):
            attr_len, attr_type = struct.unpack_from("=HH", payload, attr_offset)
            if attr_len < 4 or attr_offset + attr_len > len(payload):
                break
            value = payload[attr_offset + 4:attr_offset + attr_len]
            if attr_type == INET_DIAG_INFO:
                bytes_acked, bytes_received = _decode_tcp_info(value)
            attr_offset += (attr_len + 3) & ~3

        records.append({
            "family": family,
            "protocol": None,
            "state": TCP_STATES.get(state, f"STATE_{state}"),
            "local_ip": source,
            "local_port": sport,
            "remote_ip": destination,
            "remote_port": dport,
            "ifindex": ifindex,
            "cookie": cookie,
            "uid": uid,
            "inode": inode,
            "bytes_acked": bytes_acked,
            "bytes_received": bytes_received,
            "rqueue": struct.unpack_from("=I", payload, 56)[0],
            "wqueue": struct.unpack_from("=I", payload, 60)[0],
        })
    return records, done


def _dump_sockets(family: int, protocol: int, sequence: int) -> list[dict]:
    request = struct.pack("=BBBBI", family, protocol, TCP_INFO_EXT if protocol == socket.IPPROTO_TCP else 0, 0, 0xFFFFFFFF)
    request += struct.pack("=HH", 0, 0) + b"\0" * 36 + struct.pack("=II", 0xFFFFFFFF, 0xFFFFFFFF)
    header = struct.pack("=IHHII", 16 + len(request), SOCK_DIAG_BY_FAMILY, NLM_F_REQUEST | NLM_F_DUMP, sequence, 0)
    records = []
    with socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, NETLINK_SOCK_DIAG) as netlink:
        netlink.bind((0, 0))
        netlink.settimeout(2.0)
        netlink.send(header + request)
        while True:
            datagram = netlink.recv(1 << 20)
            batch, done = parse_diag_datagram(datagram, sequence)
            for record in batch:
                record["protocol"] = protocol
            records.extend(batch)
            if done:
                return records


def _process_owners() -> dict[int, dict]:
    owners = {}
    try:
        process_entries = os.scandir("/proc")
    except OSError:
        return owners
    with process_entries:
        for entry in process_entries:
            if not entry.name.isdecimal():
                continue
            pid = int(entry.name)
            proc_path = Path("/proc") / entry.name
            try:
                comm = (proc_path / "comm").read_text().strip()
                exe = os.readlink(proc_path / "exe")
                uid = proc_path.stat().st_uid
                fd_entries = os.scandir(proc_path / "fd")
            except (OSError, ProcessLookupError, PermissionError):
                continue
            details = {"pid": pid, "app": comm or Path(exe).name, "exe": exe, "uid": uid}
            with fd_entries:
                for fd in fd_entries:
                    try:
                        target = os.readlink(fd.path)
                    except OSError:
                        continue
                    if target.startswith("socket:[") and target.endswith("]"):
                        try:
                            owners[int(target[8:-1])] = details
                        except ValueError:
                            pass
    return owners


def _service_name(port: int, protocol: int) -> str:
    name = "tcp" if protocol == socket.IPPROTO_TCP else "udp"
    try:
        return socket.getservbyport(port, name).upper()
    except OSError:
        return f"PORT {port}"


def _direction(record: dict, listeners: set[tuple]) -> str:
    protocol = record["protocol"]
    state = record["state"]
    try:
        if ipaddress.ip_address(record["remote_ip"]).is_loopback:
            return "Local"
    except ValueError:
        pass
    if protocol == socket.IPPROTO_TCP:
        if state == "LISTEN":
            return "Listening"
        if state == "SYN_RECV":
            return "Incoming"
        if state == "SYN_SENT":
            return "Outgoing"
        if record["remote_port"]:
            local = (record["family"], protocol, record["local_ip"], record["local_port"])
            wildcard = (record["family"], protocol, "::" if record["family"] == socket.AF_INET6 else "0.0.0.0", record["local_port"])
            return "Incoming" if local in listeners or wildcard in listeners else "Outgoing"
        return "Unknown"
    if record["remote_port"] == 0:
        return "Listening"
    local = (record["family"], protocol, record["local_ip"], record["local_port"])
    wildcard = (record["family"], protocol, "::" if record["family"] == socket.AF_INET6 else "0.0.0.0", record["local_port"])
    if local in listeners or wildcard in listeners:
        return "Unknown"
    return "Outgoing"


class ReadOnlyCollector:
    """Collect a host network-namespace snapshot without changing system state."""

    def __init__(self):
        self.sequence = 1
        self.previous = {}
        self.previous_time = None
        self.previous_interfaces = {}
        self.owners = {}
        self.owners_sampled_at = 0.0

    def _socket_records(self) -> list[dict]:
        records = []
        for family in (socket.AF_INET, socket.AF_INET6):
            for protocol in (socket.IPPROTO_TCP, socket.IPPROTO_UDP):
                records.extend(_dump_sockets(family, protocol, self.sequence))
                self.sequence += 1
        return records

    @staticmethod
    def _interface_counters() -> dict[str, tuple[int, int]]:
        result = {}
        for interface in Path("/sys/class/net").iterdir():
            if interface.name == "lo":
                continue
            try:
                rx = int((interface / "statistics/rx_bytes").read_text())
                tx = int((interface / "statistics/tx_bytes").read_text())
            except (OSError, ValueError):
                continue
            result[interface.name] = (rx, tx)
        return result

    def snapshot(self) -> dict:
        now = time.monotonic()
        records = self._socket_records()
        if now - self.owners_sampled_at >= 5.0:
            self.owners = _process_owners()
            self.owners_sampled_at = now
        owners = self.owners
        listeners = {
            (r["family"], r["protocol"], r["local_ip"], r["local_port"])
            for r in records
            if r["state"] == "LISTEN" or (r["protocol"] == socket.IPPROTO_UDP and not r["remote_port"])
        }
        elapsed = now - self.previous_time if self.previous_time is not None else 0
        active_keys = set()
        connections = []
        for record in records:
            owner = owners.get(record["inode"], {"pid": None, "app": "Unknown process", "exe": "Unknown", "uid": record["uid"]})
            key = (record["family"], record["protocol"], record["local_ip"], record["local_port"], record["remote_ip"], record["remote_port"], record["cookie"])
            active_keys.add(key)
            old = self.previous.get(key, {})
            tx_rate = rx_rate = None
            if elapsed > 0 and record["bytes_acked"] is not None and old.get("bytes_acked") is not None:
                tx_rate = max(0, record["bytes_acked"] - old["bytes_acked"]) / elapsed
                rx_rate = max(0, record["bytes_received"] - old["bytes_received"]) / elapsed
            self.previous[key] = {"bytes_acked": record["bytes_acked"], "bytes_received": record["bytes_received"]}
            direction = _direction(record, listeners)
            service_port = record["local_port"] if direction == "Incoming" else (record["remote_port"] or record["local_port"])
            service = "Listening service" if direction == "Listening" else _service_name(service_port, record["protocol"])
            local_address = f"[{record['local_ip']}]:{record['local_port']}" if record["family"] == socket.AF_INET6 else f"{record['local_ip']}:{record['local_port']}"
            remote_address = f"[{record['remote_ip']}]:{record['remote_port']}" if record["family"] == socket.AF_INET6 else f"{record['remote_ip']}:{record['remote_port']}"
            rate = None
            if tx_rate is not None and rx_rate is not None:
                rate = tx_rate + rx_rate
            connections.append({
                **record,
                "id": repr(key),
                "app": owner["app"],
                "pid": owner["pid"],
                "exe": owner["exe"],
                "uid": owner["uid"],
                "direction": direction,
                "service": service,
                "domain": record["remote_ip"] if record["remote_port"] else record["local_ip"],
                "address": f"{local_address} → {remote_address}" if record["remote_port"] else local_address,
                "protocol_name": "TCP" if record["protocol"] == socket.IPPROTO_TCP else "UDP",
                "protocol": "TCP" if record["protocol"] == socket.IPPROTO_TCP else "UDP",
                "state": record["state"],
                "traffic_bytes_s": rate,
                "traffic": _format_rate(rate),
                "sent": _format_bytes(record["bytes_acked"]),
                "received": _format_bytes(record["bytes_received"]),
                "location": _location_label(record["remote_ip"] if record["remote_port"] else record["local_ip"]),
                "provider": f"UID {owner['uid']} · PID {owner['pid']}" if owner["pid"] else f"UID {owner['uid']} · process unavailable",
                "latency": "Unknown",
                "position": (0.5, 0.5),
            })
        self.previous = {key: self.previous[key] for key in active_keys}
        interfaces = self._interface_counters()
        interface_rate = {"rx_bytes_s": None, "tx_bytes_s": None}
        if elapsed > 0:
            interface_rate["rx_bytes_s"] = sum(max(0, v[0] - self.previous_interfaces.get(k, v)[0]) for k, v in interfaces.items()) / elapsed
            interface_rate["tx_bytes_s"] = sum(max(0, v[1] - self.previous_interfaces.get(k, v)[1]) for k, v in interfaces.items()) / elapsed
        self.previous_interfaces = interfaces
        self.previous_time = now
        connections.sort(key=lambda item: (item["direction"] == "Listening", item["app"].lower(), item["remote_ip"]))
        for index, connection in enumerate(connections):
            angle = (math.tau * index / max(len(connections), 1)) - math.pi / 2
            connection["position"] = (0.5 + 0.42 * math.cos(angle), 0.5 + 0.42 * math.sin(angle))
            connection["active"] = connection["direction"] != "Listening" and connection["state"] not in {"CLOSE", "TIME_WAIT", "BOUND_INACTIVE"}
            connection["has_remote"] = bool(connection["remote_port"])
        return {"connections": connections, "interfaces": interface_rate, "sampled_at": now}


def _format_rate(value: float | None) -> str:
    if value is None:
        return "Unknown rate"
    units = ("B/s", "KB/s", "MB/s", "GB/s")
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{value:.1f} {unit}"
        value /= 1024
    return "Unknown rate"


def _location_label(address: str) -> str:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return "Unknown address"
    if ip.is_loopback:
        return "Localhost"
    if ip.is_unspecified:
        return "All local interfaces"
    if ip.is_link_local:
        return "Link-local network"
    if ip.is_private:
        return "Private network"
    return "Unknown (offline location database not configured)"


def _format_bytes(value: int | None) -> str:
    if value is None:
        return "Unknown"
    units = ("B", "KB", "MB", "GB", "TB")
    amount = float(value)
    for unit in units:
        if amount < 1024 or unit == units[-1]:
            return f"{amount:.1f} {unit}"
        amount /= 1024
    return "Unknown"
