# Compact widget visual review

Date: 2026-12-03

## Design changes

- Scoped dark widget surfaces, brighter numeric values and restrained cyan accents.
- Separate cyan outgoing, amber incoming and lavender listener counters.
- Fine elliptical map guides, hexagonal endpoint nodes and corner markings.
- Selected endpoint preview stays inside the compact window.
- Separate receive/send histories use up to 48 actual samples. Unknown samples leave gaps; each history scales independently. No repeated sample is added when merely reopening the widget.
- Compact animation is capped at approximately 6 FPS; empty maps do not animate. Link particles indicate direction, not packet counts or measured speed.

The radar is a connection topology, not a geographic map, scanned network, or measured router path. The monitoring indicator does not certify security or full visibility.

## Review passes

1. Inspected the preceding widget with live traffic to identify the plain map treatment and weak visual grouping.
2. Rendered the new widget at its default 500-pixel width and inspected the map, counters, history cards and action hierarchy.
3. Resized to 460 pixels and selected a live endpoint; reviewed wrapping, alignment and the compact preview.
4. Rendered documentation IPv6 endpoints with a long process name and unknown rates. Verified the 12-of-15 endpoint caption and preserved selected endpoint after refresh.
5. Confirmed expansion opens the investigator with the selected socket and hides the compact window.

The committed screenshot is marked DEMO DATA and contains only documentation addresses. Live workstation screenshots remain outside the repository.

## Checks

- Existing unit suite: 12 tests passed.
- Separate GTK smoke assertions: endpoint cap, total count, unknown rates, no duplicate history samples on refresh, retained selected endpoint, compact selection, and expansion passed.
- Python compilation and whitespace checks passed.
- Existing system GTK theme warnings remain visible at startup. Real Xfce panel registration/rendering remains a separate workstation check.

These checks cover the current layout and interactions, not the unimplemented route tracing, online lookups, trust persistence or blocking helper.
