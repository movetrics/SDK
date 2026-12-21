# Conformance matrix

This page shows which of the SDK's clients are checked against which shared test files (vectors: input bytes and the values expected from them), and whether they pass. A client is one SDK library, for one programming language.

Written by `tools/conformance.py` on 2026-12-21. A client conforms to a file when its tests read the file and pass.

## Test suites

| Client | Test suite | Result |
|---|---|---|
| Python | ran here | passed (Ran 375 tests in 28.438s OK (skipped=4)) |
| TypeScript | ran here | passed (215 pass, 0 fail) |
| MATLAB (Octave) | ran here | passed (73 checks) |
| C++ | ran here | passed (100% tests passed, 0 tests failed out of 4) |

## Test files

Each cell says what a client does with one test file:

- `pass` or `FAIL`: the client's tests read the file, and its test suite passed or failed.
- `wired, not run here`: the client's tests read the file, but were not run when this page was written.
- `not wired`: the client's tests do not read the file yet. The client may still decode those bytes, but nothing checks it against the shared vectors.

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

These test suites check bytes and need no FDT (Force Data Terminal, the box the force plates connect to). The Python client's runs on a real FDT are listed in [Why you can trust it](https://developers.movetrics.com/concepts/tested/).
