---
title: OpenSim and Pose2Sim
description: C3D and external loads files that put the centre of pressure where it belongs.
---

## The short version

```python
from movetrics_fdt.files import read_studio_csv
from movetrics_fdt.writers import Recording, write_c3d, write_mot

rec = Recording.from_studio(read_studio_csv("exam-channels.csv"))
write_c3d(rec, "exam.c3d", gaps="split")
write_mot(rec, "exam.mot", external_loads={1: "calcn_l", 2: "calcn_r"})   # + exam_ExternalLoads.xml
```

## Centre of pressure in C3D

A C3D written by the SDK gives a centre of pressure within 0.3 mm of Studio's CSV on both plates, read with ezc3d, the library OpenSim 4 uses for C3D (measured on a real exam of 14 Oct 2026). If you have Studio exports, convert the `-channels.csv` with the lines above: that path has been measured end to end. The SDK refuses to write a C3D across a gap in the data unless you ask it to split the file there.

## OpenSim external loads

`write_mot` writes the OpenSim layout: `n_ground_force_v*`, `n_ground_force_p*`, `n_ground_torque_*` per plate, in OpenSim's ground frame (Y up), metres and newtons. With `external_loads` it also writes the XML that names the body each plate pushes on. For walking, which foot is on which plate changes per step; you choose that assignment per trial.

## Markers from a camera system

With a marker-based camera system, `movetrics-fdt merge-c3d` adds the plates to the camera's own C3D, placed from corner markers and lined up in time, so OpenSim reads markers and forces from one file. [Plates in your camera's C3D](../camera-c3d/).

## Pose2Sim

Pose2Sim gives you marker trajectories from video; the plates give you external loads. Put the plates into the same lab frame as your cameras: set each plate's corners in your lab (`rec.layout[1] = [...]`, mm, see [writing files](../../reference/21-writing-files/)), then load the `.mot` together with Pose2Sim's `.trc` in OpenSim's inverse dynamics. For time alignment between cameras and plates, see [Record with EMG and cameras](../emg-and-cameras/).

**Tested on:** ezc3d 1.6 with the 14 Oct 2026 Studio exam (measured). The `.mot` layout follows OpenSim's external loads documentation; a run through OpenSim itself is not yet measured. If your model uses the horizontal forces, confirm their direction once in your lab: push the plate along one of its edges and check that the force in OpenSim points the way you pushed. With a camera system, `merge-c3d` makes that check part of the setup take ([Plates in your camera's C3D](../camera-c3d/)).
