# Movetrics for MATLAB

Use this MATLAB package, `+movetrics`, to read force plate data live from a Movetrics FDT, from Movetrics Studio files or from Movetrics Cloud.

The FDT (Force Data Terminal) is the box the force plates connect to. Movetrics Studio is the desktop recorder, and Movetrics Cloud is the online service that stores recordings and computes results. Find what you have in the first column:

| You have | Use | Needs |
| --- | --- | --- |
| An FDT on USB, and you want the live stream | `movetrics.Fdt` (`setRate`, `start`, `read`, `stop`) | MATLAB R2019b+ (`serialport`) |
| Files exported by Movetrics Studio | `movetrics.readStudioCsv`, `readStudioDetails`, `readStudioC3d`, `plateCop`, `writeMot` (OpenSim .mot) | C3D: [ezc3d](https://github.com/pyomeca/ezc3d) |
| Recordings in Movetrics Cloud | `movetrics.Cloud` (`recordings`, `samples`, `results`) | an access token, MATLAB R2016b+ |
| The live stream in LabRecorder (the recorder of Lab Streaming Layer, LSL), next to EMG or EEG | `movetrics.LslBridge` (`push`, `mark`, `stats`, `close`) | [liblsl-Matlab](https://github.com/labstreaminglayer/liblsl-Matlab) |

To start, add the folder to the path (`addpath('matlab')` from the repository root) and run one of the scripts in `examples/`:

- `record_live.m` records 10 s from the FDT and plots the vertical force of each plate.
- `import_studio.m` imports a Movetrics Studio export and plots force and centre of pressure (CoP).
- `lsl_stream.m` streams the FDT to LSL.
- `cloud_results.m` reads results and samples from Movetrics Cloud.

Units, axes, timestamps and the CoP formula are in [Export formats](../docs/18-export-formats.md).

## Live stream

This script sets the rate, turns on two sync modes, records 10 seconds and stops:

```matlab
fdt = movetrics.Fdt("COM5");      % close Movetrics Studio first: one app on the port at a time
fdt.setRate(2000, 0);              % frames/s per plate (50-2000), low-pass cutoff in Hz (0 = off)
m = movetrics.syncModes();         % optional: sync modes (firmware with the sync jack only)
fdt.setSyncMode(bitor(m.START_ON_RISE, m.EVENT_FRAMES));
fdt.start();
data = fdt.read(10);
fdt.stop();
```

`setRate` works on Movetrics firmware 1.2.8.0 and later and refuses older firmware. The FDT forgets the rate when it resets. After a reset it streams at its default (1,000 frames/s per plate from firmware 1.2.8.8, 500 before) with a 50 Hz low-pass filter.

`read` returns a struct with the names and units that every Movetrics client uses (the [shared vocabulary](../docs/19-vocabulary-and-units.md)), one row per sample:

| Field | Meaning |
| --- | --- |
| `plate`, `ticks`, `time_s`, `t` | plate 1 or 2; the FDT's clock in 0.1 ms ticks; `t` = `time_s` in seconds from START (the command that starts the stream) |
| `fx fy fz` | force in N, in the plate frame (the plate's own axes). `fy` is the wire value (as the FDT sends it) with the sign changed |
| `mx my mz` | moment in N*m, in the plate frame. `mx` is the wire value with the sign changed |
| `cop_x cop_y` | centre of pressure in m from the plate centre; NaN when the vertical force is below 50 N |
| `raw` | the six integers as the FDT sends them, columns forceX forceY forceZ momentX momentY momentZ |
| `events` | struct array of event frames: `t`, `stamp`, `type`, `name`, `source`, `count`, `offset_us`, `detail`, `mode` |
| `gaps` | struct array of holes (missing samples, never filled): `plate`, `start_t`, `end_t`, `missing` |

Older versions of this toolbox returned the wire values in `fy` and `mx`. If your code expects Movetrics Studio's signs, it now gets them without changes. If your code needs the `raw` values it used to read from `fy` or `mx`, read them from `raw`.

`setSyncMode` needs firmware with the sync jack, which syncs the FDT with other equipment. On firmware without the sync jack it stops with an error that names NACK 7 (the FDT's "unknown command" error).

## Lab Streaming Layer

LSL records data streams from several devices on one clock. `movetrics.LslBridge` publishes the FDT's live stream to LSL, so LabRecorder records it next to EMG, EEG or eye tracking. The streams are the same as from the Python SDK ([LSL and sync](../docs/22-lsl-and-sync.md)). It needs [liblsl-Matlab](https://github.com/labstreaminglayer/liblsl-Matlab) on the path.

```matlab
bridge = movetrics.LslBridge(2000, [1 2], 'Firmware', fdt.firmware);   % 'Device', 'B' for a second FDT
fdt.start();
while true, bridge.push(fdt.read(0.05)); end      % short reads: the clock mapping uses when each read returned
```

`movetrics.ClockMap` maps each sample's FDT time onto the LSL clock, and the result is the sample's LSL timestamp. It follows the method in [LSL and sync](../docs/22-lsl-and-sync.md) and is checked against `vectors/clock_map.json`.

While the bridge runs:

- `bridge.StreamNames` lists what to tick in LabRecorder.
- `bridge.mark('jump 3')` adds a note.
- `bridge.stats()` gives the clock drift and the residual (how far the samples are from the fitted clock line).
- `bridge.close()` takes the streams off the network.

The full script is `examples/lsl_stream.m`.

## Files: CoP and OpenSim

`movetrics.writeMot(path, t, plates)` writes an OpenSim external-loads file (the forces OpenSim applies to a body model) from per-plate samples in the plate frame. The force is that of the floor on the person. It places plates 1 and 2 side by side, with their middles at (0.175, 0.300) m and (0.525, 0.300) m. A plate with the field `noTwist = true` (F1-3D S) gets no torque.

`writeMot` refuses a recording with a gap, or with a missing value on one plate, because OpenSim needs evenly spaced samples (a uniform clock) and a missing sample is not 0 N. It does not resample.

## Tested

The toolbox is plain MATLAB code, tested in GNU Octave 8.4 (in MATLAB itself not yet measured).

`tests/run_tests.m` runs with no hardware. It uses:

- the SDK's byte vectors (input bytes and expected values),
- the sync event vectors (`python/tests/fixtures/sync_events.json`),
- the clock-mapping vectors,
- the Studio excerpts (short parts of Movetrics Studio files),
- a reference `.mot` file made with Python (`tests/mot_reference.py`, needs python3),
- `tests/MockSerialPort.m`, a stand-in for the serial port that answers the host commands.

With liblsl-Matlab on the path it adds one more check: `movetrics.LslBridge` end to end through real LSL outlets and inlets (run in Octave 8.4 with liblsl 1.18).

`tests/live_simulator_test.m` runs `movetrics.Fdt` against the SDK simulator (`python3 -m movetrics_fdt simulate --pty PATH --profile sync`). It needs a serial port class: MATLAB R2019b+ or the Octave `instrument-control` package.

The Cloud tests run when `MOVETRICS_TEST_BASE` names a test server (`tests/mock_api.py`).

Not yet measured: a real FDT (the Python client, which shares the byte vectors, has streamed from one without a lost sample) and `readStudioC3d`, which needs ezc3d's MATLAB binding (the Python reader was checked on the real C3D of 14 October 2026).

```sh
octave --no-gui --eval "run tests/run_tests.m"
octave --no-gui --eval "pkg load instrument-control; run tests/live_simulator_test.m"   # needs the package
```
