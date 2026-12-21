---
title: Why you can trust it
description: Evidence for the SDK's numbers - the shared test vectors every client passes, checks measured against references outside the SDK (CoP, C3D, streaming rate, LSL, XINGYING), the commands the clients refuse to send, and what is not yet measured.
---

Force data is only useful if the numbers are right and you know what they rest on. This page is for the person who decides whether to build on the SDK. It shows what makes the SDK reliable, which numbers were measured against references outside the SDK, and how each part was run: on a real FDT, on real recordings, or on the simulator.

**Words used on this page:**

- **FDT** (Force Data Terminal): the box the force plates plug into.
- **Measured:** checked on real hardware or real recordings. **Simulated:** checked on the SDK's simulator. **Not yet measured:** built, but not run that way yet.
- **rms** (root mean square): the typical size of a difference between two sets of values.
- **CoP** (centre of pressure): the point under the feet where the force is centred.

## One contract, four languages, the same test data

![One contract, one set of test data, every client](/diagrams/contract.svg)

The SDK starts from a written contract, not from a client library (a client is the code that talks to the FDT in one programming language). The [reference](../../reference/00-overview/) describes every byte the FDT sends and accepts, and the [vocabulary](../../reference/19-vocabulary-and-units/) fixes the names, units, axes and signs every client must produce. From that contract come shared test files, called test vectors (`vectors/`): 53 byte-level cases for framing, the stream, status replies, the version probe and the checksum, 7 vocabulary cases that turn frames into samples, gaps and events, 3 clock-mapping cases that put FDT stamps on the clock of Lab Streaming Layer (LSL, a system that records several devices together), plus golden files (reference files that the output must match exactly) for sync events and for the C3D writer. Each case is an input and the exact output it must give.

The Python client runs all of those files in its test suite; the TypeScript client runs all but the clock map, which it leaves to the Python relay; the MATLAB toolbox runs the checksum, stream, vocabulary, sync and clock-map files, the parts it uses; the C++ client runs all but the clock map, which it does not use; the C3D golden file is read by the Python writer's tests. A generated report, [CONFORMANCE.md](https://github.com/movetrics/sdk/blob/main/CONFORMANCE.md), says for each file and each client whether it was read and passed, and never marks a file as passed for a client that does not read it. Today: Python 368 tests, TypeScript 215, MATLAB (run in GNU Octave) 75 checks, C++ 73 vector cases plus its client, adapter and simulator tests, all passing. A Python test that needs an optional library (pyserial, bleak, ezc3d, pylsl, websockets, NOKOV's SDK library) is skipped when that library is not installed, and says which one; the MATLAB end-to-end LSL check runs only with liblsl-Matlab on the path.

So a team that writes its own client, in C#, Swift or Rust, has a clear finish line: pass the same vectors and it decodes the FDT exactly as the reference clients do.

## Measured against independent references

Each row is one check: what was checked, what it was compared against, and the result. The label at the end of a result says whether it was measured, computed or simulated.

| Check | Reference | Result |
|---|---|---|
| Centre of pressure from forces and moments | Studio's CoP columns on two real exports | 0.28 mm rms (measured) |
| Combined centre of pressure of two plates | Studio's combined columns | 0.29 mm rms (measured) |
| C3D files read back by ezc3d, the C3D library OpenSim uses | Studio's CSV of the same recording | 0.24 to 0.29 mm rms, worst sample 0.50 mm (measured) |
| Analog outputs (FDTs with the analog board) | A meter on the output pins against the digital values | within 1 % at 164 N and 24.6 N·m, one unit (measured by the hardware maker) |
| 2,000 samples per second per plate over USB | Frame counters on the FDT, firmware 1.2.8.1 and later | no frame lost (measured with the firmware team's tools) |
| 2,000 samples per second per plate with this SDK | The simulator over a pseudo-terminal, two plates | no sample lost (simulated) |
| 2,000 samples per second per plate with this SDK over USB | A real FDT (firmware 1.2.8.24, the sync build, two plates), three runs of 30 s on a Mac | exactly 2,000 samples per second per plate, no sample lost; opening the port does not reset the FDT (measured) |
| The client's commands on a real FDT | Firmware version, status, keep-alive, the sync-mode probe, start and stop, over USB and Bluetooth, firmware 1.2.8.24 | every reply decoded, the status reply with all three records (measured) |
| Bluetooth with this SDK from a desktop | The same FDT from an M1 MacBook Pro | 100 to 500 per second per plate complete; 1,000 drops the link within a second; a dropped link leaves the stream stopped (measured) |
| The C++ client with the simulator | End-to-end test on Linux over TCP and a pseudo-terminal, 1,000 per second per plate, two and four plates | every frame on its 1 ms grid, no gap; sync pulses as events 0.5 s apart; each dropped frame reported as a gap (simulated) |
| Lab Streaming Layer timing | The simulator into a local LSL inlet, with clock drift | drift 0.13 ppm, residual 0.012 ms (simulated) |
| LSL from a web page | The TypeScript client in Node on the simulator, through the relay to an LSL inlet, 8 s at 1,000 per second per plate | 8,000 of 8,000 samples of plate 1; stamps within 0.07 ms of the 1 ms spacing after the warm-up (simulated) |
| LSL from MATLAB | movetrics.LslBridge in GNU Octave 8.4 with liblsl-Matlab, 20 ms reads arriving 3 to 13 ms late | every sample delivered; stamps within 0.2 ms of the 1 ms spacing after the warm-up (simulated) |
| Takes cut by NOKOV XINGYING | Start and stop messages in the manual's format, sent with `nokov-control` over local UDP to `nokov-record` on the simulator, 1,000 per second per plate | a 2.16 s take held 2,162 samples per plate (simulated) |
| Plates added to camera systems' C3D files (`merge-c3d`) | 23 C3D files from other makers' systems (Vicon, Qualisys, BTS, Motion Analysis, Codamotion and others), read back with ezc3d | their markers, analog channels and plates unchanged; the added plate's force within 0.1 N and CoP within 0.1 mm of what was written (computed) |
| Plates added to a NOKOV XINGYING C3D file (`merge-c3d`) | A take recorded in XINGYING with two plates of its own | its markers, channels and plates unchanged; the added plate reads back with the same sign convention as XINGYING's plates (measured, one file) |
| Clocks lined up by rod taps (`merge-c3d`) | Synthetic takes with a known offset and 80 ppm drift, camera rates 100 to 250 Hz | offset within about 0.2 ms; CoP within 0.1 mm of the rod tip (simulated) |

For C3D, the SDK's writer moves the moments to the plate surface and sets the origin explicitly, so a standard reader (ezc3d, the library OpenSim uses) puts the centre of pressure within half a millimetre of the CSV (measured).

## Safe by construction

The FDT also accepts commands that update firmware, write calibration, reset the FDT or change how the plates are polled. The SDK clients cannot send them. They implement eight commands (start, stop, status, firmware version, keep-alive, sample rate, and the two sync-mode commands), and every other code is listed in `commands.py` and `commands.ts` with the reason it is left out; asking for one raises an error before a byte is written. Through these clients an application can start and stop the stream and set the sample rate, the sleep timer and the sync mode. It cannot update firmware, write calibration or re-zero the plates.

## Nothing hidden

- **Time comes from the FDT's own clock**, not from when the computer happened to read the data, so USB or Bluetooth jitter (irregular delivery delay) does not move a sample.
- **Gaps are reported, never filled.** A missing stretch shows up as a `Gap` with its length; the files say where it was. Some exports smooth a hole over with a uniform time grid; this SDK does not.
- **Every result from the Cloud names its method and version**, so a number can be traced to the calculation that made it.

## Small and inspectable

The Python core uses only the standard library; USB, Bluetooth, C3D and LSL support are optional extras that load only when used. The TypeScript client has no runtime dependencies. The MATLAB toolbox is plain MATLAB files. The C++ client is C++17 with the standard library and the operating system's serial and socket calls. Everything is Apache 2.0, in one repository, with the tests next to the code.

## What is measured next

These parts are built and tested in the way the right column says. Running them on hardware, or in the named program, is the next measurement, and this page will show its result.

| Part | How it is tested today |
|---|---|
| TypeScript, MATLAB and C++ with a real FDT | All three pass the same byte and vocabulary vectors as the Python client, which streamed from a real FDT over USB and Bluetooth (2 November 2026, table above). Their own hardware run: not yet measured |
| C++ on Windows and macOS | The repository's checks build it and run its tests with Visual Studio 2022 on Windows (the simulator over TCP included) and with Apple Clang on macOS (a pseudo-terminal included); it also builds with MinGW-w64. With a real FDT on either: not yet measured |
| MATLAB itself | The toolbox is plain MATLAB code; its checks pass in GNU Octave 8. In MATLAB: not yet measured |
| Browser (Web Serial, Web Bluetooth) | Unit-tested against fake ports. With a device: not yet measured |
| Excel workbook | Power Query code written against the API contract and reviewed. Inside Excel: not yet measured |
| Sign of `fy` and `mx` | From Studio's configuration, which the CoP formula reproduces to 0.28 mm rms. One off-centre load recorded live and in Studio confirms it: not yet measured |
| OpenSim force direction | Round trip and axis mapping simulated. One known horizontal push confirms it: not yet measured |
| Sync modes (start on trigger, event frames) | A host asks the FDT for them (`get_sync_mode()`); a real FDT with the sync jack answered that probe (measured). Edge timing simulated, on hardware not yet measured |
| NOKOV XINGYING | Take sync, Remote Control and the analog plate worksheet follow XINGYING's manual and run end to end with the simulator; the SDK client runs against NOKOV's two published library builds and reads both frame layouts NOKOV's SDK has used; the plate file is checked byte for byte against one from XINGYING. With XINGYING running: not yet measured |

Guides that depend on hardware or outside software end with a "Tested on" line that uses the same three labels: **measured** (on real hardware or real recordings), **simulated** (on the simulator), or **not yet measured**.

## Where to go next

- [Names, units and axes](../units-and-axes/): what each value means.
- [Time, gaps and sync](../time-and-sync/)
- [Build without an FDT](../../start/simulator/): run the simulator yourself.
