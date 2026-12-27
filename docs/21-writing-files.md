# 21 Writing files other tools read: CSV, C3D, OpenSim

Write a recording as CSV, C3D or OpenSim files that lab software can read, without hiding gaps.

The module `movetrics_fdt.writers` turns a recording in the [shared vocabulary](19-vocabulary-and-units.md) (the names, units and signs that every Movetrics client uses) into files that labs already use:

- **CSV**, a plain text table;
- **C3D**, a binary motion capture format;
- **OpenSim** `.mot`, the external loads file of the OpenSim simulation software.

One rule holds for all three: **a gap is never hidden.** A gap is a stretch with missing samples.

- CSV keeps the real times.
- C3D and OpenSim need a uniform clock (evenly spaced samples). They refuse a recording with gaps until you choose what to do: split it into parts (C3D, `gaps="split"`), close holes of up to 20 ms with straight lines and count them in the file (C3D, `gaps="fill"`), or resample it with a flag column (OpenSim, `resample=True`).
- A sample that is missing on one plate only is a gap too. It is never written as 0 N.
- Rows that repeat the row before them in everything, the time included, are left out of C3D and OpenSim files. So is a ragged end: up to 20 ms at the start or end in which one plate has no sample yet, or no more.

C3D and OpenSim files hold **the force of the floor on the person**, because that is what body models expect. The plates measure the opposite, the push of the person on the plate, and the CSV keeps it that way.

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
- The `comb_` columns are all plates of the recording as one plate, about the middle of their centres, with x to the right and y to the back. They come when `rec.layout` places every plate. `comb_mz` stays empty when one of the plates measures no twist (F1-3D S).
- A companion file `<file>.json` holds the units, coordinate frame, metadata (rate, firmware, source), gaps, events and the layout.
- Rows keep the FDT time, so a hole shows as a jump in `t`.

## C3D: where the file puts the plate, and why

Measured on the 14 Oct 2026 exam (double platform), reading with ezc3d 1.6, the C3D library that OpenSim 4.x uses:

| C3D | CoP that ezc3d computes vs Studio's own CSV CoP |
|---|---|
| Written by `write_c3d` | within 0.30 mm rms on both plates and both axes, max 0.50 mm (the 1 mm rounding of the CSV) |

Three things decide whether a standard reader gets force and CoP right:

1. The moments must be in N·mm, the unit of the plate geometry (CORNERS, ORIGIN), because a reader moves them with the mm offset without converting.
2. The channels must be the force of the floor on the person in the plate's own axes, with z pointing down into the plate. So Fz is negative while somebody stands there.
3. The corners must describe the plate in a right-handed room, and their order must match the plate's axes.

`write_c3d` therefore writes:

- `ANALOG`: `Fx1 Fy1 Fz1 Mx1 My1 Mz1` (then plate 2), at the FDT rate, with forces in N and moments in **N·mm** about the **top surface centre**. In the FDT's own stream signs, each channel is −1 times the measured value, after the moments are moved up from the FDT's reference 30 mm below the top (Mx − 0.030·Fy, My + 0.030·Fx). `ORIGIN` is then 0, and no reader's sign convention for a non-zero `ORIGIN` matters.
- `FORCE_PLATFORM`: `USED`, `TYPE` 2, `CORNERS`, `ORIGIN` (0, 0, 0), `CHANNEL`, and `ZERO` (0, 0: no baseline subtraction, because the FDT has already tared, which means zeroed).
- `EVENT`: sync edges and notes. More than 255 go on in `LABELS2`, `TIMES2` and so on, because one list of a C3D file holds 255.
- `MOVETRICS`: the vocabulary version, the first `t`, the firmware, `ACTS_ON` (`person`), `FILLED` (rows closed by `gaps="fill"`), `LEFT_OUT` (samples at the end that made no whole frame), `TRIMMED` (rows of a ragged end, up to 20 ms, in which not every plate had a sample) and `NO_TWIST` (plates that measure no twist).

**The room.** X points to the right, Y to the front and Z up. The default is a pair of F1-3D plates side by side: plate 1 at X 0 to 350 mm, plate 2 at X 350 to 700 mm, Y 0 to 600 mm. A plate's own x points to the right, its y to the back. A Studio exam with its `-configuration.csv` gives the place, size and orientation of each plate ([Export formats](18-export-formats.md), section 5.1).

**Long recordings.** A C3D file counts at most 65,535 frames. A longer recording gets several samples per frame, as camera systems do: `POINT:RATE` is then a fraction of `ANALOG:RATE`, and no sample is lost but up to a few at the very end (`LEFT_OUT`).

**F1-3D S.** This plate measures no twist about the vertical; its FDT sends 0.02 m · Fx as `mz`. The writer puts in the Mz that means no twist at the CoP. `Recording.from_studio` knows the model from the configuration. For a live recording, set `rec.no_twist = frozenset({1, 2})`, or call `rec.set_configuration(read_studio_configuration(path))` with the configuration of an exam on the same plates. The files keep it: a CSV with its `.csv.json` and a C3D give layout and `no_twist` back when `merge-c3d` reads them.

A recording with gaps raises `GapError`. With `gaps="split"`, the writer makes one file per gap-free part, each with its true start time in `MOVETRICS:FIRST_T`.

**Files written before 24 Dec 2026** hold the push on the plate, in a room that is mirrored front to back. Vertical force and CoP on the plate are right in them; a push to the side or to the front points the wrong way. Write such files again from the recording. `merge-c3d` still reads both kinds: only the new ones have `MOVETRICS:ACTS_ON`.

The Movetrics Cloud C3D export uses the same convention. The SDK's tests and the Cloud's tests both run the fixture `python/tests/fixtures/k5_c3d_cop.json`.

**Two FDTs or another layout.** Set `rec.layout[plate]` to that plate's four corners in the room, in mm, in the order of the plate's own axes: (+x, +y), (−x, +y), (−x, −y), (+x, −y). For a plate that lies as usual (x right, y to the back), these are the right rear, left rear, left front and right front corner. A plate turned by 180 degrees starts at its left front corner. Corners that would mirror the plate are refused.

## OpenSim `.mot`

The columns are `time`, then for each plate n:

- `n_ground_force_vx/vy/vz`: force (N);
- `n_ground_force_px/py/pz`: point where the force acts (m);
- `n_ground_torque_x/y/z`: torque (N·m).

All are in OpenSim's ground frame, with **Y up**: X = room X (right), Y = up, Z = −room Y (to the back).

- The force is that of the floor on the person. SDK versions before 24 Dec 2026 wrote the push on the plate, with X and Z the wrong way round and the point mirrored front to back: write the file again.
- The point is the CoP in the room.
- The torque is the free moment (the turning effect about the vertical) through the CoP: Tz = mz + x·fy + y·fx, with x and y the CoP on the plate, in the signs of the shared vocabulary ([Vocabulary](19-vocabulary-and-units.md), section 3). SDK versions before 23 Dec 2026 took x·fy off instead of adding it, so their torque is wrong by 2·x·fy: write the file again. An F1-3D S does not measure the free moment: its torque is written as 0.
- Below 20 N (the `min_fz_n` argument), a plate's force and torque are written as 0 and its point as the plate centre, so OpenSim never applies noise at a wandering point.
- `external_loads={plate: body}` also writes the `ExternalLoads` XML file, which names the body of your model that each plate's force acts on. For a walking trial, you decide which foot is on which plate at each step.

Status: vertical force, CoP and time base follow from the measured facts above. The horizontal directions follow from the firmware and from real recordings (measured, [Vocabulary](19-vocabulary-and-units.md), section 2), and a simulated foot comes back from ezc3d with its force, CoP and twist (simulated). The file layout follows the OpenSim external loads documentation. A run through OpenSim itself is not yet measured.

## Other formats

- **XDF** comes from Lab Streaming Layer (LSL): record with LabRecorder ([LSL and sync helpers](22-lsl-and-sync.md)).
- **Parquet**: the stored signal file of a recording comes from the Movetrics Cloud API (`samples.parquet`, [Export formats](18-export-formats.md), section 6).
