# Widget and investigator layout

## Entry: compact map widget

The tray opens a compact network activity window. Content follows one scan order:

1. Network title and default route interface.
2. Separate outgoing, incoming and listening counters.
3. A topology map centered on this system. Display at most 12 remote endpoint groups and show the total endpoint count. The full inventory remains available in the investigator.
4. Selected endpoint preview with application, protocol and direction. Selecting a node keeps the widget open.
5. Separate receive and send cards, explicitly covering all monitored interfaces.
6. Monitoring/helper status and one primary action: Open investigator.

Cyan denotes outgoing links; amber denotes incoming links. The topology is not a geographic or traceroute map. Missing measurements say unknown rather than zero.

## Expansion: investigation workspace

The full window places search and evidence filtering directly above the connection table. Direction, protocol, application, remote endpoint and RX/TX rates appear first. Local endpoints and lifecycle times remain accessible by horizontal scrolling. Columns can be resized and sorted.

A topology and route status sit below the table. A separate inspector presents labels above selectable, wrapping values so executable paths and IPv6 addresses remain readable. Returning from the main window brings back the compact widget.

## Following milestones

- Add application/endpoint grouping and persistent local trust settings.
- Add local MMDB enrichment and geographic display with no tile requests by default.
- Implement the bounded two-worker trace queue and 15-minute active-destination refresh.
- Add explicit external-lookup disclosure dialogs when lookup providers are implemented.
- Implement and validate the privileged helper before enabling app blocking.

## Review criteria

Check the compact view at its default size and the investigator at 1280×900. Verify node selection stays compact, expansion preserves selection, long values wrap, unknown rates remain explicit, and counts and whole-interface speeds have distinct labels. Keep live IP screenshots out of the public repository.
