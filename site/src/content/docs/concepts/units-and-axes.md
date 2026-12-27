---
title: Names, units and axes
description: The names, units, axes and signs of every value (t, plate, fx fy fz, mx my mz, cop_x cop_y, stamp, raw) in every Movetrics client, file and the Cloud API, the CoP formula, two and four plates, and CSV, C3D and .mot files.
---

Look up what each value means, its unit and which way it points. Every Movetrics client (the code for Python, MATLAB, TypeScript, C++ and Android), every file the SDK writes and the Cloud API use the same names, so you learn them once. The full contract is [Vocabulary, units and frames](../../reference/19-vocabulary-and-units/) and the machine-readable file `contracts/vocabulary.v1.json` (in a copy of the SDK repository named `sdk`).

The FDT (Force Data Terminal) is the box the force plates plug into.

## The values

| Name | Unit | Meaning |
|---|---|---|
| `t` | s | Time on the FDT's own clock, from its 0.1 ms counter. Never the time a packet reached your computer. |
| `plate` | 1, 2 | Which plate. A second FDT merged in becomes 3 and 4. |
| `fx fy fz` | N | Force on the plate. `fz` is positive when someone stands on it. |
| `mx my mz` | N·m | Moment about the plate's reference point, 30 mm below the top surface, under the plate centre. |
| `cop_x cop_y` | m | Centre of pressure from the plate centre. Empty (NaN) below 50 N, because it means nothing there. |
| `stamp` | 0.1 ms | The FDT's counter, kept so you can check the time base yourself. |
| `raw` | integers | The six numbers exactly as they came over the cable. |

Here `fx fy fz` are forces along the three axes, `mx my mz` are moments (turning forces) about the three axes, and the centre of pressure is the point under the feet where the force is centred.

## Axes

A *plate frame* is the coordinate system fixed to one plate. Its origin is the centre of the plate's top surface, x runs along the 35 cm side, y along the 60 cm side, and z is vertical. For a plate at orientation N, x points to the right and y to the back of a person who faces the front. `fx` is the push to the right and `fy` the push to the front.

The plate frame matches a Movetrics Studio export, so a live sample and the same sample in a Studio CSV carry the same numbers. On the wire (in the raw bytes from the FDT) `fy` and `mx` have the opposite sign; the clients flip them for you and keep the wire values in `raw`.

The centre of pressure is computed from forces and moments (`fx fy fz` in N, `mx my` in N·m, result in m):

```
cop_x = (-my - 0.030 · fx) / fz
cop_y = (-mx + 0.030 · fy) / fz
```

The number 0.030 is the 30 mm depth of the reference point, in metres. This formula reproduces Studio's CoP columns to 0.28 mm rms (root mean square) on a real two-plate export (measured, 14 Oct 2026).

## Two plates together

The `comb_` (combined) columns are the two plates treated as one, with plate 1's centre at x = -0.175 m and plate 2's at +0.175 m. Forces add, moments move to the middle, and the combined centre of pressure comes from the combined values, so it stays right when one foot is light. Against Studio's own combined columns: 0.29 mm rms (measured).

`comb_mz`, the turning about the vertical, is the one column that differs from Studio's (`comb_MomentZ`), which counts the lever of `fy` the other way round. It was corrected in version 1.1.0-draft of the vocabulary on 23 December 2026; [the vocabulary reference, section 3](../../reference/19-vocabulary-and-units/) has the formulas and one line that corrects an older file.

The textbook rule for moments, r × F, does not hold in these signs, because `fy` and `mx` are flipped and `mz` is not. The twist of one foot on its plate is `mz + cop_x · fy + cop_y · fx`, clockwise seen from above. Only the F1-3D measures it, not the F1-3D S.

## Four plates on one FDT

Some FDTs read four plates. Samples then carry `plate` 3 and 4 like 1 and 2, and a CSV the SDK writes gets `p3_` and `p4_` columns. In those files the `comb_` columns are the pair of plates 1 and 2, so a file the SDK writes with plates 3 or 4 has none, and `combine()` refuses a plate it cannot place. Where plates 3 and 4 stand is up to your lab: give them corners in `recording.layout` before writing C3D. With four plates, stream at up to 1,000 samples per second per plate; at 2,000 the USB link drops about a fifth of the frames (measured). The SDK reads a four-plate FDT's status from version 0.3.1. Details: [the stream reference, section 14](../../reference/05-measurement-stream/).

Studio's own exports name each plate by the FDT port it is on, so an F1-3D S pair (a plate model) on ports 3 and 4 arrives as `p3_` and `p4_` with `comb_` columns of its own, and the exam's `-configuration.csv` says where each plate stands. `read_studio_csv` reads any port and that file: `rec.plate_centres_m()` gives the centres (∓0.155 m for an S pair 31 cm apart, measured against Studio's combined columns within 0.4 mm), and `Recording.from_studio` fills `recording.layout` for plates side by side. Details: [the export formats reference, section 5.1](../../reference/18-export-formats/).

## In files

- **CSV**: these names as column headers, with the plate as a prefix (`p1_fz`, `comb_cop_x`), plus a `.json` file next to it with units, gaps and events.
- **C3D** (the motion capture file format): what Visual3D, OpenSim and Mokka expect, which is millimetres and N·mm, with the corners and origin of each plate. Ours puts the centre of pressure within 0.3 mm of Studio's CSV (measured with ezc3d).
- **OpenSim .mot**: OpenSim's axes with Y pointing up, centre of pressure on the floor, and the free moment (the twist about the vertical at the centre of pressure). See [OpenSim and Pose2Sim](../../start/opensim/).

## Where to go next

- [Time, gaps and sync](../time-and-sync/)
- [Python in 5 minutes](../../start/python/): read values like these from a live or simulated FDT.
