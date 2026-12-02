# Conformance matrix

Written by `tools/conformance.py` on 2026-12-02. A client conforms to a file when its tests read the file and pass. "not wired" means the client's tests do not read that file yet: it may still decode those bytes, but nothing checks it against the shared vectors.

| Client | Suite | Result |
|---|---|---|
| Python | ran here | passed (Ran 348 tests in 25.016s OK (skipped=4)) |
| TypeScript | ran here | passed (215 pass, 0 fail) |
| MATLAB (Octave) | ran here | passed (75 checks) |

| File | Python | TypeScript | MATLAB (Octave) |
|---|---|---|---|
| `clock_map.json` | pass | not wired | pass |
| `crc16.json` | pass | pass | pass |
| `host_frames.json` | pass | pass | not wired |
| `ota_frames.json` | pass | pass | not wired |
| `status.json` | pass | pass | not wired |
| `stream_frames.json` | pass | pass | pass |
| `sync_events.json` | pass | pass | pass |
| `vocabulary.json` | pass | pass | pass |
| `k5_c3d_cop.json` | pass | not wired | not wired |

These suites check bytes and need no FDT. The Python client's runs on a real FDT are listed in [Why you can trust it](https://developers.movetrics.com/concepts/tested/).
