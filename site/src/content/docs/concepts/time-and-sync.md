---
title: Time, gaps and sync
description: Why every time comes from the FDT's clock, what a gap is, and how to line the FDT up with EMG, cameras or a second FDT.
---

## One clock

Every `t` comes from the FDT's own 0.1 ms counter. The USB adapter delivers data in bursts, so the moment a sample reaches your computer can be up to 16 ms late and varies from packet to packet. Timing from arrival would put that jitter into every rate of force development and every flight time. Timing from the FDT does not.

## Gaps

If samples go missing (a loose cable, an overloaded laptop), the clients do not hide it. Before the first sample after a hole you get a `Gap` with the plate, the start and end time and how many samples are missing. Files keep the hole: the CSV `.json` lists it, C3D refuses or splits (C3D cannot store a hole), `.mot` refuses unless you ask it to resample and mark the filled rows.

## Sync with other systems

FDTs with sync ports have a SYNC IN and a SYNC OUT socket, on firmware with the sync jack. Ask the FDT rather than reading its version: `get_sync_mode()` returns the mode on firmware with sync and `None` on firmware without it (the FDT refuses with NACK 7).

- **Start on a trigger**: the stream waits for a rising edge on SYNC IN.
- **Mark every edge**: each edge on SYNC IN or SYNC OUT arrives as an `Event` with its time on the FDT clock, finer than one sample.
- **Send a pulse train**: SYNC OUT sends a pulse every second (adjustable) for EMG or cameras to record.

**What a trigger corrects.** The FDT stamps the forces and the SYNC IN edges on one clock, so an edge stays lined up with the forces however late the data reach your computer: the FDT's processing and the USB or Bluetooth delivery drop out. A low-pass filter does not drop out, because it delays the forces against their own stamps (about 4.5 ms at the 50 Hz default, computed). When milliseconds matter, record with the filter off and filter afterwards. The analog outputs do not carry the trigger yet, so they come out late against it (about 16 to 19 ms at Studio's settings, computed); [Analog outputs](../../reference/23-analog-outputs/) says how to measure that and what is planned.

`movetrics_fdt.sync.align()` takes the edge times on both clocks and returns offset, drift and how well they matched. Missed edges on either side are reported, not smeared into the result. `merge()` puts two FDTs into one four-plate recording: FDT A sends pulses, FDT B records them.

For Lab Streaming Layer (LabRecorder, EMG, eye trackers), see [EMG and cameras](../../start/emg-and-cameras/). Full detail: [LSL and sync](../../reference/22-lsl-and-sync/).

**Tested on:** the simulator with a clock running 50 ppm off (drift recovered within the test tolerance of 10 ppm; simulated). Every alignment reports its own residual and the edges it could not match, so each recording shows how well it lined up. On a real FDT: not yet measured.
