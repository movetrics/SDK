---
title: Plates in your camera's C3D
description: One command puts the FDT's plates into the C3D file of a motion capture system, placed where they lie in the lab and lined up in time with the markers.
---

Your camera system (NOKOV, OptiTrack, Qualisys, Vicon and others) writes the markers to a C3D file, and the Force Data Terminal (FDT) records the forces. One command makes one file of the two. The camera's file stays exactly as it was, and the plates are added as standard force platforms in the camera's lab frame. Visual3D, OpenSim and other C3D readers then compute the force and the centre of pressure where the plate really is.

## Run it

```sh
pip install "movetrics-fdt[c3d] @ git+https://github.com/movetrics/sdk#subdirectory=python"
movetrics-fdt merge-c3d jump01.c3d jump01-fdt.c3d --save-setup lab.json
```

The first file is the camera system's C3D of the take. The second is the FDT's recording of the same take: a C3D or CSV written by this SDK (for example by [`nokov-record`](../nokov/)), or a Movetrics Studio export.

You get `jump01-movetrics.c3d`, a report next to it, and a verdict: `PASS`, `PASS_WITH_WARNINGS`, or `REJECTED` with the reasons. Add `--check` to see what the merge would do without writing anything.

## What to record

1. **Four markers on each plate's corners.** The command finds them by their shape. If other markers form a similar rectangle, name them with `--corners 1=A,B,C,D`.
2. **A few rod taps, once per lab layout.** Use a rod with a marker at its tip, named `rod`, `tap`, `wand` or `tip`, and tap each plate 3 to 5 times near different corners. The taps show which way round each plate lies, line up the clocks without a cable, and check that the centre of pressure lands under the tip. Save that take's result with `--save-setup lab.json`, and use `--setup lab.json` for the takes after it.
3. **A way to line up the clocks.** Best first: the camera's sync output wired to the FDT's SYNC IN; the rod taps; XINGYING's trigger, when you record with [`nokov-record`](../nokov/); or an offset you give by hand (`--fdt-start-ms`).

When milliseconds matter, record the FDT with its low-pass filter off (in Python, `set_rate(rate, 0)`): a filter delays the forces against the markers.

## In Python

```python
from movetrics_fdt.mocap import merge_c3d

report = merge_c3d("jump01.c3d", "jump01-fdt.c3d", "jump01-movetrics.c3d", setup="lab.json")
print(report.verdict, report.time["method"], report.time["uncertainty_ms"])
```

## What the report tells you

How the clocks were lined up, the remaining error and its 95 % uncertainty measured in that take, how far the centre of pressure lay from the rod tip, and what could not be checked. The same numbers are stored in the file's `MOVETRICS_MERGE` parameters, so the file carries its own evidence. [Full method, limits and the plate convention](../../reference/25-motion-capture/).

## How it was tested

Every merge checks itself. It reads the written file back with ezc3d and refuses it if the markers changed or a plate's force or centre of pressure differs from what was meant; the rod taps check each plate's position and vertical force; and the report gives the clock alignment's residual and uncertainty, measured in that take.

The merge is tested on synthetic takes (any plate rotation, camera rates of 100 to 250 Hz, two plates, clock drift, files in metres; simulated) and on 23 real C3D files from several motion capture systems, which keep their markers, analog channels and plates unchanged (measured). A session with a real FDT next to a camera system, and merged files opened in Visual3D or OpenSim: not yet measured. For a new lab setup:

- Open the first merged file in your own analysis software. The force vector should rise from the plate under the foot.
- If your analysis uses the horizontal forces, push the rod into each plate at a slant in the take that saves your setup, and the report tests their directions too.
