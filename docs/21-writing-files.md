# 21 Writing files other tools read: CSV, C3D, OpenSim

Write a recording as CSV, C3D or OpenSim files that lab software can read, without hiding gaps.

The module `movetrics_fdt.writers` turns a recording in the [shared vocabulary](19-vocabulary-and-units.md) (the names, units and signs that every Movetrics client uses) into files that labs already use:

- **CSV**, a plain text table;
- **C3D**, a binary motion capture format;
- **OpenSim** `.mot`, the external loads file of the OpenSim simulation software.

One rule holds for all three: **a gap is never hidden.** A gap is a stretch with missing samples.

- CSV keeps the real times.
- C3D and OpenSim need a uniform clock (evenly spaced samples). They refuse a recording with gaps until you choose what to do: split it into parts (C3D, `gaps="split"`), or resample it with a flag column (OpenSim, `resample=True`).

Read a Studio export (or collect live samples), then write the files:

```python
from movetrics_fdt.files import read_studio_csv
from movetrics_fdt.writers import Recording, write_c3d, write_csv, write_mot

rec = Recording.from_studio(read_studio_csv("exam-channels.csv"))      # or Recording.from_samples(live_items, 2000)
write_csv(rec, "exam.csv")                                             # + exam.csv.json (units, gaps, events)
write_c3d(rec, "exam.c3d", gaps="split")                               # exam-part1.c3d, exam-part2.c3d if a gap
write_mot(rec, "exam.mot", external_loads={1: "calcn_l", 2: "calcn_r"}) # + exam_ExternalLoads.xml
```

## CSV

The file is a wide table (one row per instant) with the columns `t, p1_fx … p1_cop_y, p2_…, comb_…`.

- Values are in SI units with a decimal point.
- A cell is empty where nothing was measured or where the CoP (centre of pressure) is undefined (below 50 N).
- A companion file `<file>.json` holds the units, coordinate frame, metadata (rate, firmware, source), gaps and events.
- Rows keep the FDT time, so a hole shows as a jump in `t`.

## C3D: where the file puts the plate, and why

Measured on the 14 Oct 2026 exam (double platform), reading with ezc3d 1.6, the C3D library that OpenSim 4.x uses:

| C3D | CoP that ezc3d computes vs Studio's own CSV CoP |
|---|---|
| Written by `write_c3d` | within 0.30 mm rms on both plates and both axes, max 0.50 mm (the 1 mm rounding of the CSV) |

Two things decide whether a standard reader gets the CoP right:

1. The moments must be in N·mm, the unit of the plate geometry (CORNERS, ORIGIN), because a reader moves them with the mm offset without converting.
2. Fy and Mx must follow the C3D standard's plate convention. That convention matches the signs that the FDT sends in its stream, not the CSV signs of the shared vocabulary.

`write_c3d` therefore writes:

- `ANALOG`: `Fx1 Fy1 Fz1 Mx1 My1 Mz1` (then plate 2), at the FDT rate, with forces in N, moments in **N·mm** about the **top surface centre**, and the FDT's **stream signs**. The FDT's moments are about a point 30 mm below the top. The writer moves them up (Mx − 0.030·Fy, My + 0.030·Fx), so that `ORIGIN` can be 0 and no reader's sign convention for a non-zero `ORIGIN` matters.
- `FORCE_PLATFORM`: `USED`, `TYPE` 2, `CORNERS` (by default Studio's layout: plate 1 at x 0 to 350 mm, plate 2 at x 350 to 700 mm, y 0 to 600 mm, in Studio's corner order), `ORIGIN` (0, 0, 0), `CHANNEL`, and `ZERO` (0, 0: no baseline subtraction, because the FDT has already tared, which means zeroed).
- `EVENT`: sync edges and notes.
- `MOVETRICS`: the vocabulary version, the first `t` and the firmware.

A recording with gaps raises `GapError`. With `gaps="split"`, the writer makes one file per gap-free part, each with its true start time in `MOVETRICS:FIRST_T`.

The Movetrics Cloud C3D export uses the same convention. The SDK's tests and the Cloud's tests both run the fixture `python/tests/fixtures/k5_c3d_cop.json`.

**Two FDTs or another layout.** Set `rec.layout[plate]` to that plate's four corners in the lab, in mm, in Studio's order: (+x, +y), (−x, +y), (−x, −y), (+x, −y).

## OpenSim `.mot`

The columns are `time`, then for each plate n:

- `n_ground_force_vx/vy/vz`: force (N);
- `n_ground_force_px/py/pz`: point where the force acts (m);
- `n_ground_torque_x/y/z`: torque (N·m).

All are in OpenSim's ground frame, with **Y up**: X = lab x, Y = lab z, Z = −lab y.

- The point is the CoP in the lab.
- The torque is the free moment (the turning effect about the vertical) through the CoP: Tz = Mz − (x·Fy − y·Fx).
- Below 20 N (the `min_fz_n` argument), a plate's force and torque are written as 0 and its point as the plate centre, so OpenSim never applies noise at a wandering point.
- `external_loads={plate: body}` also writes the `ExternalLoads` XML file, which names the body of your model that each plate's force acts on. For a walking trial, you decide which foot is on which plate at each step.

Status: the vertical force, the CoP and the time base follow from the measured facts above. The horizontal forces follow the plate frame. Which way its +x and +y point relative to the plate's connector is not yet documented, so if your model uses them, check their direction once with a horizontal push along one plate edge. The file layout follows the OpenSim external loads documentation. A run through OpenSim itself is not yet measured.

## Other formats

- **XDF** comes from Lab Streaming Layer (LSL): record with LabRecorder ([LSL and sync helpers](22-lsl-and-sync.md)).
- **Parquet**: the stored signal file of a recording comes from the Movetrics Cloud API (`samples.parquet`, [Export formats](18-export-formats.md), section 6).
