# Stage 2: Investigation workspace implementation

**Date:** 2026-12-03  
**Status:** First working pass; usability review remains open

## Implemented

- Replaced the app-facing socket list with a `Gio.ListStore` of GObject socket records wrapped by `Gtk.FilterListModel`, `Gtk.SortListModel`, and `Gtk.SingleSelection`, rendered through a virtualized `GtkColumnView`.
- Added sortable direction/state, protocol/family, local/remote endpoint, process, first/last seen, and transfer-rate columns. A global `Gtk.SearchEntry` searches the currently collected process and endpoint fields; “Evidence only” filters to explainable local signals.
- Reshaped the workspace with GTK4 `GtkPaned` splitters: connection table above a network-topology view and hop status, with a scrollable inspector on the right.
- Added a compact live summary, a header activity `GtkPopover`, default-route interface identification, and OUT/IN/LISTEN counts.
- Added per-connection TCP rate sparklines, cgroup v2 path and effective capability fields, plain-language local signals, and a local JSON audit snapshot save dialog.
- Replaced the deprecated GTK3 `Gtk.StatusIcon` bridge with a small D-Bus `org.kde.StatusNotifierItem` process and registered the project icon in the hicolor scalable hierarchy.
- Used `/proc/<pid>` directory file descriptors while resolving process socket inodes and retained process details per socket cookie while that socket remains present.

## Deliberately unavailable controls/data

Trust persistence, online reputation lookup, geographic `libshumate` mapping, automatic traceroute, closed-socket history, and the privileged cgroup/nftables helper are not implemented. Their controls are disabled or show unavailable status. The topology view is not a geographic map and does not imply route hops. The panel currently opens a compact GTK4 summary window; the main GTK4 window also has an activity popover. SNI registration was exercised against a local fake StatusNotifierWatcher, but rendering still needs verification in the user's real Xfce 4.20 panel.

## Verification performed

- Unit tests cover netlink parsing, direction/location labels, list model types, search filtering, evidence filtering, and map grouping.
- Headless GTK smoke checks rendered the compact summary and expanded three-pane view using the live collector.
- A local D-Bus watcher test confirmed the tray bridge registers `/StatusNotifierItem`.
- No internet lookup, route probe, firewall update, or socket close is performed by this UI milestone.

## Remaining review

Check window sizing at common screen resolutions, test keyboard and screen-reader navigation, verify panel activation and icon rendering on Kali/Xfce, check long IPv6 columns and large socket lists, and review JSON snapshot content for clarity before treating this as a stable investigation tool.
