---
title: Plates in your camera's C3D
description: One command puts the FDT's plates into the C3D of a motion capture system, placed in the lab and lined up in time.
---

Your camera system (NOKOV, OptiTrack, Qualisys, Vicon and others) writes the markers to a C3D file; the FDT records the forces. One command makes one file of the two: the camera file as it was, plus the plates as standard force platforms in the camera's lab frame, so Visual3D, OpenSim and other C3D readers compute the force and the centre of pressure where the plate really is.

```sh
pip install "movetrics-fdt[c3d] @ git+https://github.com/movetrics/sdk#subdirectory=python"
movetrics-fdt merge-c3d jump01.c3d jump01-fdt.c3d --save-setup lab.json
```

You get `jump01-movetrics.c3d`, a report next to it, and the verdict: `PASS`, `PASS_WITH_WARNINGS` or `REJECTED` with the reasons.

## What the take needs

1. **Four markers on each plate's corners.** They are found by shape; name them with `--corners 1=A,B,C,D` if other markers form a similar rectangle.
2. **A few rod taps, once per lab layout.** A rod with a marker at its tip (named `rod`, `tap`, `wand` or `tip`): tap each plate 3 to 5 times near different corners. The taps show which way round each plate lies, line up the clocks without a cable, and check that the centre of pressure lands under the tip. Save that take's result with `--save-setup lab.json` and use `--setup lab.json` for the takes after it.
3. **A way to line up the clocks**, best first: the camera's sync output wired to the FDT's SYNC IN; the rod taps; XINGYING's trigger, when you record with [`nokov-record`](../nokov/); or an offset you give by hand (`--fdt-start-ms`).

Record the FDT with its low-pass off (`set_rate(rate, 0)`) when milliseconds matter: a filter delays the forces against the markers.

## In Python

```python
from movetrics_fdt.mocap import merge_c3d

report = merge_c3d("jump01.c3d", "jump01-fdt.c3d", "jump01-movetrics.c3d", setup="lab.json")
print(report.verdict, report.time["method"], report.time["uncertainty_ms"])
```

## What the file says about itself

The report gives how the clocks were lined up, the residual and a 95 % statistical uncertainty measured in that take, how far the centre of pressure lay from the rod tip, and what was not measured. The same numbers sit in the file's `MOVETRICS_MERGE` parameters, so the file carries its own evidence. [Full method, limits and the plate convention](../../reference/25-motion-capture/).

## Before you rely on it

The merge is tested on synthetic takes (any plate turn, camera rates of 100 to 250 Hz, two plates, clock drift, metre files) and on 23 real C3D files from other makers' systems, which keep their markers, analog channels and plates unchanged. It has not yet been run with a real FDT next to a camera system, and merged files have not yet been checked in Visual3D or OpenSim. So:

- Look at the first merged file of a new lab setup in your own analysis software: the force vector should rise from the plate under the foot.
- The plate's position and the vertical force are checked by the rod taps in every take. The directions of the horizontal forces follow from the plate's documented convention and are not yet confirmed on a real plate; if your analysis uses them, push the rod into each plate at a slant in the take that saves your setup, and the report tests them.
