---
title: Record with EMG and cameras
description: Put FDT force data on one time base with EMG, EEG, eye tracking or video, using Lab Streaming Layer (LabRecorder), sync pulses on SYNC IN and SYNC OUT, or the analog outputs. Also two FDTs as one four-plate system.
---

Record force data on the same time base as your EMG (muscle activity), EEG, eye tracking or video. The "time base" is the shared clock that lets you line up one system's samples with another's.

The FDT (Force Data Terminal) is the box the force plates plug into. The *host* is the computer that talks to it. Pick a route:

| Route | You need | What lines the data up |
|---|---|---|
| [Lab Streaming Layer](#without-a-cable-lab-streaming-layer) | No cable to the FDT. Python 3.10 or later on the computer the FDT is plugged into | LSL's clock synchronisation between computers |
| [Sync pulses](#with-a-cable-sync-pulses) | A cable to the FDT's SYNC IN or SYNC OUT socket (an FDT with a sync jack) | Each trigger edge is stamped on the same clock as the forces |
| [Analog outputs](#through-the-analog-outputs) | An FDT with the analog board and an amplifier or data acquisition (DAQ) card with voltage inputs | The other system records the plates as voltages |

[Two FDTs as one four-plate system](#two-fdts-as-one-four-plate-system) is at the end of this page.

## Without a cable: Lab Streaming Layer

Lab Streaming Layer (LSL) is a free system that sends data streams over the network with time stamps. Its recorder, LabRecorder, records every LSL stream on the network into one XDF file (its file format): the FDT next to Noraxon (through its LSL bridge), PLUX OpenSignals, EEG amplifiers and many more. Systems without an LSL app of their own, Delsys Trigno for example, line up with the FDT through the sync jack or the analog outputs instead (below).

### Record

1. Clone the SDK, because the example script is in the repository: `git clone https://github.com/movetrics/sdk`. Run the next commands from the folder that now holds `sdk`.
2. Install the package and start the stream:

```sh
pip install "movetrics-fdt[lsl,serial] @ git+https://github.com/movetrics/sdk#subdirectory=python"
python examples/python/lsl_stream.py --port COM3 --rate 2000      # or --simulate to try without an FDT
```

3. Start LabRecorder, tick `Movetrics FDT plate 1`, `plate 2` and `markers`, and record.
4. Load the file with `pyxdf.load_xdf()` in Python or `load_xdf` in MATLAB.

**You should see:** the script prints that it is streaming to LSL, and names the streams. LabRecorder lists the same names.

With two FDTs, run the script once for each with `--device A` and `--device B`; LabRecorder then lists `Movetrics FDT A plate 1`, `Movetrics FDT B plate 1` and so on.

### From a web page or MATLAB

The streams are the same from either.

- **Web page.** A page that reads the FDT in the browser cannot publish LSL itself, so it sends its samples with `LslRelay` (TypeScript) to `movetrics-fdt lsl-relay` on the same computer (`pip install "movetrics-fdt[relay] @ git+https://github.com/movetrics/sdk#subdirectory=python"`).
- **MATLAB.** `movetrics.LslBridge` publishes the streams with [liblsl-Matlab](https://github.com/labstreaminglayer/liblsl-Matlab): `bridge.push(fdt.read(0.05))` in a loop.

[Relay and MATLAB details](../../reference/22-lsl-and-sync/).

### Next to Noraxon EMG

Noraxon's own bridge, [Noraxon-LSL](https://github.com/Noraxon/Noraxon-LSL), publishes the EMG channels of its myoRESEARCH (MR) software to LSL from the MR computer. Tick them in LabRecorder next to the FDT's streams. The steps are in the [reference](../../reference/22-lsl-and-sync/) (with Noraxon hardware: not yet measured).

### How well the streams line up

Each sample's time is the FDT's own stamp mapped onto the LSL clock with a fitted offset and drift (the steady difference between the two clocks, and how fast it changes), so USB delivery jitter (the irregular delay of up to 16 ms) does not enter the data. LSL aligns the clocks of different computers to about a millisecond on one machine or a local network. The plate data also carries a constant delay that LSL cannot remove, mostly the time the FDT takes to send a frame (10.4 to 14.5 ms, depending on the stream rate). When that matters, measure the delay with an event that both devices see, such as a tap on the plate, or record a sync pulse. [Details](../../reference/22-lsl-and-sync/).

To put the plates into a camera system's C3D after the take, placed in the lab and lined up in time, see [Plates in your camera's C3D](../camera-c3d/). With NOKOV's XINGYING motion capture, `movetrics-fdt nokov-record` writes an FDT file for every XINGYING take, and `--lsl` publishes the FDT on LSL at the same time. See [Work with NOKOV XINGYING](../nokov/).

## With a cable: sync pulses

A sync pulse is a short electrical signal that every device records, so you can line them up afterwards. One system starts the session and gives the trigger, and every other device records it. Usually that is your EMG or camera system.

### Check that your FDT has sync

The sync routes use the FDT's sync modes. Ask the FDT whether it has them: `get_sync_mode()` returns `None` when it does not, so your program never has to guess from a version number. The clients and the simulator implement every mode (start the simulator with `--profile sync`). `align()` reports its residual and every missed edge, so each recording shows how well it lined up. Edge timing on a real FDT: not yet measured. When a study's timing depends on it, record one test session first and read the residual.

### When your system gives the trigger

1. Wire its trigger or sync output to the FDT's SYNC IN.
2. Switch on event frames before you start the stream (the call is refused while a stream runs):

```python
from movetrics_fdt import SyncMode

await fdt.set_sync_mode(SyncMode.EVENT_FRAMES)       # every SYNC IN edge arrives as an Event
# or let the stream also wait for the first edge:
# await fdt.set_sync_mode(SyncMode.EVENT_FRAMES | SyncMode.START_ON_RISE)
await fdt.start_stream()
```

Here `fdt` is your `FdtClient`. Every edge (a change of the signal from low to high, or back) arrives with its exact FDT time, finer than one sample. Because edges and forces share the FDT's clock, the delay between the FDT and your computer drops out.

3. After the recording, line the FDT up with your system:
   - `movetrics_fdt.sync.edge_times(items, "sync_in_rise")` lists the edges from what `fdt.samples()` returned.
   - `align()` takes these times and your system's own record of the same trigger (at least two edges on each), and gives offset, drift and residual (the error that is left after the fit).

Record with the FDT's low-pass off when milliseconds matter (`set_rate(rate, 0)`): a filter's delay stays in the forces.

**Pulse length.** SYNC IN counts an edge only when it comes at least 0.5 ms after the last one it counted (this wait is called the debounce), so a pulse shorter than 1 ms can be lost. If your trigger box offers a short and a long pulse, choose the long one. For short pulses, lower the debounce: `set_sync_mode(mode, debounce_ticks=1)` (0.1 ms) counts pulses from 0.2 ms.

### When the FDT gives the trigger

If your system has a trigger input but no output, the FDT can lead: `SyncMode.PULSE_TRAIN | SyncMode.EVENT_FRAMES` sends a pulse on SYNC OUT every second while it streams (period and width adjustable), each one reported with its FDT time. SYNC OUT drives 3.3 V, a valid high level for TTL (common logic-level) inputs; an input specified for 5 V only needs a level shifter in the cable.

## Through the analog outputs

FDTs with the analog board put each plate's forces, moments and centre of pressure on sixteen ±10 V outputs (A1 to A8 plate 1, A9 to A16 plate 2) that an EMG amplifier's auxiliary inputs or a DAQ card can record.

| Signal | Scale |
|---|---|
| Fz | 800 N per volt |
| Fx and Fy | 200 N per volt |
| Moments | 72 N·m per volt |

In Python, convert a voltage back to a named value:

```python
from movetrics_fdt.analog import to_vocabulary
plate, name, value = to_vocabulary("A1", 0.205)     # (1, "fz", 164.0)
```

Know these before you use the analog outputs in a study:

- **Speed and delay.** The outputs update at most 500 times per second and come out about 16 to 19 ms after the force at Studio's settings (11 to 13 ms with the FDT's low-pass off; computed). A trigger on SYNC IN does not reach them yet, so measure that delay once with a tap test (hit the plate with something that also sends a signal to your recording system) and subtract it, or use the digital route for timing.
- **Centre of pressure.** It comes in 1 cm steps, so compute it from the forces and moments instead.
- **Signs.** A3, A5, A11, A13 (Fy, Mx) have the opposite sign to Studio and our files.

For every session:

- **Zero.** Zero differs from unit to unit by up to tens of mV, so record a few seconds with the plates empty and subtract each channel's mean.
- **Studio restarts the FDT.** Keep the plates empty when Movetrics Studio starts a test, because it restarts the FDT, which takes its zero then.

**Limits of the moment outputs.** They need firmware 1.2.8.21 or later (before that they read 100 times too large), and on an F1-3D S plate Mz is computed from Fx, not measured.

**Planned:** analog outputs without the FDT's low-pass, and the SYNC IN trigger sent out with the analog forces, so that it reaches your system exactly as late as they do and the delay cancels.

[Full scale table, timing and limits](../../reference/23-analog-outputs/).

## Two FDTs as one four-plate system

1. Run a cable from FDT A's SYNC OUT to FDT B's SYNC IN.
2. With both streams stopped, set FDT A to send the pulse train (`SyncMode.PULSE_TRAIN | SyncMode.EVENT_FRAMES`) and FDT B to report each pulse (`SyncMode.EVENT_FRAMES`).
3. Start both streams and record both.
4. `movetrics_fdt.sync.merge()` puts B's plates onto A's clock as plates 3 and 4, and returns the residual.

[The steps in detail](../../reference/22-lsl-and-sync/). Simulated (two simulated FDTs, B's clock 40 ppm fast: every pulse matched, offset within 1 ms).

**Tested on:** LSL end to end with a real LSL inlet and the simulator, from Python, from the TypeScript client through the relay, and from the MATLAB toolbox in GNU Octave; alignment and merging on simulated clocks (simulated). The Python client that feeds the LSL bridge streamed from a real FDT without a lost sample (measured). A session with a real FDT in LabRecorder, from a browser, or in MATLAB itself: not yet measured.

## Where to go next

- [Time, gaps and sync](../../concepts/time-and-sync/): why every time comes from the FDT's clock.
- [Plates in your camera's C3D](../camera-c3d/)
- [Work with NOKOV XINGYING](../nokov/)
