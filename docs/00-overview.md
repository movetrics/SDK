# 00. Overview

This page says what the Movetrics SDK contains, what the FDT hardware does and which chapter to read next.

Public edition of the SDK specification. Statements are marked code (read in the firmware), measured (seen on a device), vector (covered by the test vectors) or simulated. [Where each statement comes from](#where-each-statement-comes-from) explains these marks.

## What the SDK is

The Movetrics SDK (software development kit) lets your own software talk to a Movetrics Force Data Terminal (FDT). The FDT is the box that the force plates connect to. In these chapters, the **host** is the computer or phone that talks to the FDT.

The SDK is released under the Apache-2.0 licence. It contains:

- the protocol specification, which is these chapters;
- [test vectors](../vectors/): example bytes with their expected results, which any client can run offline;
- reference clients in [Python](../python/), [TypeScript](../ts/), [MATLAB](../matlab/) and [C++](../cpp/);
- a simulator, a virtual FDT that speaks the real host protocol ([The simulator](20-simulator.md));
- file writers for CSV, C3D and OpenSim ([Writing files other tools read](21-writing-files.md));
- helpers for Lab Streaming Layer (LSL) and for sync pulses ([LSL and sync helpers](22-lsl-and-sync.md)).

## The hardware in a few lines

- The FDT gathers the measurements of the F1-3D force plates connected to it. Each plate is 35 x 60 cm.
- It streams one 24-byte frame (a fixed-size binary record) per plate and per sample. Each frame holds three forces, three moments (turning effects, in newton-metres) and a 32-bit time stamp.
- The default rate is 1,000 frames per second per plate from firmware 1.2.8.8 (500 before). A host can set 50 to 2,000.
- USB: connect with a USB-C cable. The FDT has an FTDI FT232R serial chip, so the host talks to it as a serial port: 1,500,000 baud, 8 data bits, no parity, one stop bit (8N1), no flow control.
- Bluetooth LE: a bridge in the FDT relays the same bytes over a Nordic UART service (a Bluetooth LE service that behaves like a serial port).

USB and Bluetooth LE carry the same frames. [Transports](02-transports.md) has the details.

## Where to start

1. Follow the installation and the quick start in the [repository README](../README.md).
2. Read [Vocabulary, units and frames](19-vocabulary-and-units.md) for the names, units and coordinate frames (axes) that every client shares.
3. Read [The simulator](20-simulator.md) to build and test a client without hardware.
4. When you need the exact bytes, read chapters 03 to 06: [framing](03-host-link-framing.md), [commands](04-host-commands.md), [the measurement stream](05-measurement-stream.md) and [status and versions](06-status-health-versions.md).

**Adding the FDT to your own motion capture or analysis software?**

1. Read chapters 02, 03, 04 and 05 in that order.
2. Check your parser against the [test vectors](../vectors/).
3. Develop against the [simulator](20-simulator.md).

[Work with NOKOV XINGYING](24-nokov.md), section 24.7, lists on one page what a driver needs. In C++, start from the [C++ client](../cpp/) and its sample program.

## Chapters in this repository

| Chapter | Content |
|---|---|
| [00. Overview](00-overview.md) | This page |
| [02. Transports](02-transports.md) | USB and Bluetooth LE: ports, the bridge, the connect sequence, platform notes |
| [03. Host link framing](03-host-link-framing.md) | The request, reply and stream frames, the CRC (checksum), the `04 04` end marker, error codes |
| [04. Host commands](04-host-commands.md) | Every command code with its payload, reply, effect and hazards |
| [05. Measurement stream](05-measurement-stream.md) | The 24-byte stream frame, the rate, frame timing, time stamps, the placeholder frames after START |
| [06. Status, health and versions](06-status-health-versions.md) | The replies with status, pad health, versions and serial numbers |
| [15. Conformance and testing](15-conformance-and-testing.md) | Conformance levels, test vectors, what to run |
| [18. Export formats](18-export-formats.md) | The files and streams that a Movetrics system produces |
| [19. Vocabulary, units and frames](19-vocabulary-and-units.md) | The names, units and coordinate frames that every client shares |
| [20. The simulator](20-simulator.md) | The virtual FDT |
| [21. Writing files](21-writing-files.md) | Writing CSV, C3D and OpenSim files |
| [22. LSL and sync helpers](22-lsl-and-sync.md) | Lab Streaming Layer and sync pulses |
| [23. Analog outputs](23-analog-outputs.md) | The analog outputs |
| [24. NOKOV XINGYING](24-nokov.md) | Working with NOKOV XINGYING motion capture, and what a native driver needs |
| [25. Motion capture](25-motion-capture.md) | How to add the plates to a camera system's C3D file |

This repository does not document the parts of the system that are not part of the host protocol. These are the FDT's internal pad bus (the link from the FDT to the pads, the sensor boards inside the plates), the firmware update of the pads and of the FDT, and the flash and calibration procedures.

## Where each statement comes from

Every statement says where it comes from:

- **code**: read in the firmware source;
- **measured**: seen on a device, in a capture or in the lab;
- **vector**: covered by the [test vectors](../vectors/);
- **simulated**: produced by a host test or by the simulator, not by a device.

A statement with none of these sources says it has not been measured yet.

What the specification covers, and how it was checked:

- It describes FDT firmware 1.2.8.0, read from its code and checked by simulation tests.
- The frames it describes run on real FDTs. The Python client has streamed from a real FDT over USB (two plates at 2,000 frames per second each, without a lost frame) and over Bluetooth, and has decoded its version, status and sync-mode replies (measured, firmware 1.2.8.24).
- The [conformance results](../CONFORMANCE.md) check every client against the same vectors. This needs no hardware.

## Commands you must not send

Do not send commands marked "do not send" in [Host commands](04-host-commands.md). They erase flash, reset the FDT or start a firmware update.
