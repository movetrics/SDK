---
title: Plates in your camera's C3D
description: One command (movetrics-fdt merge-c3d) adds the FDT's force plates to a motion capture system's C3D file of the same take, placed where the plates lie in the lab and lined up in time with the markers. What to record, the command, the Python call and the report.
---

Add the force plates to your motion capture file with one command. The result is a single C3D file (the standard motion capture file format) that holds the camera system's markers and the plates, so that Visual3D, OpenSim and other C3D readers compute the force and the centre of pressure where the plate really is.

Your camera system (NOKOV, OptiTrack, Qualisys, Vicon and others) writes the marker positions to a C3D file, and the FDT (Force Data Terminal, the box the plates plug into) records the forces. The command combines the two. The camera's file stays exactly as it was. The plates are added as standard force platforms in the camera's lab frame (the camera system's coordinates of the room).

**You need:**

- Python 3.10 or later.
- The camera system's C3D of a take (one recorded trial).
- The FDT's recording of the same take: a C3D or CSV written by this SDK (for example by [`nokov-record`](../nokov/)), or a Movetrics Studio export.

## 1. Record the take

Set up these three things before you record:

1. **Four markers on each plate's corners.** The command finds them by their shape. If other markers form a similar rectangle, name the corner markers with `--corners 1=A,B,C,D` (plate 1, then its four marker names).
2. **A few rod taps, once per lab layout.** Use a rod with a marker at its tip, named `rod`, `tap`, `wand` or `tip`, and tap each plate 3 to 5 times near different corners. The taps show which way round each plate lies, line up the clocks without a cable, and check that the centre of pressure lands under the tip.
3. **A way to line up the clocks.** The camera system and the FDT each have their own clock. Best first:
   - the camera's sync output wired to the FDT's SYNC IN socket;
   - the rod taps;
   - XINGYING's trigger, when you record with [`nokov-record`](../nokov/);
   - an offset you give by hand (`--fdt-start-ms`).

When milliseconds matter, record the FDT with its low-pass filter off (in Python, `set_rate(rate, 0)`): a filter delays the forces against the markers.

## 2. Install and merge

```sh
pip install "movetrics-fdt[c3d] @ git+https://github.com/movetrics/sdk#subdirectory=python"
movetrics-fdt merge-c3d jump01.c3d jump01-fdt.c3d --save-setup lab.json
```

- The first file, `jump01.c3d`, is the camera system's C3D of the take.
- The second file, `jump01-fdt.c3d`, is the FDT's recording of the same take.
- `--save-setup lab.json` saves where the plates lie and which way round. It needs a take with rod taps. For the takes after it, use `--setup lab.json` instead.
- Add `--check` to see what the merge would do without writing anything.

**You should see:**

- A new file, `jump01-movetrics.c3d`, next to the camera file.
- A report next to it, `jump01-movetrics.c3d.merge.json`.
- A verdict: `PASS`, `PASS_WITH_WARNINGS`, or `REJECTED` with the reasons. A rejected merge writes no combined file, and the command exits with code 2.

## In Python

```python
from movetrics_fdt.mocap import merge_c3d

report = merge_c3d("jump01.c3d", "jump01-fdt.c3d", "jump01-movetrics.c3d", setup="lab.json")
print(report.verdict, report.time["method"], report.time["uncertainty_ms"])
```

In Python, a rejected merge raises `MergeError`, and the error carries the report in `.report`.

## What the report tells you

- How the clocks were lined up.
- The remaining error and its 95 % uncertainty, measured in that take.
- How far the centre of pressure lay from the rod tip.
- What could not be checked.

The same numbers are stored in the file's `MOVETRICS_MERGE` parameters, so the file carries its own evidence. [Full method, limits and the plate convention](../../reference/25-motion-capture/).

## How it was tested

Every merge checks itself. It reads the written file back with ezc3d (a C3D library) and refuses it if the markers changed or a plate's force or centre of pressure differs from what was meant. The rod taps check each plate's position and vertical force. The report gives the residual and uncertainty of the clock alignment, measured in that take.

The merge is tested on synthetic takes (any plate rotation, camera rates of 100 to 250 Hz, two plates, clock drift, files in metres; simulated) and on 23 real C3D files from several motion capture systems, which keep their markers, analog channels and plates unchanged (measured). A session with a real FDT next to a camera system, and merged files opened in Visual3D or OpenSim: not yet measured.

For a new lab setup, check these:

- Open the first merged file in your own analysis software. The force vector should rise from the plate under the foot.
- If your analysis uses the horizontal forces, push the rod into each plate at a slant in the take that saves your setup, and the report tests their directions too.

## Where to go next

- [Work with NOKOV XINGYING](../nokov/): record an FDT file for every XINGYING take.
- [Record with EMG and cameras](../emg-and-cameras/): sync cables and Lab Streaming Layer.
- [OpenSim and Pose2Sim](../opensim/): use the merged file in OpenSim.
