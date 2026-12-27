---
title: OpenSim and Pose2Sim
description: Write C3D and OpenSim external loads (.mot plus XML) files from force plate data with the centre of pressure in the right place, and combine them with camera or Pose2Sim marker data.
---

Turn force plate data into files that OpenSim can use: a C3D file (the motion capture file format) or a `.mot` file of external loads (the forces OpenSim applies to the body). The centre of pressure lands where it belongs.

**You need:**

- Python 3.10 or later with the SDK's `c3d` extra, which the command below installs.
- Force data: a Movetrics Studio `-channels.csv` export (the file that holds the sampled forces), or a recording made with the SDK.

```sh
pip install "movetrics-fdt[c3d] @ git+https://github.com/movetrics/sdk#subdirectory=python"
```

## 1. Convert a Studio export

```python
from movetrics_fdt.files import read_studio_csv
from movetrics_fdt.writers import Recording, write_c3d, write_mot

rec = Recording.from_studio(read_studio_csv("exam-channels.csv"))
write_c3d(rec, "exam.c3d", gaps="split")
write_mot(rec, "exam.mot", external_loads={1: "calcn_l", 2: "calcn_r"})   # + exam_ExternalLoads.xml
```

**You should see:** `exam.c3d` and `exam.mot` in the current folder, and `exam_ExternalLoads.xml`, which names the body each plate pushes on. With `gaps="split"`, a recording with missing samples is split into several C3D files. Without it, the SDK refuses to write a C3D across a gap in the data. `write_mot` also refuses a recording with a gap, unless you pass `resample=True`, which fills the gap by straight lines on a uniform time grid and marks those rows in a `filled` column.

Both files hold the force of the floor on the person, which is what body models expect. The CSV holds the opposite, the push on the plate.

## Centre of pressure in C3D

A C3D written by the SDK gives a centre of pressure within 0.3 mm of Studio's CSV on both plates, read with ezc3d, the library OpenSim 4 uses for C3D (measured on a real exam of 14 Oct 2026). If you have Studio exports, convert the `-channels.csv` with the lines above: that path has been measured end to end.

## OpenSim external loads

`write_mot` writes the OpenSim layout: `n_ground_force_v*`, `n_ground_force_p*`, `n_ground_torque_*` per plate, in OpenSim's ground frame (Y up), metres and newtons. With `external_loads` it also writes the XML that names the body each plate pushes on. For walking, which foot is on which plate changes per step; you choose that assignment per trial.

## Markers from a camera system

With a marker-based camera system, `movetrics-fdt merge-c3d` adds the plates to the camera's own C3D, placed from corner markers and lined up in time, so OpenSim reads markers and forces from one file. See [Plates in your camera's C3D](../camera-c3d/).

## Pose2Sim

Pose2Sim gives you marker trajectories (the paths of the markers over time) from video; the plates give you external loads. To combine them:

1. Put the plates into the same lab frame (coordinates of the room) as your cameras: set each plate's corners in your lab (`rec.layout[1] = [...]`, mm, X right, Y front, Z up, see [Writing files](../../reference/21-writing-files/)).
2. Load the `.mot` together with Pose2Sim's `.trc` marker file in OpenSim's inverse dynamics.

For time alignment between cameras and plates, see [Record with EMG and cameras](../emg-and-cameras/).

**Tested on:** ezc3d 1.6 with the 14 Oct 2026 Studio exam (measured). The `.mot` layout follows OpenSim's external loads documentation; a run through OpenSim itself is not yet measured. If your model uses the horizontal forces, confirm their direction once in your lab: push the plate along one of its edges and check that the force in OpenSim points against your push, because it is the force of the floor on you. With a camera system, `merge-c3d` makes that check part of the setup take ([Plates in your camera's C3D](../camera-c3d/)).

## Where to go next

- [Plates in your camera's C3D](../camera-c3d/)
- [Names, units and axes](../../concepts/units-and-axes/)
- [Python in 5 minutes](../python/): record data from a live FDT.
