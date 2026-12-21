# 15. Conformance and testing

How to check that a client or driver reads and sends the host protocol the way the FDT and the SDK do.

Public edition of the SDK specification. Statements are marked code (read in the firmware), measured (seen on a device) or vector (covered by the test vectors).

Read this chapter when you write your own client, change a reference client, or want to repeat the checks on an FDT (Force Data Terminal). The **host link** is the connection between the host (your computer or phone) and the FDT. A client **conforms** when it passes the checks of its level in Section 2.

This chapter says how to decide whether an implementation of the host link conforms to the FDT and to the SDK. The SDK clients are the [Python package](../python/), the [TypeScript client](../ts/), the [MATLAB client](../matlab/) and the [C++ client](../cpp/), version 0.4.2.

The protocol chapters describe firmware 1.2.8.0. Later firmware keeps the same frames and adds the capabilities listed in the [compatibility table](../COMPATIBILITY.md) (the stream rate, sleep, the sync modes).

Conformance has four levels:

- L0 covers framing and CRC (the checksum). L1 covers decoding of stream, status and version replies. Both run offline against the byte [test vectors](../vectors/).
- L2 covers the read-only commands and L3 the configuration commands. Both run on a real FDT that you control (Section 5).

Firmware update is out of scope for conformance. Section 6 lists the commands to run, and Section 7 says what was checked and how.

## 1. Reading rules

- Section 6 lists what you run.
- A result is given only for a check named in Section 7.
- The words pass and fail are used only for runs recorded in the [conformance results](../CONFORMANCE.md). That file records every client run against the vectors, which needs no hardware.
- The L2 and L3 run of the Python client on a real FDT is recorded in Section 7.

## 2. Conformance levels

**Table 2.1 Conformance levels**

| Level | What it checks | Inputs | Needs an FDT | Commands sent |
|---|---|---|---|---|
| L0 Framing and CRC | The request layout (`FE ED`, `pa`, `da`, command, payload, CRC, `04 04`), the reply header and end marker, CRC-16/CCITT-FALSE, and the rules for silently dropped requests and resynchronising (searching for the next frame header) in [Host commands](04-host-commands.md) Section 2 | `crc16.json`, and the framing cases of `host_frames.json` | No | None |
| L1 Decoding | The 24-byte stream frame; GET_STATUS replies in the forms of [Status, health and versions](06-status-health-versions.md) Section 6.5; the GET_FW_VERSION reply | `stream_frames.json`, `status.json`, and the version cases of `ota_frames.json` | No | None |
| L2 Read-only commands | GET_STATUS (0x22) and GET_FW_VERSION (0x23) sent to an FDT, with each reply decoded by the L1 decoders | No vector file; the reply bytes are kept for comparison with L1 | Yes, with approval | 0x22 and 0x23 |
| L3 Configuration commands | START_STREAM (0x01), STOP_STREAM (0x05), KEEP_ALIVE (0x26), SET_FILTER (0x1C, the stream rate) and, on firmware that has them, SET_SYNC_MODE and GET_SYNC_MODE (0x28, 0x29) sent to an FDT, with the conditions of Section 5 | No vector file for the commands; `sync_events.json` for the sync replies | Yes, with approval and the conditions of Section 5 | 0x01, 0x05, 0x1C, 0x26, 0x28 and 0x29 |

In these tables, `pa` is the platform (plate) address and `da` is the destination byte of a request. [Host commands](04-host-commands.md) Section 1 defines them.

The following are out of scope:

- firmware update (0x40 and its sub-commands);
- the FDT's internal pad bus (the link to the pads, the sensor boards inside the plates) and the pad bootloader, which are not part of the host protocol;
- the BLE (Bluetooth Low Energy) bridge firmware. [Transports](02-transports.md) describes the bridge only as far as a host sees it.

The status and version decoders are at L1 because they decode bytes and send nothing. That placement is a choice of this chapter. The GET_STATUS length rule that L1 applies is in [Status, health and versions](06-status-health-versions.md) Section 6.5.

## 3. Vector files

A test vector is a fixed input together with its expected result. Table 3.1 lists the byte-level [vector files](../vectors/) (schema `movetrics-fdt-vectors/1`), with their case counts. Each test suite runs every case of every file. The client, status, stream and frame tests also select named cases from the same files.

Each case is either an anchor or derived:

- An **anchor** comes from outside the SDK: a real capture or a published check value.
- A **derived** case is computed from layout constants in the firmware, or from a port of a firmware routine.

**Table 3.1 Vector files**

| File | Cases | Anchors | Derived | Level | Content |
|---|---|---|---|---|---|
| `crc16.json` | 6 | 2 | 4 | L0 | CRC-16/CCITT-FALSE values, including the check value of `123456789` |
| `host_frames.json` | 24 | 9 | 15 | L0 | Encoded START, STOP, KEEP_ALIVE, GET_STATUS and GET_FW_VERSION requests; an encoded GET_CURRENT_CONFIG request that the Python suite skips; the refusal of GET_STATUS to FF/FF (platform address FF, destination FF); decoding of replies and of input with a bad CRC, truncated bytes, a bad header or a split end marker |
| `stream_frames.json` | 13 | 6 | 7 | L1 | 24-byte stream frames, encoded and decoded |
| `status.json` | 6 | 1 | 5 | L1 | GET_STATUS: the 85-byte anchor, the 85-byte derived record, three 86-byte derived records, and the three-record reply of 258 bytes |
| `ota_frames.json` | 4 | 2 | 2 | L1 | The version probe and the 38-byte version reply (anchors), the bootloader version reply, which carries `BOOT-1.0.0.3` as the bootloader sends it, and the bridge STOP frame |
| Total | 53 | 20 | 33 | | |

A second kind of vector file, `vocabulary.json` (schema `movetrics-fdt-vocabulary-vectors/1`), lists input frames together with the samples, gaps (missing samples) and events that a client must produce from them. [`gen_vocabulary_vectors.py`](../tools/gen_vocabulary_vectors.py) generates it from the [contracts](../contracts/). [Vocabulary, units and frames](19-vocabulary-and-units.md) describes these names and units.

**Captures.** The anchors come from two recordings made with earlier firmware:

- a stream capture of 19,057 stream frames in 457,368 bytes;
- a 194-byte identification capture, which is the source of the anchors in `status.json` and `ota_frames.json`.

Neither capture is included in vectors/. No client test reads the stream capture.

## 4. Codes outside L2 and L3

Table 4.1 lists the command codes that neither L2 nor L3 covers. The reference clients handle them like this:

- The Python encoder encodes only 0x01, 0x05, 0x1C, 0x22, 0x23, 0x26, 0x28 and 0x29. It refuses every code in Table 4.1 with `UnsupportedCommandError`.
- The TypeScript command table holds the same eight codes.
- The C++ encoder encodes the same eight and refuses every other code with `UnsupportedCommandError`.
- The MATLAB toolbox sends a subset of the eight.

A run that sends any code in Table 4.1 is not a conformance run. The Python and TypeScript command tables list 0x63 as refused too.

Rows marked **do not send** are dangerous or internal. A general host client must never send them.

**Table 4.1 Codes outside L2 and L3**

The column "Class" says how a command affects the FDT. "Not dispatched" means that the firmware has no handler for the code.

| Code | Name | Class in [Host commands](04-host-commands.md) | Reason it is excluded |
|---|---|---|---|
| 0x19 | SAVE_CALIBRATION | Persistent write | **Do not send:** writes flash, and the FDT does not refuse it while it streams |
| 0x1B | SET_TARE | Configuration | No vector. A tare re-zeroes the plates, so it needs the approval of whoever runs the plates |
| 0x25 | CONTROLLER_RESET | Destructive | **Do not send:** resets the FDT and ends the stream |
| 0x27 | GET_PAD_HEALTH | Read-only | No vector for the 120-byte reply |
| 0x31 | SET_SERIAL_PARAM | Configuration; applied at a later boot, and only when stored | **Do not send with destination 0:** changes the link rate at a later boot |
| 0x39 | ANALOG_TEST | Destructive | **Do not send:** factory test; the FDT answers again only after a reset |
| 0x40 | FIRMWARE_UPDATE | Firmware update | **Do not send:** out of scope (Section 2) |
| 0x53 | PADS_SAVE_FACTORY_GF | Persistent write on a pad | **Do not send:** pad flash write with no backup |
| 0x60 and 0x61 | DEBUG_ADC_CLOCK_DRIVE, DEBUG_POLL_TIMING | Configuration (RAM) | **Do not send:** factory tests that change the pad clock or the poll timing (chapter 04, Table 3.5) |
| 0x62 | DEBUG_PADS_RESTART | Destructive | **Do not send:** switches the pad power off or resets the pads (chapter 04, Table 3.5) |
| 0x63 | pad-sample mode switch (debug) | Configuration (RAM) | **Do not send:** factory test that switches the pad polling between GET_FRAME and queued samples, in RAM only and with no guard (chapter 04, Table 3.5) |
| 0x08, 0x13, 0x1A, 0x21, 0x24 | GET_SAMPLING_RATE, GET_CHANNEL_MASK, GET_CURRENT_CONFIG, RUN_SELF_TEST, GET_SERIAL_NUMBER | Read-only | Not part of the first SDK command set (chapter 04, Table 3.2) |
| 0x02, 0x03, 0x04 | START_ACQ, STOP_ACQ, CLEAR_CACHE | Not dispatched | The firmware does not handle them and answers NACK 7, "unknown command" (chapter 04, Section 3.7) |
| 0x06 | GET_FRAME | Read-only | No reply. It polls the pads, which the stream already does (chapter 04, Table 3.1) |
| 0x07 | SET_SAMPLING_RATE | Configuration | Stores a value with no effect on the stream. No vector |
| 0x11 | SET_CALIBRATION | Configuration | Alias of START_STREAM in the firmware (chapter 04, Table 3.1) |
| 0x12 | SET_CHANNEL_MASK | Configuration | Stores a mask with no effect on acquisition. No vector |
| 0x14, 0x15 | INCREASE_VALUE, DECREASE_VALUE | Configuration | Silent step of a value in RAM, with no reply. No vector |
| 0x16 | END_CALIBRATION | Configuration | Alias of STOP_STREAM in the firmware (chapter 04, Table 3.1) |
| 0x17, 0x32, 0x50, 0x51 | GET_CALIBRATION, SET_WIFI_SSID, PADS_CALIBRATION_START, PADS_CALIBRATION_STOP | Not dispatched | The firmware does not handle them and answers NACK 7 (chapter 04, Section 3.7) |
| 0x18 | SET_LAYOUT | Read-only | Not part of the first SDK command set (chapter 04, Table 3.2). No reply vector |
| 0x33, 0x35, 0x36 | SERVER_AP_ENABLE, SERVER_BT_ENABLE, SERVER_USB_ENABLE | Configuration | ACK only, no effect (chapter 04, Table 3.3) |
| 0x34 | ANALOG_ENABLE | Configuration | Switches the analog outputs. No vector ([Analog outputs](23-analog-outputs.md)) |
| 0x37, 0x38 | PRINTOUT_ENABLE, PRINTOUT_DISABLE | Configuration | Debug output on USART2, no host reply (chapter 04, Table 3.3) |
| 0x52 | PADS_GET_FACTORY_GF | Read-only | Calibration data. No vector (chapter 04, Table 3.4) |
| 0x54 | PADS_GET_CF | Not dispatched | Not dispatched on the host side (chapter 04, Section 3.7) |
| 0x55 | PADS_SAVE_CF | Not dispatched | Not dispatched on the host side. It is a pad flash save |

## 5. Conditions for L2 and L3 runs

A hardware run needs all of the following conditions.

1. The run uses an FDT you are responsible for, on a port or bridge that you name before it starts, with the plates empty or loaded as the test needs.
2. A run sends only the commands listed for its level in Table 2.1, and no code in Table 4.1.
3. L2 sends only read-only codes. L3 ends with STOP_STREAM after its START_STREAM.
4. KEEP_ALIVE is sent only with a non-zero interval. A new driver must not send 0x26 with an interval of 0, because that turns sleep (the FDT's power saving) off ([Host link framing](03-host-link-framing.md), section 3.9).
5. The run keeps the request and reply bytes of every exchange, so that the L1 decoders can check them later.
6. Only one host commands the FDT at a time ([Transports](02-transports.md), section 2.3).

## 6. Commands to run

### 6.1 Offline (L0 and L1)

The offline commands need no hardware. The Python transport tests replace pyserial and bleak with fakes, and the TypeScript transport tests use a fake serial port.

- **Python:** `cd python && python3 -m unittest discover -s tests -t .`
  The `-t .` is required: without it, three imports fail during test discovery. Do not use the form `python3 -m unittest discover -s python/tests -v` from the repository root. It fails with `ModuleNotFoundError: No module named 'movetrics_fdt'`.
- **TypeScript:** `cd ts && npm test`, which runs `node --test "test/**/*.test.ts"`.
  The package needs Node 22.18 or later. The form `node --test ts/test/`, run from the root, fails with `Cannot find module`.
- **C++:** `cmake -S cpp -B cpp/build && cmake --build cpp/build`, then `ctest --output-on-failure` in `cpp/build`.
  It needs CMake 3.16 or later and a C++17 compiler. CTest also runs the client end to end against the simulator when CMake finds Python 3.10 or later.
- **All clients at once:** `python3 tools/conformance.py` runs every client's suite. With `--write`, it writes the [conformance results](../CONFORMANCE.md). A client conforms to a vector file only when its tests read that file and pass.

### 6.2 On a real FDT (L2 and L3)

Run these steps with the Python client, on an FDT that meets Section 5. This is the run recorded in Section 7.

1. Connect: `FdtClient(SerialTransport(port))`.
2. L2: call `get_firmware_version()` and `get_status()`.
3. L3: call `keep_alive(300)`, `get_sync_mode()`, `set_rate(2000)` and `start_stream()`.
4. Read `samples()` for 30 s and count the `Gap` items (each one marks missing samples).
5. Call `stop_stream()`.

The client conforms when every reply decodes, the samples arrive at the set rate per plate and no `Gap` appears.

### 6.3 Level numbers in the Python README

The Python README numbers its levels 1 to 3 as byte, behaviour and hardware. This chapter uses L0 to L3, with the status and version decoders at L1.

The Python status parser accepts replies of 85 x k or 86 x k bytes for k = 1 to 5 (k records), checks the record order, refuses a reply that mixes the two lengths, and refuses any other length. The TypeScript status parser meets the same length rule ([Status, health and versions](06-status-health-versions.md), section 6.5).

## 7. Checks made

Evidence for this section: simulated and recorded bytes, and the Python client on a real FDT (measured).

The latest results of the offline suites are in the [conformance results](../CONFORMANCE.md). The checks made for this chapter were:

- The Python suite, run as written in Section 6, passed. Every test it skipped is a vector case.
- The Python encoder encodes 0x01, 0x05, 0x1C, 0x22, 0x23, 0x26, 0x28 and 0x29. It refuses each of the other 41 codes it knows with `UnsupportedCommandError`.
- The TypeScript suite, run as written in Section 6, passed.
- The C++ suite, run as written in Section 6, passed: the 53 byte-level cases, the sync events and the vocabulary, the client against a scripted FDT, and the end-to-end run against the simulator (Linux; simulated).
- The vector totals of Table 3.1 (53 cases, 20 anchors, 33 derived) are checked by the Python vector test against the files, and passed.
- The earlier Python reference parser decoded the stream capture of Section 3: 19,057 sample messages, 0 invalid candidates, 0 discarded bytes, 0 bytes left over.
- The reference frame check decoded the identification capture: six replies of 10, 9, 24, 85, 38 and 28 bytes, 194 bytes in all, each with a valid CRC and end marker.

L2 and L3 with the Python client ran on a real FDT (firmware 1.2.8.24, two plates, macOS, 2 November 2026; measured):

- **Over USB:**
  - the version reply (`1.2.8.24`) and a status reply of three 86-byte records;
  - KEEP_ALIVE 300 acknowledged (the client refuses an interval of 0 before it is sent);
  - the sync-mode reply;
  - three streams of 30 s at 2,000 frames per second per plate, each at exactly 2,000 per second with no gap.
  - Opening the port did not reset the FDT, and STOP stopped the stream.
- **Over the BLE bridge:** the same replies, and complete streams at 100, 200 and 500 frames per second per plate.

Not yet measured with this SDK version: L2 and L3 with the TypeScript, MATLAB and C++ clients, and browser runs of Web Serial and Web Bluetooth.

## 9. Known pitfalls

- The command `python3 -m unittest discover -s python/tests -v` from the repository root fails (Section 6).
- The command `node --test ts/test/` fails (Section 6).
- Node 22 alone is not enough for the TypeScript tests. The package needs 22.18 or later.
- SET_FILTER (0x1C, the stream rate) is held in RAM: an FDT reset restores the default rate. Send it after every connect, and wait 100 ms before START ([Host commands](04-host-commands.md), Table 3.3, SET_FILTER).
