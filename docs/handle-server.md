# Turbo handle server

A replacement for the CNRI Handle.Net server (Java) with the DSpace plugin
`org.dspace.handle.HandlePlugin`, i.e. the `handle` service of the dspace-iplweb
stack. It resolves the repository's handles for the whole world
(`hdl.handle.net/<prefix>/<n>`).

    uv run python manage.py serwer_handle

One asyncio process serves what the site record announces: the Handle protocol
over UDP and TCP (2641) and HTTP (8000: binary messages, JSON `/api/handles/…`,
the `/<handle>` redirect).

## Compatibility

Responses are byte-for-byte identical to the CNRI 9.3.2 server (same key
directory, same database), including the RSA signature:

- `tests/test_handle_parytet.py`: 52 scenarios over UDP and TCP (existing,
  unknown, foreign prefix, `0.NA/…`, type and index filters, request digest,
  signature, protocol versions 2.1–2.11, sessions, UTF-8) plus site info.
  Requires a running CNRI server: `TURBO_HANDLE_WZORZEC=host:port`
  and `TURBO_HANDLE_TURBO=host:port`.
- `tests/test_handle_protokol.py`: the same responses recorded from CNRI,
  without the network.
- Checked by hand: the CNRI library (`net.handle.hdllib.HandleResolver`)
  resolves through Turbo over UDP, TCP and HTTP and verifies the signatures;
  JSON `/api/handles/…` and the redirect are identical to CNRI.

Reproduced behaviour of the CNRI server with the DSpace plugin:

| Case | Response |
|---|---|
| handle is in the `handle` table | RC 1, one URL value: index 100, TTL 100, `<DSPACE_UI_URL>/handle/<handle>` |
| our prefix, no such handle | RC 100 |
| foreign prefix (including `0.NA/…`) | RC 301 "That prefix doesn't live here" |
| type/index filters | ignored (the plugin ignores them too) |
| session id ≠ 0 | RC 500 (we do not set up sessions) |
| administrative operations | RC 5: **a difference**, CNRI asks for authentication; the DSpace plugin does not write anyway |

## Performance (2026-12-05, demo, UDP)

| | CNRI | Turbo |
|---|---|---|
| 1 request at a time | ~3,200 resp/s, p50 0.3 ms | ~7,800 resp/s, p50 0.1 ms |
| 32 at a time | 70–90 resp/s, 13–18% unanswered | ~67,000 resp/s, 0 lost |
| 32 at a time, signed | ~70 resp/s | ~5,700 resp/s (RSA, one core) |
| Memory | ~990 MB | ~70 MB |

Turbo: a query using the `handle` index, the result cached in memory (hits
5 min, misses 10 s, so a new handle works after 10 s at the latest), a fixed
connection pool. CNRI ran in a container, Turbo on the host. The CNRI collapse
under parallel traffic needs a separate investigation (with sequential traffic
it is fast).

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `TURBO_HANDLE_DIR` | `/dspace/handle-server` | the CNRI server directory: `privkey.bin`, `siteinfo.json` (or `siteinfo.bin`); read-only |
| `DSPACE_UI_URL` | `TURBO_PANEL_URL` | `dspace.ui.url` |
| `DSPACE_HANDLE_PREFIX` | `123456789` | `handle.prefix` |
| `DSPACE_HANDLE_ADDITIONAL_PREFIXES` | — | `handle.additional.prefixes`, comma-separated |
| `TURBO_HANDLE_BIND` / `TURBO_HANDLE_PORT` / `TURBO_HANDLE_HTTP_PORT` | `0.0.0.0` / 2641 / 8000 | where to listen (`--port-http 0` disables HTTP) |

The keys and the site record are the same as for CNRI, so switching over does
not require registering anything with handle.net. `privkey.bin` must have no
passphrase (that is how `make-handle-config` generates it). Supported keys:
RSA (CRT) and DSA.

## Deployment

Instead of the stack's `handle` service: the same Turbo image with the command
`python manage.py serwer_handle`, ports 2641/tcp+udp and 8000/tcp, the
`HANDLE_SERVER_DIR` directory mounted read-only at `/dspace/handle-server`.
To do in phase 4 (compose).
