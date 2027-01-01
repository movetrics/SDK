# movetrics-fdt

Use this Python package to read live force data from a Movetrics FDT (Force Data Terminal, the box the force plates connect to), to read and write force plate files, and to read results from Movetrics Cloud.

It is the Python package of the [Movetrics SDK](https://github.com/movetrics/sdk). It covers:

- live data from the FDT over USB or Bluetooth,
- files from Movetrics Studio (the desktop recorder),
- CSV, C3D (the motion capture file format) and OpenSim files,
- Lab Streaming Layer (LSL, which records data streams from several devices on one clock),
- clock alignment for sync with other equipment,
- a simulated FDT, so you can work without hardware,
- the read API of Movetrics Cloud (the online service that stores recordings and computes results).

Every sample comes out with the same names and units: `t` in seconds from the FDT's clock, forces in N, moments in N·m, and the centre of pressure (CoP, the point on the plate where the force acts) in m.

Version 0.5.0. Docs: [developers.movetrics.com](https://developers.movetrics.com). Licence: Apache 2.0.

## Install

You need Python 3.10 or newer. The core uses only the standard library. Each connection type or file format is an extra, an optional add-on that you name in square brackets:

```sh
pip install "movetrics-fdt[serial] @ git+https://github.com/movetrics/sdk#subdirectory=python"
```

| Extra | Installs | You need it for |
|---|---|---|
| `serial` | pyserial | the FDT on a USB cable |
| `ble` | bleak (0.21 to below 1) | the FDT over Bluetooth |
| `c3d` | ezc3d, numpy | reading and writing C3D |
| `lsl` | pylsl | Lab Streaming Layer |
| `relay` | pylsl, websockets | `movetrics-fdt lsl-relay`: Lab Streaming Layer for a web page that reads the FDT |

Combine extras as `movetrics-fdt[serial,c3d,lsl]`. If an extra is missing, the call that needs it raises an `ImportError` that names the extra to install.

## One minute, no FDT needed

1. Start the simulated FDT and leave it running. It listens on your computer, port 7800.

```sh
movetrics-fdt simulate --tcp 7800 --signal cmj       # prints READY 127.0.0.1:7800
```

2. Run this program in a second terminal. It prints a line for plate 1 every 0.1 s, and a line for every gap (missing samples).

```python
import asyncio
from movetrics_fdt import FdtClient, TcpTransport, Sample, Gap

async def main():
    async with FdtClient(TcpTransport("127.0.0.1", 7800)) as fdt:   # a real FDT: SerialTransport("COM3")
        await fdt.set_rate(2000)                                     # samples per second per plate
        await fdt.start_stream()
        async for item in fdt.samples():
            if isinstance(item, Sample) and item.plate == 1 and item.stamp % 1000 == 0:   # every 0.1 s
                print(f"t={item.t:6.2f} s  fz={item.fz:7.1f} N  cop_x={item.cop_x * 1000:6.1f} mm")
            elif isinstance(item, Gap):
                print(f"plate {item.plate}: {item.missing} samples missing")
            if getattr(item, "t", 0) > 4:
                break
        await fdt.stop_stream()

asyncio.run(main())
```

To use a real FDT, replace `TcpTransport("127.0.0.1", 7800)` with `SerialTransport("COM3")` (use your port name) and import `SerialTransport`.

The simulator speaks the FDT's real protocol. Its options:

- `--signal stand|cmj|empty`: a standing person, a jumping person (`cmj`, countermovement jump) or empty plates.
- `--bodyweight 750`: the virtual person's weight in N.
- `--replay exam-channels.csv`: replay a Movetrics Studio export.
- `--drop-every 500`: lose one frame in 500, to test your gap handling.
- `--clock-ppm 30`: run the simulated FDT clock 30 parts per million fast.
- `--sync-pulse-s 1`: pulse the SYNC IN jack every second (visible with `--profile sync`).
- `--profile sync`: behave like firmware with the sync modes.
- `--pty /tmp/fdt`: a serial-like device on Linux and macOS.

Keep the plates empty when you start the stream: at the first START after the FDT is switched on or reset, it zeroes the plates, and a load on a plate then becomes its zero.

## What is in the package

| You want to | Use |
|---|---|
| Stream live | `FdtClient` with `SerialTransport(port)` (USB), `BleTransport(address)` (Bluetooth) or `TcpTransport(host, port)` (simulator); `samples()` yields `Sample` (measured values), `Event` (sync and clipping events) and `Gap` (missing samples) |
| Find the FDTs in Bluetooth range | `await discover_bridges()` returns (address, signal strength) for each FDT, strongest first. An FDT advertises the name `Movetrics-BLE`, from bridge 1.4.1.3 with the last four digits of its Bluetooth address (`Movetrics-BLE 82F5`). `BleTransport("Movetrics-BLE")` connects only when exactly one FDT is in range |
| Read Movetrics Studio exports | `read_studio_csv(path)` (plates on any FDT port; also reads the export's `-details.csv` and `-configuration.csv`), `read_studio_c3d(path)`, `read_studio_details(path)`, `read_studio_configuration(path)` |
| Write files for other tools | `Recording.from_samples(items, rate_hz)` or `Recording.from_studio(...)`, then `write_csv`, `write_c3d`, `write_mot` (in `movetrics_fdt.writers`) |
| Record next to EMG, EEG or cameras | `movetrics_fdt.lsl.LslBridge(rate_hz, plates)`. Call `bridge.push(item)` for each item of `samples()`. Pass `device="B"` for a second FDT on the same network |
| Publish on LSL the stream that a web page reads from the FDT | `movetrics-fdt lsl-relay` (`movetrics_fdt.relay`); the page sends with `LslRelay` from the TypeScript client |
| Record a file for every take of NOKOV XINGYING (motion capture software) | `movetrics-fdt nokov-record --serial COM3` (`movetrics_fdt.nokov`: `TakeCutter`, `TriggerListener`, `record_takes`); `nokov-control` starts and stops XINGYING, `nokov-analog-setup` prints a worksheet for using the FDT's analog outputs as a force plate in XINGYING ([chapter 24](https://github.com/movetrics/sdk/blob/main/docs/24-nokov.md)) |
| Read XINGYING's markers, rigid bodies and force plates | `movetrics_fdt.nokov_sdk.NokovClient(server)` with NOKOV's own `libnokov_sdk.so` (`MOVETRICS_NOKOV_SDK`); `movetrics-fdt nokov-sdk-check`, `nokov-stream` |
| Add the plates to a camera system's C3D of the same take | `movetrics-fdt merge-c3d camera.c3d fdt.c3d` or `movetrics_fdt.mocap.merge_c3d(...)` (needs the `c3d` extra). Plates are placed from corner markers; the clocks are lined up by SYNC IN edges, rod taps (tapping the plate with a marked rod) or XINGYING's trigger; a report says how well the merge worked ([chapter 25](https://github.com/movetrics/sdk/blob/main/docs/25-motion-capture.md)) |
| Align two clocks with sync pulses, or merge two FDTs | `movetrics_fdt.sync`: `edge_times`, `align`, `merge` (two FDTs into one timeline) |
| Read results and recordings from Movetrics Cloud | `CloudClient(os.environ["MOVETRICS_TOKEN"])`: `results()`, `recordings()`, `samples(recording_id)` |
| Turn voltages recorded from the FDT's analog outputs into forces and moments | `movetrics_fdt.analog.to_vocabulary("A1", volts)` |
| Compute the centre of pressure yourself | `plate_cop(fx, fy, fz, mx, my)`, `combine({1: s1, 2: s2})` |

The [Python examples](https://github.com/movetrics/sdk/blob/main/examples/python/) are complete programs: a stream reader, a CSV recorder, an LSL outlet, a Bluetooth status check and a Cloud results reader.

## The FdtClient

`FdtClient` talks to one FDT. All its calls are used with `await` (or `async for` for the stream). The command column names the message that goes to the FDT.

| Call | Command sent | Result |
|---|---|---|
| `await fdt.get_firmware_version()` | GET_FW_VERSION 0x23 | `FirmwareVersionReply` with `stm32FW` (FDT firmware) and `esp32FW` (Bluetooth bridge firmware) |
| `await fdt.get_status()` | GET_STATUS 0x22 | `Status`, one record per address |
| `await fdt.set_rate(fps, cutoff_hz=50)` | SET_FILTER 0x1C | 50 to 2,000 frames per second per plate (`cutoff_hz` is the low-pass filter's cutoff frequency). The FDT forgets the rate on every reset, so call it after each connect |
| `await fdt.start_stream()` | START_STREAM 0x01 | no reply means success; a NACK (the FDT's error reply) within `start_check` raises `NackError` |
| `await fdt.stop_stream()` | STOP_STREAM 0x05 | ACK |
| `await fdt.keep_alive(300)` | KEEP_ALIVE 0x26 | sets how long, in seconds, the FDT waits for a command before it sleeps; 0 is refused |
| `await fdt.get_sync_mode()` | GET_SYNC_MODE 0x29 | the sync state, or `None` when the FDT has no sync modes (use it as the probe) |
| `await fdt.set_sync_mode(SyncMode.START_ON_RISE, ...)` | SET_SYNC_MODE 0x28 | start or stop on the SYNC IN jack, SYNC OUT pulses; firmware 1.2.8.24 and later |
| `fdt.samples(rate_hz=None)` | (stream) | `Sample`, `Event`, `Gap` in SI units, timed by the FDT's clock |
| `fdt.frames()`, `fdt.records()` | (stream) | `frames()`: the raw stream frames as the FDT sends them. `records()`: the same, plus the sync event frames |

Read the stream with one iterator per client, because each item goes to only one consumer. `async with FdtClient(...)` opens the link; on exit it stops a stream it started and closes the link.

All errors are subclasses of `FdtError`:

| Error | Meaning |
|---|---|
| `FrameError` | a message cannot be built or read |
| `UnsupportedCommandError` | the client does not send this command |
| `NackError` (with `error_name`) | the FDT refused the command |
| `ReplyTimeoutError` | no reply arrived in time |
| `TransportError` | the USB, Bluetooth or TCP link failed |

### Commands the client will not send

The client sends the eight commands above and nothing else.

The FDT also accepts commands that update firmware, write calibration, reset the FDT, re-zero the plates or change how the FDT polls its plates. The other 41 command codes the client knows are in `NOT_IMPLEMENTED` in `movetrics_fdt/commands.py`, each with its reason. Asking for one raises `UnsupportedCommandError` before a byte is written. To zero the plates or update firmware, use Movetrics Studio or the Movetrics app.

### Bluetooth on a desktop

**Over Bluetooth from a computer, stream at 500 frames per second per plate or less, and use USB for faster rates.** Measured on 2 November 2026 with an M1 MacBook Pro and two plates: 100 to 500 frames per second stream completely, 500 is at the edge (some runs lost the link), and 1000 drops the link within about a second. A phone streams faster through the same Bluetooth bridge (the part of the FDT that handles Bluetooth).

**On macOS, give the app that starts Python (for example your terminal) the Bluetooth permission.** Without it, macOS stops a Python process run from a terminal as soon as the process uses Bluetooth.

## Data rules

- **Samples.** `Sample` has `t`, `plate`, `fx fy fz` (N), `mx my mz` (N·m), `cop_x cop_y` (m from the plate centre; NaN when the vertical force is below 50 N), the FDT `stamp` (its clock in 0.1 ms ticks) and the six `raw` wire integers (the numbers exactly as the FDT sends them). The signs follow Movetrics Studio's files. [Chapter 19](https://github.com/movetrics/sdk/blob/main/docs/19-vocabulary-and-units.md) defines every name and unit.
- **Time** comes from the stamp in each frame, never from the computer's clock. Uneven delays on USB or Bluetooth (jitter) therefore do not move a sample.
- **Placeholders.** After START (the command that starts the stream), the FDT sends one frame with stamp 0 for each plate before it measures. `samples()` drops these frames.
- **Gaps** (missing samples) are reported, never filled. A `Gap` has `plate`, `start_t`, `end_t` and `missing`.
- **Status replies** are a general record followed by one record per plate, 85 or 86 bytes each. The parser tells the two lengths apart by length and CRC (checksum), never by version string, and refuses mixed or out-of-order records.
- **The data stream and command replies arrive on one connection.** The client finds each frame by its header, command byte, length, end marker and CRC. It never cuts the bytes at the end marker `04 04` alone, because `04 04` can occur inside data.

## Bluetooth: connect and pair

`BleTransport` connects in this order ([chapter 02](https://github.com/movetrics/sdk/blob/main/docs/02-transports.md), section 2.6):

1. Connect to the FDT's Bluetooth bridge.
2. Check the bridge's RX, TX and status characteristics (the Bluetooth data channels).
3. Read the status line and require `mode=UART`.
4. Subscribe to TX (data from the FDT). Only then does it write anything.

Writes use write-with-response, split into pieces of the negotiated MTU (the largest Bluetooth packet size) minus 3 bytes. The bridge accepts one client at a time. When a session that sent commands ends, the bridge sends STOP to the FDT (bridge 1.4 and later: only when the session's last stream command was START, [chapter 02](https://github.com/movetrics/sdk/blob/main/docs/02-transports.md), section 2.12). The transport exposes the bridge's status line as `transport.bridge_status`.

**Pairing.** Newer bridges (1.4 and later) talk only to a paired computer.

1. Check which kind of bridge you reached with `bridge_needs_pairing(transport.bridge_status)`.
2. Open the bridge's pairing window. The first switch-on of an FDT with no paired device, or one press of the FDT's reset button, opens it for 2 minutes. The button works from FDT 1.2.8.32; [chapter 02](https://github.com/movetrics/sdk/blob/main/docs/02-transports.md), section 2.12, has the rules for each bridge version.
3. Pair while the window is open. Windows and macOS pair when the bridge asks. On Linux, or when the system does not ask, pass `BleTransport(address, pair=True)`.

Without access, `open()` or the first write raises `TransportError` that says how to pair (tested against a fake bleak, not yet run on hardware).

**A second host.** The FDT has two ports, USB and Bluetooth. When another host streams over the other port, newer firmware (1.2.8.28 and later) keeps the stream with that host: your `start_stream()` or `stop_stream()` then raises `NackError` with code 8 and a message that says so.

## Tests

```sh
cd python
python3 -m unittest discover -s tests -t .          # the -t . is required
```

You need no hardware and no extras. A test that needs a missing extra is skipped, with the reason.

The tests cover:

- the [shared byte vectors](https://github.com/movetrics/sdk/blob/main/vectors/) (input bytes and expected values),
- the vocabulary vectors (names and units),
- the sync and C3D reference files,
- the simulator over TCP and a pseudo-terminal,
- the file writers against real Movetrics Studio exports,
- the transports against fake pyserial and bleak modules.

## What has been run

| Part | What it has run against |
|---|---|
| Decoding, vocabulary, CoP, files | shared vectors and real Studio exports (measured) |
| 2,000 samples per second, two plates, no loss | a real FDT over USB on macOS (firmware 1.2.8.24): three runs of 30 s at exactly 2,000 per second per plate, no gap (measured, 2 November 2026); the simulator over a pseudo-terminal (simulated) |
| Version, status, keep-alive, sync-mode probe, start and stop | a real FDT over USB and Bluetooth (measured) |
| Bluetooth from a desktop | a real FDT from an M1 Mac: 100 to 500 per second per plate complete; at 1,000 the Mac's link drops (measured) |
| Windows and Linux serial | fake ports in the tests; with a real device not yet measured |
| NOKOV XINGYING take sync and Remote Control | the manual's messages and local UDP with the simulator (simulated); with XINGYING running not yet measured |
| NOKOV SDK client | NOKOV's GitHub library builds 2.5.51.57 and 2.5.53.12: loading, version and layout check; with a XINGYING server not yet measured |

## Layout

Source files in `movetrics_fdt/`:

| Files | What they do |
|---|---|
| `client.py` | FdtClient |
| `transport.py`, `serial_transport.py`, `ble_transport.py`, `tcp_transport.py` | the USB, Bluetooth and TCP links |
| `frames.py`, `crc.py` | framing (how messages are built and found) and the checksum |
| `commands.py` | the commands |
| `stream.py`, `status.py` | the byte layouts of stream frames and status replies |
| `vocabulary.py` | samples and CoP |
| `files.py` | readers for Movetrics Studio files |
| `writers.py` | CSV, C3D and OpenSim writers |
| `lsl.py`, `relay.py` | LSL, and the LSL relay |
| `sync.py` | clock alignment |
| `analog.py` | analog outputs |
| `nokov.py`, `nokov_sdk.py` | NOKOV XINGYING |
| `mocap.py` | plates into a camera system's C3D |
| `cloud.py` | Movetrics Cloud |
| `simulator.py`, `simulator_io.py` | the simulator |
| `__main__.py` | the `movetrics-fdt` command |

The test suites and their fixtures are in `tests/`.
