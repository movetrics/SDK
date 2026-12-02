---
title: Work with NOKOV XINGYING
description: An FDT file for every XINGYING take, XINGYING started from your program, the FDT's analog outputs as a XINGYING force plate, and XINGYING's stream in Python.
---

Three ways to use the FDT next to NOKOV's XINGYING motion capture software, and one to read XINGYING's own stream in Python. Written from XINGYING's manual (4.7 in English and Chinese, checked against 4.6) and run with the SDK's simulator; **none has run with XINGYING yet**. [Full details, status and limits](../../reference/24-nokov/). Building FDT support into XINGYING or other software? The [reference](../../reference/00-overview/) has the protocol, byte test vectors and a simulator of the FDT.

## An FDT file for every take

Switch on Remote Trigger in XINGYING (data broadcast panel, section Capture-Trigger, port 7061). On the computer with the FDT:

```sh
pip install "movetrics-fdt[serial] @ git+https://github.com/movetrics/sdk#subdirectory=python"
movetrics-fdt nokov-record --serial COM3 --rate 2000 --out D:\fdt-takes
```

Each time XINGYING records, you get `<take>.csv` (or `.c3d` with `--format c3d`) named like XINGYING's take, plus `<take>.nokov.json` with the trigger messages and the cut times. The cut is made in FDT time and aligns takes, not samples. Add `--lsl` to publish the FDT on Lab Streaming Layer at the same time, with each trigger as a marker.

To combine a take with XINGYING's own C3D of it, run `movetrics-fdt merge-c3d <xingying take>.c3d <take>.c3d`: the plates are placed from corner markers and lined up by rod taps, a SYNC IN cable or this trigger. [Plates in your camera's C3D](../camera-c3d/).

## Start and stop XINGYING from your program

Switch on Remote Control (section Capture-Remote, port 7060), then:

```sh
movetrics-fdt nokov-control start --host 192.168.1.20 --name jump01 --database-path "D:\NOKOV\project"
movetrics-fdt nokov-control stop --host 192.168.1.20 --name jump01
```

## The plates inside XINGYING

An FDT with the analog board can feed XINGYING through an NI USB-6218 or USB-6225, so the plates show in XINGYING's 3D view and C3D export. This prints the wiring, the calibration matrix to type in and the known-load check to run before use:

```sh
movetrics-fdt nokov-analog-setup --firmware 1.2.8.22
```

The values follow from the FDT's analog scale; how XINGYING expects some of them (plate type, moment unit, axes) is still to be confirmed with NOKOV, which is why the check comes first. With digital EMG inside XINGYING (Noraxon over its SDK, for example), XINGYING does not accept analog plates: use the take files or [LSL](../emg-and-cameras/) instead.

## XINGYING's stream in Python (experimental)

Markers, rigid bodies, skeletons and the force plates XINGYING reads, through NOKOV's own SDK library (Linux; in NOKOV's ROS repositories on GitHub, for example `mocap_nokov/deps/nokov_sdk/lib/x64/libnokov_sdk.so`):

```sh
export MOVETRICS_NOKOV_SDK=/path/to/libnokov_sdk.so
movetrics-fdt nokov-sdk-check
movetrics-fdt nokov-stream --server 10.1.1.198
```

Checked against NOKOV's two published library builds without a XINGYING server; [details](../../reference/24-nokov/).
