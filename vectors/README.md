# Test vectors

Use these JSON files to check that your client builds and reads FDT messages the same way the SDK's clients do.

The FDT (Force Data Terminal) is the box the force plates connect to. A host (a computer or phone) talks to it over the host link: USB or Bluetooth. A test vector is one **case**: an input and the exact output a client must produce from it. A client conforms when it passes every case in every file. If you write a client in another language, these files are your finish line.

Which SDK client runs which files:

- Python: all of them.
- TypeScript: all but the clock map. It maps no clocks itself: its `LslRelay` hands that to the Python relay.
- MATLAB toolbox: the checksum, stream, vocabulary, sync and clock-map files, the parts it uses.
- C++: all but the clock map, which it does not use.

The [conformance matrix](../CONFORMANCE.md) records which client reads which file.

![The 24-byte stream frame, byte by byte](../site/public/diagrams/frame.svg)

## Files

"Anchors" and "Derived" are the two kinds of case, explained below.

| File | Cases | Anchors | Derived | Covers |
| --- | ---: | ---: | ---: | --- |
| `crc16.json` | 6 | 2 | 4 | the CRC-16/CCITT-FALSE checksum, low byte stored first |
| `host_frames.json` | 24 | 9 | 15 | host-to-FDT frames: encode, how the FDT splits incoming bytes into messages, decode, NACKs (the FDT's error replies) |
| `stream_frames.json` | 13 | 6 | 7 | the 24-byte stream frame, including bad CRC and bad header |
| `status.json` | 6 | 1 | 5 | replies to the status command GET_STATUS: the 85-byte class and the 86-byte record, one record per plate |
| `ota_frames.json` | 4 | 2 | 2 | the firmware version request GET_FW_VERSION and its replies, the STOP frame that the Bluetooth bridge sends |
| **byte-level total** | **53** | **20** | **33** | |
| `vocabulary.json` | 7 | | | frames in; the samples, gaps (missing samples) and events every client must make of them ([chapter 19](../docs/19-vocabulary-and-units.md)) |
| `clock_map.json` | 3 | | | pairs of FDT time and arrival time in; the time on the Lab Streaming Layer (LSL) clock that every client must give each sample ([chapter 22](../docs/22-lsl-and-sync.md)) |

Two more reference files:

- `sync_events.json` holds the sync event frames and GET_SYNC_MODE replies of firmware with the sync jack, written by the firmware's own encoder. The Python, TypeScript and MATLAB tests read the same file from `python/tests/fixtures/sync_events.json`, the C++ tests read this copy, and all four pass it.
- `python/tests/fixtures/k5_c3d_cop.json` lives with the Python tests. It holds the centre of pressure that a C3D reader must find in a file this SDK writes.

`clock_map.json`, like `vocabulary.json`, is computed from a written rule and not from any client. The [clock map generator](../tools/gen_clock_map_vectors.py) maps the pairs by the method in [chapter 22](../docs/22-lsl-and-sync.md) (section "Clock mapping, exactly"). Its cases cover:

- the warm-up,
- clock drift with jitter and stalls,
- a sliding window with a measured latency,
- a tie that only the first-pair rule resolves.

Host times must match within 1e-9 s.

## Kinds of case

In the byte-level files (the first five in the table), every case has one of two kinds:

- **anchor**: a value from outside the SDK. Bytes captured from a real FDT, or a published check value (the CRC-16/CCITT-FALSE of ASCII `123456789` is `0x29B1`). An anchor is never typed by hand.
- **derived**: computed by a generator from the frame layouts and rules in the firmware source, never by a client. Cases with chosen inputs (a sample with readings 1234, -5678, ...) check that encoding and decoding the layout and the CRC give back the same values. The inputs are recorded in the case.

`vocabulary.json` is different. Its expected values are computed by the [vocabulary vector generator](../tools/gen_vocabulary_vectors.py) from the formulas in the [names and units definition](../contracts/vocabulary.v1.json), not from any client. Its six `combine` cases are for clients that add two plates up. They start from the feet on the plates (place, push, twist), and what is expected is what one large plate under both feet would send.

## Case format

The byte-level files and `sync_events.json` have exactly these top-level keys, in this order: `schema` (`movetrics-fdt-vectors/1`), `file`, `description`, `cases`. Each of their cases starts with `id` (kebab-case, unique across all files), `kind` (`anchor` or `derived`), `description` and `source`, then the fields of its file.

`vocabulary.json` and `clock_map.json` have other keys. Each has a top-level `rules` text that says how to run its cases.

- Hex fields end in `_hex`, lowercase, no spaces; an empty payload is `""`. `rx_messages_hex` is a list of them.
- Command bytes written as text are two hex digits, for example `22`. Byte values in `fields`, `field_offsets` and `crc_covers` are decimal integers. `0x` appears only in `description`.

Field names that end in `_hex` hold bytes written as hex text. Fields by file:

- `crc16.json`: `input_hex`, `crc_hex`, `stored_hex` (the two bytes on the wire, low byte first), and `frame_hex` where a whole frame is shown.
- `host_frames.json`: encode cases (build a frame from a request) have `command`, `address_hex`, `destination_hex`, `payload_hex` and `expect_frame_hex`; the one refused request has `expect_frame_hex: null`, `expect_error` and `would_be_frame_hex`. Decode cases (read a frame) have `frame_hex`, `rx_messages_hex` (the messages the FDT gets after it splits the incoming bytes, in order) and `expect` with `valid`, `command`, `payload_hex` and `device_reply` (`{"nack_code": n}`, `{"reply": "command_reply"}` or `{"reply": "none", "reason": ...}`).
- `stream_frames.json` (the 24-byte frames that carry the data): anchors have `frame_hex` and `expect` (`valid`, `command`). Derived decodes have `expect.fields` (`platform_address`, `commandCode`, `timeStamp`, `forceX` ... `momentZ`). Negative cases have `expect.valid: false` and `expect.reason` (`crc_mismatch` or `bad_header`). The encode case has `expect_frame_hex`.
- `status.json`: `frame_hex`, `expect_length_class` (`85`, `86`, `86x3`), `fields`, and `expect`. The three-record reply has `records`, one object per 86-byte record.
- `ota_frames.json`: `frame_hex`, `crc_stored_hex`, `crc_covers` (`first` and `last` byte index, inclusive), `fields` where the frame has a layout, and `expect`.

## Things a client must get right

- **Drop placeholder frames.** Stream frames with stamp 0 (the FDT's clock value) at the start of a stream are placeholders, not measurements ([chapter 05](../docs/05-measurement-stream.md)).
- **Expect one status record per plate.** A GET_STATUS reply is a general record followed by one record per plate, so a full reply is 86 × (1 + plates) bytes. Some older readers accept only 85 bytes; the vectors say which form each case is.
- **Refuse requests that contain `04 04` too early.** `04 04` marks the end of a message, and the FDT cuts the incoming bytes at the first one. A request with `04 04` before its end therefore cannot be sent. Example: GET_STATUS to address `FF`/`FF`, whose checksum bytes complete a `04 04` too early; `host_frames.json` records this refusal.

## What is not covered

- **Physical units and calibration.** The byte-level vectors hold wire integers, the numbers exactly as the FDT sends them. Units, signs and the centre of pressure belong to the shared vocabulary ([chapter 19](../docs/19-vocabulary-and-units.md), `vocabulary.json`).
- **Commands the clients do not send** (firmware update, calibration, the plate bus inside the FDT) have no public vectors.
