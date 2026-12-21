---
title: Work with NOKOV XINGYING
description: Use Movetrics force plates next to NOKOV's XINGYING motion capture (movetrics-fdt nokov-* commands). A force file for every take, markers and forces in one C3D, start and stop XINGYING, plates inside XINGYING via analog outputs, XINGYING's SDK stream in Python, or the native FDT protocol for your own software.
---

Use Movetrics force plates in the same session as NOKOV's XINGYING motion capture. This page is for two readers: labs that record with XINGYING and want the plates alongside, and software engineers who want to read the FDT (Force Data Terminal, the box the plates plug into) directly in their own software.

**You need:**

- Python 3.10 or later.
- For live recording: an FDT, or the [simulator](../simulator/).
- For the XINGYING routes: a XINGYING computer on the same network, or the files it wrote.

A *take* is one recording in XINGYING. A *force platform* is the standard way a C3D file (the motion capture file format) describes a force plate.

Everything here follows XINGYING's public manual (versions 4.6 and 4.7, in English and Chinese) and runs end to end with the SDK's simulator of the FDT. [How it was tested](#how-it-was-tested) is at the end of this page, and each section of the [full reference](../../reference/24-nokov/) gives the detail.

## Choose a route

| You want | Route | You get |
|---|---|---|
| A force file for every XINGYING take | [Take sync](#a-force-file-for-every-take) | One CSV or C3D file per take, named like the take |
| Markers and forces in one file | [One C3D](#markers-and-forces-in-one-c3d) | XINGYING's C3D with the plates added as standard force platforms |
| XINGYING started and stopped by your program | [Remote Control](#start-and-stop-xingying-from-your-program) | One command or one Python call per take |
| The plates in XINGYING's 3D view, graphs and export | [Analog outputs](#the-plates-inside-xingying) | The plates as XINGYING force plates, through an NI USB-6218 or USB-6225 |
| XINGYING's markers and force plates in Python | [NOKOV's SDK library](#xingyings-stream-in-python) | Live frames in your program |
| The FDT as a native device in your software | [The FDT protocol](#read-the-fdt-natively) | A direct USB connection, no analog card, and a C++ client to start from |

Install the SDK once, on the computer the FDT is plugged into:

```sh
pip install "movetrics-fdt[serial,c3d] @ git+https://github.com/movetrics/sdk#subdirectory=python"
```

## A force file for every take

XINGYING can announce the start and stop of each recording on the network; XINGYING calls this Remote Trigger. The SDK listens and cuts the FDT's stream into one file per take.

1. In XINGYING, open the data broadcast panel and switch on **Remote Trigger** in the section Capture-Trigger (port 7061).
2. On the computer with the FDT, start the recorder a few seconds before the first take:

   ```sh
   movetrics-fdt nokov-record --serial COM3 --rate 2000 --out D:\fdt-takes
   ```

3. Record in XINGYING as usual.

**You should see:** a line starting with `READY` that says the FDT is streaming and waiting for XINGYING, then, for each take you record, a file in the output folder.

For each take you get `<take>.csv` (or `<take>.c3d` with `--format c3d`) and `<take>.nokov.json`, which records the trigger messages and where the take was cut. Takes are named like XINGYING's takes, Chinese names included, and nothing is overwritten. Add `--lsl` to publish the FDT on Lab Streaming Layer at the same time, with each trigger as a marker.

The trigger travels over the network, so the cut lines up takes, not individual samples. To line up individual samples, use a sync cable or the rod taps described in [Plates in your camera's C3D](../camera-c3d/).

## Markers and forces in one C3D

To combine a take with XINGYING's own C3D of it (this needs the `c3d` extra installed above):

```sh
movetrics-fdt merge-c3d jump01.c3d jump01-fdt.c3d
```

The result is XINGYING's file unchanged, plus the plates as standard force platforms in XINGYING's lab frame. The plates are placed from four markers on their corners, and the two clocks are lined up by a sync cable, a few taps with a marked rod, or the trigger times from `nokov-record`. A report says how well each step worked. **You should see:** `jump01-movetrics.c3d`, a report next to it, and a verdict (`PASS`, `PASS_WITH_WARNINGS` or `REJECTED`). [Plates in your camera's C3D](../camera-c3d/) explains what to record.

## Start and stop XINGYING from your program

1. In XINGYING's data broadcast panel, switch on **Remote Control** in the section Capture-Remote (port 7060).
2. Start and stop a take by name:

   ```sh
   movetrics-fdt nokov-control start --host 192.168.1.20 --name jump01 --database-path "D:\NOKOV\project"
   movetrics-fdt nokov-control stop --host 192.168.1.20 --name jump01
   ```

**You should see:** a line starting with `sent CaptureStart` (or `sent CaptureStop`). The command sends a network message and does not wait for an answer, so check in XINGYING that the recording started.

The 4.5 and 4.6 manuals write the path field as two words, `Database Path`; the 4.7 manual writes `DatabasePath`. The SDK sends `DatabasePath`; add `--spaced-path` if your XINGYING version expects the two-word form. In Python, use `capture_start_message()` and `send_capture_message()` from `movetrics_fdt.nokov`.

## The plates inside XINGYING

An FDT with analog outputs can feed XINGYING through an NI USB-6218 or USB-6225 (National Instruments data acquisition devices), so the plates appear in XINGYING's 3D view, force graphs and C3D export. One command prints the wiring, the calibration matrix to enter and a check with a known weight:

```sh
movetrics-fdt nokov-analog-setup --firmware 1.2.8.22    # your FDT's firmware version
```

Run the check before you rely on the data: the plate type, moment unit and axes that XINGYING expects are still to be confirmed with NOKOV, and the check shows at once if one is set differently.

XINGYING does not combine analog force plates or EMG (muscle activity) with digital force plates or digital EMG. With digital EMG in XINGYING, record the forces with [take sync](#a-force-file-for-every-take) or [Lab Streaming Layer](../emg-and-cameras/) instead.

## XINGYING's stream in Python

XINGYING streams markers, rigid bodies, skeletons and the force plates it reads to programs that use NOKOV's SDK library. The Movetrics SDK reads that stream with NOKOV's own library for Linux, which NOKOV publishes in its ROS repositories on GitHub (for example `mocap_nokov/deps/nokov_sdk/lib/x64/libnokov_sdk.so`):

```sh
export MOVETRICS_NOKOV_SDK=/path/to/libnokov_sdk.so
movetrics-fdt nokov-sdk-check                    # checks the library before use
movetrics-fdt nokov-stream --server 10.1.1.198   # the address shown in XINGYING's data broadcast panel
```

Before it connects, `nokov-sdk-check` confirms that the library's data layout is one the Movetrics SDK reads, and the Movetrics SDK refuses a library that differs. With a library from NOKOV's SDK 4.1.0, XINGYING's analog channels also come through, the force plates' channels for every sub-frame of a camera frame, and so do its notices, such as a new frame rate.

## Read the FDT natively

A native connection gives motion capture or analysis software the forces with one USB cable and no analog card. Each force value carries the time it was measured, and a digital connection works next to digital EMG. Everything needed is public under Apache-2.0:

- **Connection.** The FDT appears as a USB serial port (FTDI FT232R) at 1,500,000 baud, 8 data bits, no parity, one stop bit, no flow control. Bluetooth Low Energy carries the same bytes.
- **Commands.** START_STREAM (0x01) starts the stream, STOP_STREAM (0x05) stops it, and SET_FILTER (0x1C) sets the rate per plate (50 to 2,000 frames per second) and the low-pass filter.
- **Data.** One 24-byte frame per plate and sample: the plate's address, a 32-bit time stamp in 0.1 ms steps, then Fx, Fy, Fz in newtons and Mx, My, Mz in newton-metres as 16-bit integers, protected by a CRC-16 (a checksum).
- **Sync.** On FDTs with a sync jack, the SYNC IN input takes a TTL edge (a logic-level pulse), for example a camera system's sync output, and a host can ask the FDT to start streaming on a rising edge and to report every edge inside the stream, so forces and frames share one time base.
- **Plate.** Each F1-3D plate (the Movetrics force plate model) is 350 mm by 600 mm. The axes and the origin are in [Units and axes](../../concepts/units-and-axes/).
- **Plate file.** `movetrics-fdt nokov-forceplate-ini --plate 0,300 --plate 400,300 --out forceplate.ini` writes each plate's size, place and turn in the format of XINGYING's plate file ([reference, section 24.7.1](../../reference/24-nokov/)).
- **C++.** A C++17 client with a sample program, and the conversions from the FDT's frames to the forms XINGYING reads for a digital plate: [C++ in 5 minutes](../cpp/).
- **Without hardware.** Byte test vectors check a parser offline, and the [simulator](../simulator/) is a virtual FDT that speaks the same protocol over TCP, a COM port (with a virtual pair such as com0com on Windows) or a pseudo-terminal, with two plates or four. Reference clients in Python, TypeScript, MATLAB and C++ show a complete implementation.

Start with the [reference overview](../../reference/00-overview/), then [framing](../../reference/03-host-link-framing/), [commands](../../reference/04-host-commands/) and the [measurement stream](../../reference/05-measurement-stream/). A *host* is the computer or phone that talks to the FDT.

## How it was tested

- **Take sync:** XINGYING's documented start and stop messages, sent over local UDP to `nokov-record` on the simulator at 1,000 samples per second per plate: a 2.16 s take held 2,162 samples per plate (simulated). The parser reads every example message in the 4.6 and 4.7 manuals, byte for byte.
- **Markers and forces in one C3D:** a take recorded in XINGYING with two plates of its own kept its markers, channels and plates, and the added plate read back with the same sign convention as XINGYING's plates (measured, one file). More in [Plates in your camera's C3D](../camera-c3d/#how-it-was-tested).
- **Remote Control:** the messages match the manual's examples field by field and read back through the SDK's parser.
- **The plates inside XINGYING:** the calibration matrix gives the same centre of pressure as the SDK's own formula and C3D writer (computed). The on-site check above confirms the settings in your XINGYING.
- **NOKOV's SDK library:** loaded, version read and layout checked against NOKOV's two published Linux builds, 2.5.51.57 and 2.5.53.12. NOKOV's SDK 4.1.0 layout, analog channels and notices run against a stand-in library built to the 4.1.0 header; with NOKOV's 4.1.0 library: not yet measured.
- **Plate file:** an example file from XINGYING, read and written back, is identical byte for byte (measured). XINGYING reading a file the SDK wrote: not yet measured.
- **Reading the FDT natively:** the same protocol, test vectors and simulator as every Movetrics client; the Python client streamed two plates at 2,000 samples per second each from a real FDT without a lost sample (measured). The C++ client passes the same byte vectors and runs end to end against the simulator (simulated); with a real FDT: not yet measured.

With a XINGYING system running: not yet measured.

NOKOV and XINGYING are names of NOKOV. This page is not tested or endorsed by NOKOV.

## Where to go next

- [Plates in your camera's C3D](../camera-c3d/): what to record for one combined file.
- [C++ in 5 minutes](../cpp/): a native driver to start from.
- [Record with EMG and cameras](../emg-and-cameras/): Lab Streaming Layer and sync.
