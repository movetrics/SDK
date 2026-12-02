---
title: Why you can trust it
description: How the SDK is built and checked, which numbers were measured against independent references, and what has not been run yet.
---

Force data is only useful if the numbers are right and their limits are known. This page is for the person who has to decide whether to build on the SDK: what makes it reliable, what was measured, and what is still open. We would rather tell you what we have not checked than have you find out in your data.

## One contract, three languages, the same test data

![One contract, one set of test data, every client](/diagrams/contract.svg)

The SDK starts from a written contract, not from a client library. The [reference](../../reference/00-overview/) describes every byte the FDT sends and accepts, and the [vocabulary](../../reference/19-vocabulary-and-units/) fixes the names, units, axes and signs every client must produce. From that contract come shared test files (`vectors/`): 53 byte-level cases for framing, the stream, status replies, the version probe and the checksum, 7 vocabulary cases that turn frames into samples, gaps and events, 3 clock-mapping cases that put FDT stamps on the Lab Streaming Layer clock, plus golden files for sync events and for the C3D writer. Each case is an input and the exact output it must give.

The Python client runs all of those files in its test suite; the TypeScript client runs all but the clock map, which it leaves to the Python relay; the MATLAB toolbox runs the checksum, stream, vocabulary, sync and clock-map files, the parts it uses; the C3D golden file is read by the Python writer's tests. A generated report, [CONFORMANCE.md](https://github.com/movetrics/sdk/blob/main/CONFORMANCE.md), says for each file and each client whether it was read and passed, and never marks a file as passed for a client that does not read it. Today: Python 317 tests, TypeScript 214, MATLAB (run in GNU Octave) 68 checks, all passing. A Python test that needs an optional library (pyserial, bleak, ezc3d, pylsl, websockets, NOKOV's SDK library) is skipped when that library is not installed, and says which one; the MATLAB end-to-end LSL check runs only with liblsl-Matlab on the path.

So a team that writes its own client, in C#, Swift or Rust, has a finish line: pass the same vectors and it decodes the FDT exactly as the reference clients do.

## Measured against independent references

| Check | Reference | Result |
|---|---|---|
| Centre of pressure from forces and moments | Studio's CoP columns on two real exports | 0.28 mm rms (measured) |
| Combined centre of pressure of two plates | Studio's combined columns | 0.29 mm rms (measured) |
| C3D files read back by ezc3d, the C3D library OpenSim uses | Studio's CSV of the same recording | 0.24 to 0.29 mm rms, worst sample 0.50 mm (measured) |
| Analog outputs (FDTs with the analog board) | A meter on the output pins against the digital values | within 1 % at 164 N and 24.6 N·m, one unit (measured by the hardware maker) |
| 2,000 samples per second per plate over USB | Frame counters on the FDT, firmware 1.2.8.1 and later | no frame lost (measured with the firmware team's tools) |
| 2,000 samples per second per plate with this SDK | The simulator over a pseudo-terminal, two plates | no sample lost (simulated) |
| 2,000 samples per second per plate with this SDK over USB | A real FDT (firmware 1.2.8.24, the sync build, two plates), three runs of 30 s on a Mac | no sample lost; opening the port does not reset the FDT (measured) |
| Bluetooth with this SDK from a desktop | The same FDT from an M1 MacBook Pro | 100 to 500 per second per plate complete; 1,000 drops the link within a second; a dropped link leaves the stream stopped (measured) |
| Lab Streaming Layer timing | The simulator into a local LSL inlet, with clock drift | drift 0.13 ppm, residual 0.012 ms (simulated) |
| LSL from a web page | The TypeScript client in Node on the simulator, through the relay to an LSL inlet, 8 s at 1,000 per second per plate | 8,000 of 8,000 samples of plate 1; stamps within 0.07 ms of the 1 ms spacing after the warm-up (simulated) |
| LSL from MATLAB | movetrics.LslBridge in GNU Octave 8.4 with liblsl-Matlab, 20 ms reads arriving 3 to 13 ms late | every sample delivered; stamps within 0.2 ms of the 1 ms spacing after the warm-up (simulated) |
| Takes cut by NOKOV XINGYING | Start and stop messages in the manual's format, sent with `nokov-control` over local UDP to `nokov-record` on the simulator, 1,000 per second per plate | a 2.16 s take held 2,162 samples per plate (simulated) |
| Plates added to camera systems' C3D files (`merge-c3d`) | 23 C3D files from other makers' systems (Vicon, Qualisys, BTS, Motion Analysis, Codamotion and others), read back with ezc3d | their markers, analog channels and plates unchanged; the added plate's force within 0.1 N and CoP within 0.1 mm of what was written (computed) |
| Clocks lined up by rod taps (`merge-c3d`) | Synthetic takes with a known offset and 80 ppm drift, camera rates 100 to 250 Hz | offset within about 0.2 ms; CoP within 0.1 mm of the rod tip (simulated) |

For C3D, the SDK's writer moves the moments to the plate surface and sets the origin explicitly, so a standard reader (ezc3d, the library OpenSim uses) puts the centre of pressure within half a millimetre of the CSV (measured).

## Safe by construction

The FDT also accepts commands that update firmware, write calibration, reset the device or change how the plates are polled. The clients cannot send them. They implement eight commands (start, stop, status, firmware version, keep-alive, sample rate, and the two sync-mode commands), and every other code is listed in `commands.py` and `commands.ts` with the reason it is left out; asking for one raises an error before a byte is written. Through these clients an application can start and stop the stream and set the sample rate, the sleep timer and the sync mode; it cannot update firmware, write calibration or re-zero the plates.

## Nothing hidden

- **Time comes from the FDT's own clock**, not from when the computer happened to read the data, so USB or Bluetooth jitter does not move a sample.
- **Gaps are reported, never filled.** A missing stretch shows up as a `Gap` with its length; the files say where it was. Some exports smooth a hole over with a uniform time grid; this SDK does not.
- **Every result from the Cloud names its method and version**, so a number can be traced to the calculation that made it.

## Small and inspectable

The Python core uses only the standard library; USB, Bluetooth, C3D and LSL support are optional extras that load only when used. The TypeScript client has no runtime dependencies. The MATLAB toolbox is plain MATLAB files. Everything is Apache 2.0, in one repository, with the tests next to the code.

## Not yet done

| Part | Status |
|---|---|
| TypeScript and MATLAB against a real FDT | Not yet. The Python client ran against a real FDT on 2 November 2026, over USB and Bluetooth (see the table above) |
| MATLAB itself | Tested in GNU Octave 8, not yet in MATLAB |
| Browser (Web Serial, Web Bluetooth) | Written and unit-tested; not yet run with a device |
| Excel workbook | Built and its Power Query code read through; not yet opened in Excel itself |
| Sign of `fy` and `mx` | Follows Studio's configuration; not yet checked with one known off-centre load on both sides |
| OpenSim force direction | Round trip and axis mapping simulated; not yet checked with a known horizontal load |
| Sync modes (start on trigger, event frames) | Need firmware with the sync jack; the SDK finds them by asking the FDT, not by version number. Not yet measured on hardware |
| NOKOV XINGYING | Take sync, Remote Control and the analog plate worksheet follow XINGYING's manual and ran with the simulator; the SDK client ran against NOKOV's two published library builds without a server. None has run with XINGYING |

Each page in these docs carries its own "Tested on" line with the same three words: **measured** (on real hardware or real recordings), **simulated** (on the simulator), or **not yet**.
