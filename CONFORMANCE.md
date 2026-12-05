# Conformance matrix

Written by `tools/conformance.py` on 2026-12-05. A client conforms to a file when its tests read the file and pass. "not wired" means the client's tests do not read that file yet: it may still decode those bytes, but nothing checks it against the shared vectors.

| Client | Suite | Result |
|---|---|---|
| Python | ran here | passed (Ran 368 tests in 29.569s OK (skipped=4)) |
| TypeScript | ran here | passed (215 pass, 0 fail) |
| MATLAB (Octave) | ran here | passed (72 checks) |
| C++ | ran here | passed (100% tests passed, 0 tests failed out of 4) |

| File | Python | TypeScript | MATLAB (Octave) | C++ |
|---|---|---|---|---|
| `clock_map.json` | pass | not wired | pass | not wired |
| `crc16.json` | pass | pass | pass | pass |
| `host_frames.json` | pass | pass | not wired | pass |
| `ota_frames.json` | pass | pass | not wired | pass |
| `status.json` | pass | pass | not wired | pass |
| `stream_frames.json` | pass | pass | pass | pass |
| `sync_events.json` | pass | pass | pass | pass |
| `vocabulary.json` | pass | pass | pass | pass |
| `k5_c3d_cop.json` | pass | not wired | not wired | not wired |

These suites check bytes and need no FDT. The Python client's runs on a real FDT are listed in [Why you can trust it](https://developers.movetrics.com/concepts/tested/).
