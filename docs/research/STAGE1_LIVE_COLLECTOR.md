# Stage 1: Live socket collector findings

**Date:** 2026-12-03  
**Status:** Initial implementation; workstation validation remains open  
**Environment observed:** Kali GNU/Linux Rolling, Linux `7.2.15+kali-amd64`, Xfce panel `4.20.8`, cgroup v2 (`cgroup2`)

## Scope implemented

The UI now receives a live, read-only snapshot from Linux `NETLINK_SOCK_DIAG` for TCP and UDP in `AF_INET` and `AF_INET6`. The collector reads endpoint/state/UID/inode fields from kernel replies, requests TCP `INET_DIAG_INFO`, matches readable socket file descriptors under `/proc`, and samples interface byte counters from sysfs. It runs in one background worker so netlink queries and `/proc` traversal do not execute in the GTK event loop.

The compact window is sampled every five seconds; the expanded map is sampled every second. A single worker prevents overlapping snapshots. Process-to-inode matching is refreshed every five seconds to limit `/proc` traversal. Map markers group sockets that share a direction, protocol, and endpoint; the sidebar continues to show individual sockets. The map omits loopback-only endpoints and listening sockets, while the list retains them. Redraw animation is paced at 15 frames per second.

No root access is requested. The collector does not send probes, resolve DNS, change routes, close sockets, or modify firewall state.

## Observed and explicit limits

- Process identity is best-effort. The current user cannot read every process's file descriptors or executable path; the UI must preserve unknown attribution instead of implying absence of an owner.
- Per-socket counters are available only for TCP. The displayed TCP rates derive from deltas in `bytes_acked` and `bytes_received`; UDP rates remain unknown.
- Whole-interface RX/TX currently sums readable non-loopback interfaces. A physical interface and its tunnel can count the same traffic, so this is an estimate and can double-count.
- Direction is inferred. TCP listener matches give useful evidence; UDP has no handshake and remains ambiguous in some cases.
- The current scan covers the active network namespace. It can miss very short-lived sockets between one-second samples.
- Location, provider, DNS names, routes/hops, connection history, and application blocking are not implemented.
- An IP endpoint is not classified as safe or malicious. Results provide investigative context only.

## Local checks performed

- Parsed handcrafted IPv4 and IPv6 `inet_diag_msg` data, including the `BOUND_INACTIVE` state and dump terminator.
- Ran the collector twice against the local kernel. It returned socket rows and process identities where accessible; the first rate sample was unknown and later interface counters were available.
- Ran a headless GTK launch and inspected compact and expanded windows. GTK remained responsive during collection. The headless X server emitted expected software-rendering and legacy GTK3 tray deprecation warnings.
- Ran parser, map, sample-fixture, and GTK snapshot tests. This verifies code paths, not endpoint completeness or counter accuracy.

## Next verification on the workstation

1. Compare IPv4/IPv6 TCP/UDP counts and endpoints against `ss -tunap` while sockets remain open.
2. Start a local TCP listener and client; verify accepted sockets are reported as incoming and the listener as listening.
3. Generate known TCP upload/download and UDP traffic. Confirm TCP byte deltas move in the expected direction and UDP per-socket speed remains unknown.
4. Compare process attribution for current-user and system processes. Confirm unreadable owners show UID plus unknown process fields.
5. Compare interface counters with `ip -s link`, especially when VPN/tunnel interfaces are active, and refine aggregation before presenting a single total as authoritative.
6. Record CPU and memory during compact and expanded sampling with a large socket table.

No real endpoint IPs, packet captures, or workstation traffic samples should be committed to the repository.
