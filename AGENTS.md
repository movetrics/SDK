# AGENTS.md

Context for AI coding agents (Claude Code, Cursor, Copilot, ChatGPT, Codex and others) that build software with the Movetrics SDK (software development kit). Read this whole file before you write code. It is written for you; humans are welcome too. People can start with the [start prompt](START_PROMPT.md).

## 1. What you are working with

- **F1-3D force plate**: measures the force a person applies to the ground. Each sample of each plate has three forces `fx fy fz` (N), three moments `mx my mz` (N·m) and the centre of pressure (CoP) `cop_x cop_y` (m), the point under the feet where the force acts.
- **Host**: the computer or phone that talks to the FDT. Your program runs on the host.
- **FDT** (Force Data Terminal): the box the plates connect to. It sends one 24-byte frame (message) per plate per sample to the host, over USB-C (a serial port) or over Bluetooth (through its ESP32-S3 bridge). Each frame carries a stamp: the time on the FDT's clock, counted in 0.1 ms steps. The default is 1,000 samples per second per plate from firmware 1.2.8.8 (500 before); the host can set 50 to 2,000.
- **Movetrics Studio**: the desktop recorder. It exports CSV and C3D (the motion capture file format) files. The SDK reads both.
- **Movetrics Cloud**: the online service that stores recordings and computes results (jump height and others) with the Movetrics engine. It has a read-only HTTP API at `https://beta.movetrics.com/api/v1` and needs a personal access token, read from the environment variable `MOVETRICS_TOKEN`. Every result names its `method` and `method_version`.
- **This SDK**: the protocol specification (`docs/`), shared test vectors (`vectors/`, input bytes and the expected values), clients in Python (`python/`), TypeScript (`ts/`), MATLAB (`matlab/`) and C++ (`cpp/`), Excel Power Query (`excel/`), examples (`examples/`), machine-readable definitions (`contracts/`) and the docs site (`site/`). Apache 2.0.

## 2. Pick the path from the user's goal

Find the row that matches the user's goal. Use what the second column names and start from the files in the third.

| The user wants | Use | Start from |
|---|---|---|
| Results or recordings they already have in Movetrics Cloud | `CloudClient` (Python), `movetrics.Cloud` (MATLAB), Power Query (Excel) | `examples/python/cloud_results.py`, `excel/README.md` |
| Live data from an FDT on this computer | `FdtClient` + `SerialTransport` (Python), `FdtClient` + `WebSerialTransport` (browser), `movetrics.Fdt` (MATLAB), `movetrics::fdt::Client` (C++) | `examples/python/read_stream.py`, `examples/web/`, `cpp/examples/sample_client.cpp` |
| Files from Studio | `read_studio_csv`, `read_studio_c3d`, then `Recording.from_studio` | `docs/18-export-formats.md` |
| Files for other analysis tools | `write_csv`, `write_c3d`, `write_mot` | `docs/21-writing-files.md` |
| Recording next to EMG, EEG or cameras | Lab Streaming Layer: `LslBridge` (Python), `movetrics.LslBridge` (MATLAB), `LslRelay` with `movetrics-fdt lsl-relay` (a web page); or the FDT's sync modes and `sync.align` to line up clocks | `docs/22-lsl-and-sync.md`, `examples/python/lsl_stream.py`, `matlab/examples/lsl_stream.m` |
| Voltages recorded from the FDT's analog outputs | `movetrics_fdt.analog.to_vocabulary` | `docs/23-analog-outputs.md` |
| NOKOV XINGYING motion capture | `movetrics-fdt nokov-record` (one file per XINGYING take, cut by the FDT's clock), `nokov-control` (start and stop XINGYING), `nokov-analog-setup` (set up the FDT's analog outputs as a force plate in XINGYING); the module `movetrics_fdt.nokov`. To read XINGYING's own stream through NOKOV's library: `movetrics_fdt.nokov_sdk`, `nokov-stream` | `docs/24-nokov.md` |
| The plates in a camera system's C3D (NOKOV, OptiTrack, Qualisys, Vicon) | `movetrics-fdt merge-c3d camera.c3d fdt.c3d`, `movetrics_fdt.mocap.merge_c3d`. The result is one file with the camera's markers unchanged, the plates added as TYPE-2 force platforms, and a report with a verdict, the method used to line up time and its uncertainty | `docs/25-motion-capture.md` |
| A client in another language | the specification and the vectors | `docs/03-host-link-framing.md`, `docs/05-measurement-stream.md`, `docs/19-vocabulary-and-units.md`, `vectors/README.md`, the simulator (`docs/20-simulator.md`) |

If the user has no FDT, or you cannot reach one, **build against the simulator**. The simulator is a program that behaves like an FDT and speaks the real protocol. Start it like this:

```sh
pip install "movetrics-fdt[serial,c3d,lsl] @ git+https://github.com/movetrics/sdk#subdirectory=python"
movetrics-fdt simulate --tcp 7800 --signal cmj        # prints READY 127.0.0.1:7800; a jump every 6 s
```

Simulator options:

- `--signal stand|cmj|empty`: a standing person, a jumping person (`cmj`, countermovement jump) or empty plates.
- `--bodyweight N`: the virtual person's weight in newtons.
- `--replay studio-channels.csv`: replay a Movetrics Studio channels file.
- `--profile`: the firmware line to behave like.
- `--sync-pulse-s`: send a pulse to the simulated SYNC IN jack at this interval in seconds (visible with `--profile sync`).
- `--clock-ppm`: make the simulated FDT clock run fast by this many parts per million.
- `--drop-every N`: drop one frame in N, to test how your program handles gaps.
- `--pty PATH`: a serial-like device on Linux and macOS.

When the real FDT is plugged in, replace `TcpTransport("127.0.0.1", 7800)` with `SerialTransport("COM3")` or `"/dev/tty.usbserial-…"`, and import `SerialTransport`. Nothing else changes.

## 3. The minimum working program (Python)

```python
import asyncio
from movetrics_fdt import FdtClient, TcpTransport, Sample, Gap, Event

async def main():
    async with FdtClient(TcpTransport("127.0.0.1", 7800)) as fdt:
        await fdt.set_rate(2000)               # samples per second per plate; send after every connect
        await fdt.start_stream()
        async for item in fdt.samples():       # Sample | Event | Gap, in FDT time
            if isinstance(item, Sample) and item.plate == 1:
                print(item.t, item.fz, item.cop_x)
            elif isinstance(item, Gap):
                print("plate", item.plate, "missed", item.missing, "samples")
            if getattr(item, "t", 0) >= 5:
                break
        await fdt.stop_stream()

asyncio.run(main())
```

The same steps in the other languages:

- **TypeScript in a browser**: `new FdtClient(await WebSerialTransport.open(await navigator.serial.requestPort()))`, then `setRate`, `startStream`, `for await (const item of client.samples())`.
- **MATLAB**: `f = movetrics.Fdt("COM3"); f.setRate(1000); f.start(); d = f.read(2); f.stop();`.
- **C++**: `fdt::Client client(fdt::open_link("COM3"));`, then `set_rate`, `start_stream`, `poll(20)` in a loop (each item is a `Sample`, `Event` or `Gap`), and `stop_stream`.

These lines are a map, not the reference. Before you rely on a signature, check it in `python/README.md`, `ts/README.md`, `matlab/README.md` or `cpp/README.md`; those files are the source of truth.

## 4. Invariants you must keep

1. **Units and names are fixed**: `t` in s, forces in N, moments in N·m, CoP in m, in the plate frame (the plate's own axes) with the signs Movetrics Studio uses. Never invent other names (`Fz`, `force_z`, `COP_X`) in data you hand on. If the user's tool needs different ones, convert only where your program hands the data to that tool. The rule r × F for moments does not hold in these signs (`fy` and `mx` are flipped, `mz` is not): add two plates up with `combine`, and take the twist of a foot from the firmware, section 3.
2. **Time is the FDT's clock** (`t`, from the frame stamp), not the host's clock. Never timestamp samples with `time.time()` or `Date.now()`.
3. **Gaps are data.** A `Gap` means samples are missing. Do not interpolate across a gap unless the user asks, and if you do, say so in the output. The file writers do not hide gaps: by default `write_c3d` and `write_mot` refuse a recording with gaps, `write_c3d(..., gaps="refuse"|"split")` can split the recording at the gaps instead, and `write_csv` lists the gaps in its JSON file.
4. **CoP is empty below 50 N** of vertical force: `cop_x` and `cop_y` are `NaN` in every client. Empty is not zero, because zero is a real position on the plate.
5. **Drop every frame with stamp 0.** After START (the command that starts the stream) the FDT first sends placeholders: frames with stamp 0 that are not measurements. The clients drop them, and a client you write must too.
6. **The rate setting is lost on every reset** of the FDT. Call `set_rate` after each connect, then leave 100 ms before START (the clients do this for you). `set_rate(2000)` also sets the low-pass filter of the FDT to 50 Hz; `set_rate(2000, 0)` turns the filter off.
7. **Results come from the engine.** Movetrics results are computed by the Movetrics engine in Movetrics Cloud. If you compute a value yourself (jump height from samples, say), label it as yours. When a Cloud result exists, show both and the difference. Do not present your number as a Movetrics result.
8. **Never put a token in code, files or logs.** Read `MOVETRICS_TOKEN` from the environment.

**Keep the plates empty at START.** At the first START after the FDT is switched on or reset, the FDT zeroes the plates. A load on a plate then becomes its zero, and every later force is wrong by that amount. Tell the user to step off before your program starts the stream.

## 5. What the clients will not do, and why

The FDT also accepts commands that update firmware, write calibration, reset the FDT, re-zero the plates or change how the FDT talks to its plates (the plate bus). The clients implement eight commands only:

- START_STREAM, STOP_STREAM
- SET_FILTER (sets the rate)
- GET_STATUS, GET_FW_VERSION, KEEP_ALIVE
- SET_SYNC_MODE, GET_SYNC_MODE

Every other command code is listed, with the reason it is left out, in `NOT_IMPLEMENTED` (`python/movetrics_fdt/commands.py`, `ts/src/commands.ts`). The clients refuse such a command before a byte is sent:

- Python raises `UnsupportedCommandError`.
- The C++ encoder raises `UnsupportedCommandError`.
- In TypeScript, `encodeHostFrame` throws `FrameEncodeError` with code `not_implemented`. (`FdtRefusedError` is what the TypeScript client throws when it refuses a call, such as `setRate` on firmware that is too old.)

Do not work around this by writing raw bytes to the port. A wrong command can destroy the calibration, and the host cannot restore it. If the user needs one of these functions (zeroing the plates, a firmware update), tell them it is done in Movetrics Studio or the Movetrics app, and point to `docs/04-host-commands.md` section 1 for why.

Only one program at a time can talk to an FDT. While Movetrics Studio or the app is connected, your program does not get the stream, so close them first.

## 6. Sync modes are new: probe, do not assume

Firmware 1.2.8.24 and later can sync with other equipment through the sync jack, on FDTs that have the analog and sync board. Only there do you have:

- start-on-trigger: the stream starts on a signal at the SYNC IN jack,
- SYNC OUT: pulses the FDT sends to other equipment,
- event frames: `Event` items such as `sync_in_rise` and `sync_in_fall`.

To find out whether the user's FDT has them, call `get_sync_mode()`. It returns `None` (Python) or `null` (TS) when the FDT does not: the FDT answers NACK 7, the error reply for a command it does not know. Trust this probe, not the version number. If the user's plan depends on hardware sync and the probe says no, say so and offer the software way.

## 7. Files

- **CSV** (`write_csv`): one row per sample time, with the columns from `wide_columns()`, plus `name.csv.json` beside it with the units, gaps, events and source. Keep the JSON file with the CSV.
- **C3D** (`write_c3d`): force platform type 2, the force of the floor on the person (Fz negative under load), moments moved to the plate surface, ORIGIN (0, 0, 0), units N·mm, as Visual3D, OpenSim (ezc3d) and Mokka expect. Read back with ezc3d, the CoP lands within 0.3 mm rms of Studio's CSV (measured).
- **OpenSim .mot** (`write_mot`): the forces on the plates as OpenSim "external loads", in OpenSim's axes (y up): the force of the floor on the person, the opposite of `fx`, `fy` in the CSV. In OpenSim's ExternalLoads file, say which body each plate acts on.
- **A camera system's C3D with the plates added** (`movetrics-fdt merge-c3d`):
  - The camera's markers stay unchanged. Each plate is added as a TYPE-2 force platform, placed from corner markers.
  - The camera and FDT clocks are lined up by SYNC IN edges, rod taps (tapping the plate with a marked rod) or XINGYING's trigger.
  - The report gives a verdict (`PASS`, `PASS_WITH_WARNINGS`, `REJECTED`) and a time uncertainty. Both are measured in that take only; pass them on to the user as they are.
  - The merge is tested on synthetic takes and real camera files. With a real FDT next to a camera system it is not yet measured, so suggest that the user opens the first merged file of a new setup in their analysis software and checks it.
- **Movetrics Studio's own C3D** puts the plate origin 30 mm below the surface, so a standard reader misplaces the CoP by 26 to 51 mm (measured). Prefer Studio's CSV, or write the C3D again with this SDK.

## 8. Testing what you build

First run the SDK's own tests once, to confirm that the environment works:

```sh
(cd python && python3 -m unittest discover -s tests -t .)    # from the repository root; the -t . is required
(cd ts && npm install && npm test)
(cd matlab && octave-cli --eval "run tests/run_tests.m")      # or run tests/run_tests.m in MATLAB
(cmake -S cpp -B cpp/build && cmake --build cpp/build && cd cpp/build && ctest --output-on-failure)
```

Then test the user's program:

- against the simulator with `--drop-every 500`, to make gaps,
- against the simulator with `--signal cmj`, for realistic movement,
- against a recorded Studio CSV with `--replay`.

A client in a new language is correct when it passes every case in `vectors/*.json`; `vectors/README.md` gives the pass rule.

## 9. How to report back to the user

Say what you ran and on what: **measured** (a real FDT or a real recording), **simulated** (the simulator), or **not yet run**.

If a program worked on the simulator, it is tested on the simulator: say exactly that, and give the small change for the real FDT (the transport line and its import). The simulator speaks the FDT's protocol byte for byte, but ask the user to run the program once on the real FDT and report what they saw.

Do not write "validated", "certified", "clinically accurate" or "research grade".

## 10. Where to look

| Question | File |
|---|---|
| Bytes of a frame, the CRC checksum, framing | `docs/03-host-link-framing.md`, `docs/05-measurement-stream.md`, `vectors/` |
| Commands, replies, NACK codes | `docs/04-host-commands.md` |
| Status, battery, versions | `docs/06-status-health-versions.md` |
| Names, units, axes, signs, CoP formula | `docs/19-vocabulary-and-units.md` |
| Studio files | `docs/18-export-formats.md` |
| Writing CSV, C3D, .mot | `docs/21-writing-files.md` |
| LSL, sync, clock alignment | `docs/22-lsl-and-sync.md` |
| Analog outputs | `docs/23-analog-outputs.md` |
| NOKOV XINGYING | `docs/24-nokov.md` |
| Plates into a camera system's C3D: placement, time alignment, the merge report | `docs/25-motion-capture.md` |
| Simulator | `docs/20-simulator.md` |
| Which firmware does what | `contracts/firmware-capabilities.v1.json`, `COMPATIBILITY.md` |
| Cloud API | `contracts/movetrics-public-api-v1.json` (OpenAPI), `python/movetrics_fdt/cloud.py` |
| What has been tested | `CONFORMANCE.md`, `site/src/content/docs/concepts/tested.md` |

Working without a copy of the repository? The MCP connector `https://developers.movetrics.com/mcp` searches these documents and returns one section at a time.
