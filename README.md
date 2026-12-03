<div align="center">

# VISUALIZE

### Understand what your Linux system is connected to.

A GTK4 network investigation tool for inspecting live sockets, their owning processes where available, and the system's traffic in a clear dark interface.

![Work in progress](https://img.shields.io/badge/status-early%20development-f0ad4e?style=for-the-badge)
![Linux](https://img.shields.io/badge/target-Linux-5577cc?style=for-the-badge&logo=linux&logoColor=white)

**The current branch combines an experimental read-only collector with a GTK4 investigation workspace.**

</div>

---

## What works now

- Reads TCP and UDP socket state for IPv4 and IPv6 through Linux `NETLINK_SOCK_DIAG`.
- Shows local and remote endpoints, direction estimates, state, and process information when `/proc` access permits.
- Measures whole-interface byte rates. TCP socket counters may provide per-socket rates after a second sample; UDP per-socket rates are shown as unknown.
- Keeps collection work off the GTK event loop. The compact view polls less often than the expanded map, and map animation is capped at about 6 frames per second in the compact widget and 15 in the investigator; empty maps do not animate.
- Groups repeated remote endpoints in the map. Loopback-only sockets and listeners remain in the full socket list but are not map markers.
- Uses a virtualized `GtkColumnView` with sortable columns, global search, and an evidence-only filter; resizable splitters separate the table, topology/hop area, and inspector.
- Provides a compact tray summary, a header activity popover, a local evidence section, TCP rate sparklines, and JSON audit snapshot export.
- Registers the Xfce panel item as a StatusNotifierItem over session D-Bus and ships its icon under the hicolor hierarchy.
- Does not change routes, firewall rules, sockets, or traffic. No root privileges are requested.

This is early-stage software, not a malware detector. Process ownership, direction, route, and location can be unavailable or ambiguous. Geographic Shumate maps, route traces, trust persistence, external lookups, and app blocking are not implemented; those controls remain visibly disabled. A visible connection is evidence to investigate, not a verdict about whether it is safe.

## Widget preview

The tray opens a compact connection radar. Select a node for its endpoint preview, then open the investigator for the complete socket table and process details. Receive/send history uses collected interface samples; unavailable counters stay unknown.

<img src="docs/testing/v1/widget-futuristic-demo.png" alt="VISUALIZE compact connection radar with demo IPv6 endpoints, direction counters and unknown rate cards" width="380" />

*Demo data using documentation addresses. [Visual review and checks](docs/testing/v1/VISUAL_REVIEW.md).*

## Run from source

On Kali/Debian, install GTK and Python bindings:

```sh
sudo apt install python3 python3-gi python3-cairo gir1.2-gtk-4.0
```

Run from the repository root:

```sh
PYTHONPATH=src /usr/bin/python3 -m visualize
```

The desktop UI runs as the current user. Some system processes may appear with unknown process details because their `/proc` entries are not readable. The panel bridge registers a StatusNotifierItem over the session D-Bus; Xfce's Status Tray plugin must be enabled to display it.

## Checks

```sh
xvfb-run -a env PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -v
```

The unit suite includes handcrafted netlink parser cases, filter/model checks, and UI snapshot rendering. A workstation smoke check should compare displayed endpoints with `ss -tunap` while generating known TCP and UDP activity. Xfce panel rendering still needs testing in a real Kali session with Status Tray enabled.

## Direction and measurement limits

- TCP listener sockets are shown as listening services. TCP direction is inferred by matching active flows against local listener endpoints.
- UDP has no connection handshake; connected and bound UDP sockets do not always reveal intent. Ambiguous cases should be treated cautiously.
- Socket ownership is mapped by matching kernel socket inodes to readable `/proc/<pid>/fd` entries. Unreadable or exited processes can remain unknown.
- TCP `bytes_acked` and `bytes_received` are payload counters, not interface wire totals. UDP per-socket rates are unavailable from this collector.
- Whole-interface rates currently sum non-loopback interfaces. Tunnel and physical-interface counters can overlap, so the total may double-count traffic on some configurations.
- DNS names, public IP geolocation, ASN, and traceroute hops are deliberately not inferred or queried yet. The UI says unknown until local enrichment and explicit online lookup behavior are implemented.
- Collection covers the active network namespace only. Short-lived sockets may start and close between samples.

## Roadmap

See [the research plan](docs/RESEARCH_PLAN.md), [the implementation roadmap](docs/ROADMAP.md), and [initial findings](docs/research/INITIAL_FINDINGS.md). Upcoming work is to validate the collector on Kali/Xfce, refine evidence and uncertainty display, add local offline context, and design automatic route tracing. App-wide blocking is a separate future milestone requiring a narrowly scoped privileged helper and explicit confirmation; it is not implemented here.

## Development

Read [CONTRIBUTING.md](CONTRIBUTING.md) before proposing code or research changes. The `research` and `testing` branches preserve project findings and test artifacts.
