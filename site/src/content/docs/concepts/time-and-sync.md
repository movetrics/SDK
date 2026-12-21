---
title: Time, gaps and sync
description: How the SDK handles time - every t is from the FDT's own clock, missing samples are reported as gaps and never filled, and sync (SYNC IN and SYNC OUT, triggers, pulses, align and merge) lines the FDT up with EMG, cameras or a second FDT.
---

This page explains how times are set, what happens when samples go missing, and how to line the data up with another system. Read it before you compute anything from timing, or before you combine force data with EMG or cameras.

The FDT (Force Data Terminal) is the box the force plates plug into. The *host* is the computer or phone that talks to it.

## One clock

Every `t` (time in seconds) comes from the FDT's own counter, which steps every 0.1 ms. The USB adapter delivers data in bursts, so the moment a sample reaches your computer can be up to 16 ms late, and the delay varies from packet to packet. Timing from arrival would put that irregularity (jitter) into every rate of force development and every flight time. Timing from the FDT does not.

## Gaps

A *gap* is a stretch of missing samples, for example after a loose cable or on an overloaded laptop. The SDK clients do not hide it: before the first sample after the hole you get a `Gap` with the plate, the start and end time, and how many samples are missing.

Files keep the hole:

| File | What happens with a gap |
|---|---|
| CSV | The `.json` file next to it lists the gap |
| C3D | The writer refuses, or splits the recording with `gaps="split"` (C3D cannot store a hole) |
| OpenSim `.mot` | The writer refuses, unless you ask it to resample (`resample=True`) and mark the filled rows |

## Sync with other systems

A sync signal is a short electrical pulse that two systems both record, so their data can be lined up. FDTs with sync ports have a SYNC IN and a SYNC OUT socket, and use them on firmware with the sync jack. Ask the FDT whether it has them rather than reading its version: `get_sync_mode()` returns the mode on firmware with sync and `None` on firmware without it (the FDT refuses with NACK 7, its "unknown command" reply).

Choose what the FDT does with the sockets (`set_sync_mode()`, with the stream stopped):

- **Start on a trigger** (`SyncMode.START_ON_RISE`): the stream waits for a rising edge (the signal going from low to high) on SYNC IN.
- **Mark every edge** (`SyncMode.EVENT_FRAMES`): each edge on SYNC IN or SYNC OUT arrives as an `Event` with its time on the FDT clock, finer than one sample.
- **Send a pulse train** (`SyncMode.PULSE_TRAIN`): SYNC OUT sends a pulse every second (adjustable) for EMG or cameras to record.

### What a trigger corrects

The FDT stamps the forces and the SYNC IN edges on one clock, so an edge stays lined up with the forces however late the data reach your computer: the FDT's processing and the USB or Bluetooth delivery drop out. A low-pass filter does not drop out, because it delays the forces against their own stamps (about 4.5 ms at the 50 Hz default, computed). When milliseconds matter, record with the filter off and filter afterwards. The analog outputs do not carry the trigger yet, so they come out late against it (about 16 to 19 ms at Studio's settings, computed); [Analog outputs](../../reference/23-analog-outputs/) says how to measure that and what is planned.

### Line two recordings up afterwards

`movetrics_fdt.sync.align()` takes the times of the same edges on both clocks and returns the offset, the drift (how fast the two clocks move apart) and how well they matched. Missed edges on either side are reported, not smeared into the result.

`merge()` puts two FDTs into one four-plate recording: FDT A sends pulses, FDT B records them.

For Lab Streaming Layer (LabRecorder, EMG, eye trackers), see [EMG and cameras](../../start/emg-and-cameras/). Full detail: [LSL and sync](../../reference/22-lsl-and-sync/).

**Tested on:** the simulator with a clock running 50 ppm (parts per million) off (drift recovered within the test tolerance of 10 ppm; simulated). Every alignment reports its own residual (the error left after the fit) and the edges it could not match, so each recording shows how well it lined up. On a real FDT: not yet measured.

## Where to go next

- [Record with EMG and cameras](../../start/emg-and-cameras/): the steps for each route.
- [Names, units and axes](../units-and-axes/)
