# Firmware capability table

This table shows what each firmware version of the FDT (Force Data Terminal, the box the force plates connect to) can do, so that the host (the computer or phone that talks to it) knows what it can ask for.

Generated from `contracts/firmware-capabilities.v1.json` (contract `movetrics.firmware-capabilities/1.0.0`, updated 2026-11-15). Do not edit by hand.

How to read it:

1. Find the row with the highest version that is not newer than your FDT's firmware version. Every cell in that row applies to your FDT.
2. For firmware older than 1.2.8.0, or a version that cannot be read, every capability is `unknown`.

Each column is one capability, and its `says` text in `contracts/firmware-capabilities.v1.json` explains it. Column names that end in `_s`, `_ms` or `_hz` hold seconds, milliseconds or hertz. `true` and `false` say whether the firmware has the capability. `null` means that the value does not apply to that firmware.

Each cell shows a value and, in brackets, how that value is known:

- `measured`: seen on a real FDT
- `code`: read in the firmware source, not seen on a device

| Firmware from | `stream_rate_command` | `default_stream_rate_hz` | `zero_while_streaming_refuses_unsteady` | `battery_percent` | `sleep_after_last_command_s` | `start_waits_for_pads_after_sleep_ms` | `wake_only_on_host_command` | `studio_exam_start_after_sleep` | `sync_modes` | `stream_values_clip_int16` | `analog_outputs_clip` | `platforms_max` | `four_plate_stream_rate_max_hz` | `first_frame_after_reset_four_plates_ms` | `pad_clip_flag` | `watchdog_every_boot` | `stream_stays_with_starting_port` |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| before 1.2.8.0 (or unreadable) | unknown | unknown | unknown | unknown | unknown | unknown | unknown | unknown | unknown | unknown | unknown | unknown | unknown | unknown | unknown | unknown | unknown |
| 1.2.8.0 | true (code) | 500 (code) | false (code) | false (code) | 600 (code) | 0 (code) | false (code) | false (code) | false (code) | false (code) | false (code) | 2 (code) | null (code) | null (code) | false (code) | false (code) | false (code) |
| 1.2.8.5 | true (code) | 1000 (measured) | false (code) | false (code) | 600 (code) | 0 (code) | false (code) | false (code) | false (code) | false (code) | false (code) | 2 (code) | null (code) | null (code) | false (code) | false (code) | false (code) |
| 1.2.8.6 | true (code) | 1000 (measured) | true (measured) | false (code) | 600 (code) | 0 (code) | false (code) | false (code) | false (code) | false (code) | false (code) | 2 (code) | null (code) | null (code) | false (code) | false (code) | false (code) |
| 1.2.8.7 | true (code) | 1000 (measured) | true (measured) | true (measured) | 600 (code) | 0 (code) | false (code) | false (code) | false (code) | false (code) | false (code) | 2 (code) | null (code) | null (code) | false (code) | false (code) | false (code) |
| 1.2.8.9 | true (code) | 1000 (measured) | true (measured) | true (measured) | 300 (measured) | 0 (code) | false (code) | false (code) | false (code) | false (code) | false (code) | 2 (code) | null (code) | null (code) | false (code) | false (code) | false (code) |
| 1.2.8.10 | true (code) | 1000 (measured) | true (measured) | true (measured) | 300 (measured) | 6000 (measured) | false (code) | false (code) | false (code) | false (code) | false (code) | 2 (code) | null (code) | null (code) | false (code) | false (code) | false (code) |
| 1.2.8.12 | true (code) | 1000 (measured) | true (measured) | true (measured) | 300 (measured) | 6000 (measured) | true (measured) | false (code) | false (code) | false (code) | false (code) | 2 (code) | null (code) | null (code) | false (code) | false (code) | false (code) |
| 1.2.8.14 | true (code) | 1000 (measured) | true (measured) | true (measured) | 300 (measured) | 6000 (measured) | true (measured) | true (measured) | false (code) | false (code) | false (code) | 2 (code) | null (code) | null (code) | false (code) | false (code) | false (code) |
| 1.2.8.21 | true (code) | 1000 (measured) | true (measured) | true (measured) | 300 (measured) | 6000 (measured) | true (measured) | true (measured) | false (code) | false (code) | true (code) | 2 (code) | null (code) | null (code) | false (code) | false (code) | false (code) |
| 1.2.8.24 | true (code) | 1000 (measured) | true (measured) | true (measured) | 300 (measured) | 6000 (measured) | true (measured) | true (measured) | true (code) | true (code) | true (code) | 2 (code) | null (code) | null (code) | false (code) | false (code) | false (code) |
| 1.2.8.26 | true (code) | 1000 (measured) | true (measured) | true (measured) | 300 (measured) | 6000 (measured) | true (measured) | true (measured) | true (code) | true (code) | true (code) | 2 (code) | null (code) | null (code) | true (code) | false (code) | false (code) |
| 1.2.8.27 | true (code) | 1000 (measured) | true (measured) | true (measured) | 300 (measured) | 6000 (measured) | true (measured) | true (measured) | true (code) | true (code) | true (code) | 4 (measured) | 1000 (measured) | 2410 (measured) | true (code) | true (code) | false (code) |
| 1.2.8.28 | true (code) | 1000 (measured) | true (measured) | true (measured) | 300 (measured) | 6000 (measured) | true (measured) | true (measured) | true (code) | true (code) | true (code) | 4 (measured) | 1000 (measured) | 2410 (measured) | true (code) | true (code) | true (code) |

**Ask the FDT: builds numbered 1.2.8.24 and 1.2.8.25 differ**, so on those two numbers do not trust the version number. Send GET_SYNC_MODE (the reply NACK 7, the FDT's "unknown command" error, means it has no sync) and count the plate addresses in the data stream.

Versions built on a side branch are looked up as the version they were built on: look up firmware 1.2.9.0 as 1.2.8.8 until the version is renumbered.
