# ADR 0002: Add an unprivileged read-only socket collector

- **Status:** Accepted for the experimental first live view
- **Date:** 2026-12-03

## Context

The visual prototype needs to show workstation activity without changing the network or running the entire desktop UI as root. The user selected a normal-user interface with a narrowly scoped privileged helper for any future blocking action. Initial monitoring should cover outbound and inbound traffic and listening services.

## Decision

Use Linux `NETLINK_SOCK_DIAG` directly from the unprivileged process to dump TCP and UDP sockets for IPv4 and IPv6. Use kernel socket inode/UID metadata and best-effort `/proc/<pid>/fd` matching to attribute sockets. Request TCP diagnostic information for payload counters and use sysfs interface counters for whole-interface rates. Run collection in one background worker, sampling every five seconds in compact mode and every second in the expanded view.

Represent missing ownership, UDP socket speed, location, and route data as unknown. Treat inferred direction and TCP payload rates as estimates. Group duplicate map endpoints while retaining individual sockets in the list. Keep all network-changing behavior out of this collector.

## Alternatives considered

- **Parse `ss` output:** Rejected for the collector because it creates a subprocess and depends on formatted text. `ss` remains a useful workstation cross-check.
- **Parse `/proc/net/*`:** Retain only as a possible restricted-environment fallback; it requires text decoding and does not provide the same per-socket TCP diagnostic counters.
- **Packet capture or eBPF:** Deferred. These add privilege, lifecycle, and measurement complexity, especially for UDP byte attribution.
- **Run the whole application as root:** Rejected; unnecessary for initial socket monitoring and too broad for a desktop UI.

## Consequences

- TCP/UDP monitoring works without elevated privileges but process details may be incomplete.
- Per-socket rate estimates exist only for TCP; UDP uses unknown while interface counters remain available.
- Polling can miss short-lived sockets, and the active network namespace is the only namespace covered.
- Offline GeoIP/ASN, explicit DNS lookups, route tracing, history, and app-wide blocking remain separate work.
- This ADR covers an experimental first implementation, not a production support promise. Accuracy, performance, privacy, and Kali/Xfce tray behavior still require workstation validation.
