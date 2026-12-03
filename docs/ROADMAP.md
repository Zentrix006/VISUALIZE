# Roadmap

This roadmap is provisional. Stages are gated by research findings; dates and implementation choices are intentionally not set yet.

## Stage 0 — repository and project framing

- [x] Create project overview and development documentation.
- [x] Define a research-first workflow.
- [ ] Confirm primary users and first use cases.
- [ ] Choose a public project name and license.

## Stage 1 — product and platform research

- [x] Define first-use scope: outbound and inbound sockets plus listening services.
- [x] Review Linux data sources and permission requirements for the initial collector.
- [ ] Compare user workflows and visual models.
- [x] Write the initial permission boundary and control direction in research notes.
- [x] Record the first collector architecture as an ADR.

## Stage 2 — interaction prototype

- [x] Create a GTK4 visual prototype using synthetic data.
- [ ] Review connection discovery, detail, filtering, and accessibility.
- [ ] Validate whether the visual model communicates state and direction.

## Stage 3 — read-only Linux observation

- [x] Select the GTK4/Python stack and Kali/Xfce development baseline.
- [x] Implement an experimental collector with no network-changing actions.
- [x] Document known data gaps and platform boundaries.
- [x] Add parser and UI snapshot checks; workstation accuracy/resource validation remains open.

## Stage 4 — carefully scoped connection controls

- [x] Confirm the requested future behavior: block all network access for the owning app.
- [ ] Design the narrowest safe action and its permission boundary.
- [ ] Add confirmation, stale-state protection, error handling, and recovery guidance.
- [ ] Validate actions in an isolated environment before host use.

## Stage 5 — packaging and first release

- [ ] Select and document supported distributions and installation methods.
- [ ] Review accessibility, privacy, and security posture.
- [ ] Prepare user documentation and release notes.
- [ ] Publish only after support boundaries and limitations are clear.

## Current implementation note

The `feature/live-readonly-collector` branch replaces app-facing fixtures with read-only `NETLINK_SOCK_DIAG` collection for TCP/UDP over IPv4/IPv6. It does not implement route tracing, local GeoIP/ASN enrichment, history, or blocking. Tests exercise message parsing and UI snapshots, but do not establish collection accuracy under controlled workstation traffic. See [Stage 1 collector findings](research/STAGE1_LIVE_COLLECTOR.md) and [ADR 0002](adr/0002-read-only-socket-collector.md).
