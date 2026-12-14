---
title: Record with EMG and cameras
description: Lab Streaming Layer for LabRecorder, and sync pulses for sample-level alignment.
---

Two ways to put force data on one time base with EMG, EEG, eye tracking or video.

## Without a cable: Lab Streaming Layer

LabRecorder records every LSL stream on the network into one XDF file: the FDT next to Noraxon (through its LSL bridge), PLUX OpenSignals, EEG amplifiers and many more. Systems without an LSL app of their own, Delsys Trigno for example, line up with the FDT through the sync jack or the analog outputs instead (below).

```sh
pip install "movetrics-fdt[lsl,serial] @ git+https://github.com/movetrics/sdk#subdirectory=python"
python examples/python/lsl_stream.py --port COM3 --rate 2000      # or --simulate to try without an FDT
```

Then start LabRecorder, tick `Movetrics FDT plate 1`, `plate 2` and `markers`, and record. Load with `pyxdf.load_xdf()` in Python or `load_xdf` in MATLAB.

With two FDTs, run the script once for each with `--device A` and `--device B`; LabRecorder then lists `Movetrics FDT A plate 1`, `Movetrics FDT B plate 1` and so on.

From a web page or MATLAB, the streams are the same. A page that reads the FDT in the browser cannot publish LSL itself, so it sends its samples with `LslRelay` (TypeScript) to `movetrics-fdt lsl-relay` on the same computer (`pip install "movetrics-fdt[relay] @ git+https://github.com/movetrics/sdk#subdirectory=python"`). In MATLAB, `movetrics.LslBridge` publishes them with [liblsl-Matlab](https://github.com/labstreaminglayer/liblsl-Matlab): `bridge.push(fdt.read(0.05))` in a loop. [Relay and MATLAB details](../../reference/22-lsl-and-sync/).

Next to Noraxon EMG: Noraxon's own bridge, [Noraxon-LSL](https://github.com/Noraxon/Noraxon-LSL), publishes the EMG channels of its myoRESEARCH software to LSL from the MR computer. Tick them in LabRecorder next to the FDT's streams. The steps are in the [reference](../../reference/22-lsl-and-sync/) (with Noraxon hardware: not yet measured).

Each sample's time is the FDT's own stamp mapped onto the LSL clock with a fitted offset and drift, so USB delivery jitter (up to 16 ms) does not enter the data. Alignment between devices is as good as LSL's own clock sync between computers, typically about a millisecond on one machine or a local network. [Details](../../reference/22-lsl-and-sync/).

To put the plates into a camera system's C3D after the take, placed in the lab and lined up in time, see [Plates in your camera's C3D](../camera-c3d/).

With NOKOV's XINGYING motion capture, `movetrics-fdt nokov-record` writes an FDT file for every XINGYING take, and `--lsl` publishes the FDT on LSL at the same time. [Work with NOKOV XINGYING](../nokov/).

## With a cable: sync pulses

One system starts the session and gives the trigger, and every other device records it. Usually that is your EMG or camera system: wire its trigger or sync output to the FDT's SYNC IN, and switch on event frames before you start the stream:

```python
from movetrics_fdt import SyncMode

await fdt.set_sync_mode(SyncMode.EVENT_FRAMES)       # every SYNC IN edge arrives as an Event
# or let the stream also wait for the first edge:
# await fdt.set_sync_mode(SyncMode.EVENT_FRAMES | SyncMode.START_ON_RISE)
await fdt.start_stream()
```

Every edge arrives with its exact FDT time, finer than one sample. Because edges and forces share the FDT's clock, the delay between the FDT and your computer drops out. `movetrics_fdt.sync.edge_times(items, "sync_in_rise")` lists the edges from what `fdt.samples()` returned, and `align()` gives offset, drift and residual against your system's own record of the same trigger. Record with the FDT's low-pass off when milliseconds matter (`set_rate(rate, 0)`): a filter's delay stays in the forces.

**Pulse length.** SYNC IN counts an edge only when it comes at least 0.5 ms after the last one it counted, so a pulse shorter than 1 ms can be lost. If your trigger box offers a short and a long pulse, choose the long one. For short pulses, lower the debounce: `set_sync_mode(mode, debounce_ticks=1)` (0.1 ms) counts pulses from 0.2 ms.

**When the FDT gives the trigger.** If your system has a trigger input but no output, the FDT can lead: `SyncMode.PULSE_TRAIN | SyncMode.EVENT_FRAMES` sends a pulse on SYNC OUT every second while it streams (period and width adjustable), each one reported with its FDT time. SYNC OUT drives 3.3 V, a valid high level for TTL inputs; an input specified for 5 V only needs a level shifter in the cable.

This uses the FDT's sync modes. Your program asks the FDT whether it has them (`get_sync_mode()` returns `None` when it does not), so it never has to guess from a version number. The clients and the simulator implement every mode, and `align()` reports its residual and every missed edge, so each recording shows how well it lined up. Edge timing on a real FDT: not yet measured. When a study's timing depends on it, record one test session first and read the residual.

## Through the analog outputs

FDTs with the analog board put each plate's Fz, Fx, Fy, moments and centre of pressure on sixteen ±10 V outputs (A1 to A8 plate 1, A9 to A16 plate 2) that an EMG amplifier's auxiliary inputs or a DAQ card can record. Fz is 800 N per volt, Fx and Fy 200 N per volt, moments 72 N·m per volt. In Python:

```python
from movetrics_fdt.analog import to_vocabulary
plate, name, value = to_vocabulary("A1", 0.205)     # (1, "fz", 164.0)
```

Three things to know before you use them in a study: they update at most 500 times per second and come out about 16 to 19 ms after the force at Studio's settings (11 to 13 ms with the FDT's low-pass off; computed), and a trigger on SYNC IN does not reach them yet, so measure that delay once with a tap test and subtract it, or use the digital route for timing; the centre of pressure comes in 1 cm steps, so compute it from the forces and moments instead; and A3, A5, A11, A13 (Fy, Mx) have the opposite sign to Studio and our files. Two more for every session: zero differs from unit to unit by up to tens of mV, so record a few seconds with the plates empty and subtract each channel's mean; and keep the plates empty when Movetrics Studio starts a test, because it restarts the FDT, which takes its zero then. The moment outputs need firmware 1.2.8.21 or later (before that they read 100 times too large), and on an F1-3D S plate Mz is computed from Fx, not measured. Planned: analog outputs without the FDT's low-pass, and the SYNC IN trigger sent out with the analog forces, so that it reaches your system exactly as late as they do and the delay cancels. [Full scale table, timing and limits](../../reference/23-analog-outputs/).

## Two FDTs as one four-plate system

A cable from FDT A's SYNC OUT to FDT B's SYNC IN. FDT A sends the pulse train, FDT B reports each pulse; `movetrics_fdt.sync.merge()` puts B's plates 3 and 4 onto A's clock and returns the residual. [The steps](../../reference/22-lsl-and-sync/). Simulated (two simulated FDTs, B's clock 40 ppm fast: every pulse matched, offset within 1 ms).

**Tested on:** LSL end to end with a real LSL inlet and the simulator, from Python, from the TypeScript client through the relay, and from the MATLAB toolbox in GNU Octave; alignment and merging on simulated clocks (simulated). The Python client that feeds the LSL bridge streamed from a real FDT without a lost sample (measured). A session with a real FDT in LabRecorder, from a browser, or in MATLAB itself: not yet measured.
