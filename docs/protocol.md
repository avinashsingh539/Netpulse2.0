# NetPulse Agent Report Protocol (v1)

The agent sends a JSON report to `POST /api/v1/reports` with the `X-Agent-Token` header.

## Top-level fields
- `agent_id`: stable computer identifier, such as `PC-LAB-02`.
- `timestamp`: UTC timestamp for the sample.
- `interfaces`: independent interface observations. `type` is `ethernet`, `wifi`, `virtual`, or `other`; `link_status` is `up`, `down`, or `unknown`.
- `connectivity`: system DNS result, selected primary interface, and internet status. Internet status remains `not_verified` until an explicit external-target check is implemented.
- `network` and `metrics`: compatibility fields summarizing the selected primary interface for earlier API clients.

## Interpretation cautions
- Link-up is not proof that the gateway or internet is reachable.
- Failed ping is not proof of a cable fault; ICMP may be filtered.
- DNS resolution currently uses the operating system's resolver and does not guarantee that a specific interface's DNS server was tested independently.
- Virtual adapters are reported for visibility but should not be treated as physical college LAN interfaces.
- A missing heartbeat means no report reached the server; it does not prove the computer is powered off.
