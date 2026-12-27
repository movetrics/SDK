# 24 Work with NOKOV XINGYING

Use the FDT with NOKOV XINGYING motion capture: record a file per take, show the plates inside XINGYING, and align samples.

XINGYING is NOKOV's motion capture software for Windows. A take is one recording in XINGYING, from start to stop. The FDT (Force Data Terminal) is the Movetrics unit that the force plates connect to. This chapter gives each way to use the FDT next to XINGYING, step by step, and says how each was tested. In this chapter, "the SDK" means the Movetrics SDK; NOKOV's library is called NOKOV's SDK.

Sources:

- the XINGYING 4.7 manual in English and Chinese (https://xingying-docs.nokov.com/xingying/XingYing4.7-EN/, chapters Plugins & SDKs and Third-party adaptation);
- checked against the 4.6 manual in English (https://xingying-docs.nokov.com/xingying/XingYing4.6-EN/), which describes the same integration points;
- NOKOV's public GitHub (https://github.com/NOKOV-MOCAP);
- the header and sample program of NOKOV's SDK 4.1.0.

Each route below says how it was tested: each uses only settings that XINGYING documents, and section 24.6 lists what has run against the SDK's simulator of the FDT and against stand-ins. With a XINGYING system running, the routes are not yet measured. Python module: `movetrics_fdt.nokov`.

## 24.1 Which route

| You want | Route | How it was tested |
|---|---|---|
| An FDT file for every XINGYING take, named like the take | Take sync (24.2) | The manual's messages, sent over local UDP, cut takes from the SDK's simulator (simulated) |
| To start and stop XINGYING recordings from your own program | Remote Control (24.3) | Messages built field by field to the manual's examples, read back by the SDK's parser |
| The plates inside XINGYING: its 3D view, force graphs and C3D export (C3D is a common motion capture file format) | Analog outputs into an NI DAQ, a National Instruments data acquisition device (24.4) | Matrix derived from the analog contract ([chapter 23](23-analog-outputs.md)); it gives the same centre of pressure as the SDK's formula and C3D writer (computed). An on-site check confirms XINGYING's settings |
| Samples aligned with the markers to a millisecond | A sync cable (24.5), or rod taps with `merge-c3d` ([chapter 25](25-motion-capture.md)) | The FDT's sync modes and the merge's clock alignment (simulated) |
| XINGYING's markers, rigid bodies and force plates (any maker) in Python | NOKOV's SDK library (24.6) | Loaded and layout-checked against NOKOV's two published library builds; the SDK 4.1.0 layout, analog channels and notices on a stand-in library |
| XINGYING reading the FDT directly, without an analog card | Native support (24.7) | Everything a driver needs is public: the protocol, test vectors, simulator and four reference clients, C++ among them; the Python client streams from a real FDT (measured) |
| The F1-3D plates in XINGYING's plate file | `nokov-forceplate-ini` (24.7.1) | The file's layout reproduced byte for byte from an example file from XINGYING (measured); XINGYING reading the file: not yet measured |

Take sync aligns takes, not samples: the start and stop messages travel over the network, and their delay is part of where the take is cut. For sample-level alignment, use a sync cable (24.5) or rod taps (taps on a plate with a rod that carries a marker, [chapter 25](25-motion-capture.md)), which also measure that delay.

## 24.2 Take sync: an FDT file for every XINGYING take

XINGYING broadcasts a short XML message over UDP when a recording starts (`CaptureStart`) and when it stops (`CaptureStop`); the manual calls this Remote Trigger. The recorder on the FDT's computer listens for these messages and cuts the FDT stream into files.

1. In XINGYING, switch on the trigger in the data broadcast panel, section **Capture-Trigger** (port 7061 by default; the manual says a camera must be connected).
2. On the computer that the FDT is connected to, install the SDK and start the recorder:

```sh
pip install "movetrics-fdt[serial] @ git+https://github.com/movetrics/sdk#subdirectory=python"
movetrics-fdt nokov-record --serial COM3 --rate 2000 --out D:\fdt-takes
```

3. Record takes in XINGYING as usual. Start the recorder a few seconds before the first take.

The FDT streams the whole time. Each CaptureStart and CaptureStop pair becomes one take, named after XINGYING's take. The recorder writes:

- `<take>.csv` with `<take>.csv.json` (the CSV of [chapter 21](21-writing-files.md)), or `<take>.c3d` with `--format c3d` (needs the `c3d` extra). A C3D holds only the moments in which every plate has a sample. When a take has others, for example because a cable came out, the CSV with all samples comes as well, and the notes say so;
- `<take>.nokov.json`: both messages as received, their arrival times, the FDT times of the cut, the samples per plate and notes.

**Other plates than two F1-3D side by side.** Give the recorder the `-configuration.csv` of a Studio exam on the same set-up: `--configuration exam-configuration.csv`. It says where the plates lie and which model they are. This matters for an F1-3D S, which measures no twist about the vertical.

Nothing is overwritten: a name that exists already gets `-2`, `-3`, and so on. Take names keep their script (Chinese names stay as they are). Characters that a file system refuses become `_`, and Windows device names such as `CON` get a leading `_`.

**Where a take is cut.** The recorder maps the arrival time of each message onto the FDT clock with the clock map of [chapter 22](22-lsl-and-sync.md), so a take holds the FDT samples from the start time to the stop time in FDT time. A 2 s buffer (`--preroll`) keeps the samples that a trigger arriving a little late still needs. In the first 3 s the clock map is still warming up, and the take's notes say so, which is why you start the recorder a few seconds early.

**Unusual input.** The recorder handles these cases:

| Input | What the recorder does |
|---|---|
| One broadcast received twice (once per network card) | Counts it once |
| A stop without a start | Logs and ignores it |
| A new start before a stop | Closes the open take there |
| A stop that names another take | Accepts it, with a note |
| A stop whose `RESULT` is not `SUCCESS` | Adds a note |
| A message that had to be repaired to parse | Adds a note |
| No stop | Closes the take after `--max-take` seconds (600) |

The parser also reads every form found in the manuals' examples: a bare `&` in a value, the path field written `<Database Path VALUE=…>` (4.5 and 4.6 manuals) or `DatabasePath` (4.7), and `< Delay` with a space. The recorder always reports the path field as `DatabasePath`. It records XINGYING's `DatabasePath` but never uses it as a path. Which form a given XINGYING version sends is still to be confirmed with NOKOV.

**Options and tools.**

- With `--lsl`, the FDT is also published on LSL (Lab Streaming Layer, [chapter 22](22-lsl-and-sync.md)), and each trigger becomes a marker, `NOKOV CaptureStart <take>`.
- To see what XINGYING sends, run `movetrics-fdt nokov-listen`.
- On Windows, allow Python through the firewall for the network XINGYING is on.

In Python, `TakeCutter` cuts takes from any stream of samples, `TriggerListener` receives the messages and `record_takes()` combines both with `FdtClient.samples()`; `parse_capture_message()` reads one message.

**To combine an FDT take with XINGYING's own C3D of the take**, run `movetrics-fdt merge-c3d`. It writes one file with XINGYING's markers and the FDT's plates. The plates are placed from corner markers and lined up by rod taps, a SYNC IN cable (the FDT's sync input) or the FDT time of the trigger from `<take>.nokov.json` ([chapter 25](25-motion-capture.md)).

**For Movetrics Cloud**, upload the C3D takes. With takes from the simulator, they imported with one question, which way is up (16 November 2026). CSV takes are read too, but the Cloud then asks for the force unit, because the units are in the `.csv.json` beside the file.

**How it was tested.** The unit tests read the 4.7 manual's four example messages and the 4.6 manual's three that differ, byte for byte, and cover UTF-8 and GBK take names and repeated, stray and hostile datagrams. In an end-to-end run over local UDP with the simulator at 1,000 frames per second per plate, a take of 2.16 s held 2,162 samples per plate (simulated). Take sync is not yet run with XINGYING.

## 24.3 Remote Control: start and stop XINGYING

XINGYING also listens for the same two messages, so your program can start and stop a recording; the manual calls this Remote Control. Switch it on in the data broadcast panel, section **Capture-Remote** (port 7060 by default, a camera connected). Then:

```sh
movetrics-fdt nokov-control start --host 192.168.1.20 --name jump01 --database-path "D:\NOKOV\project"
movetrics-fdt nokov-control stop --host 192.168.1.20 --name jump01
```

- `--host` is the address of the XINGYING computer. It can be a broadcast address.
- `--database-path` goes out as `DatabasePath`, as in the 4.7 manual. If XINGYING ignores it, add `--spaced-path` to send `<Database Path` as the 4.5 and 4.6 manuals show it (Python: `path_element="Database Path"`).
- With rigid-body or body templates loaded, `--database-path` must be XINGYING's current working directory, or the take cannot be opened in XINGYING's edit mode (the manual).

In Python, use `capture_start_message()`, `capture_stop_message()` and `send_capture_message()`.

**How it was tested.** The messages follow the manual's examples, field order and declaration, and read back through `parse_capture_message()`. Which path spelling XINGYING 4.6 accepts is still to be confirmed with NOKOV; `--spaced-path` covers either answer. With XINGYING running: not yet measured.

## 24.4 The FDT's analog outputs as a force plate in XINGYING

XINGYING reads analog force plates through an NI USB-6218 or USB-6225 data acquisition device, which the main camera clocks through its AUX output (the manual). An FDT with the analog board ([chapter 23](23-analog-outputs.md)) can feed one. To get everything below as a worksheet for your FDT, run `movetrics-fdt nokov-analog-setup --firmware <the FDT's version>` (`--json` prints it as data). The command refuses firmware before 1.2.8.21, whose moment outputs are 100 times too large.

**Wiring.** XINGYING's setup for Bertec analog plates puts Fx on channel 1, then Fy, Fz, Mx, My and Mz on channels 2 to 6. Wire the FDT's outputs the same way:

| XINGYING channel | Signal | Plate 1 output | Plate 2 output | Scale |
|---:|---|---|---|---:|
| 1 | Fx | A2 | A10 | 200 N per V |
| 2 | Fy | A3 | A11 | 200 N per V |
| 3 | Fz | A1 | A9 | 800 N per V |
| 4 | Mx | A5 | A13 | 72 N·m per V |
| 5 | My | A6 | A14 | 72 N·m per V |
| 6 | Mz | A4 | A12 | 72 N·m per V |

Leave A7, A8, A15 and A16 (centre of pressure, 1 cm steps) unconnected: XINGYING computes the centre of pressure from forces and moments.

**In XINGYING** (following its Bertec analog setup):

1. Under third-party devices, Channel Configuration, enter the six channels per plate in the order above, range ±10 V.
2. In Force Platform Parameter Settings, press `+` and add a six-channel analog plate type. Give it a size of 350 mm (x) by 600 mm (y), its position and direction in your lab, and the calibration matrix below.
3. Tick the analog option: **Enable AD** on the 4.6 manual's Bertec page, or Analog Connection on its AMTI page. XINGYING refuses Enable AD while the number of analog channels does not match the plates.

**Calibration matrix, candidate A.** Use this matrix: it needs no origin offset in XINGYING, so there is no origin sign to get wrong. Its rows are Fx Fy Fz Mx My Mz, its columns are channels 1 to 6, and its units are N per V and N·m per V. It moves the moments from the FDT's reference point, 30 mm below the plate's top surface, to the centre of the top surface (Mx − 0.03·Fy and My + 0.03·Fx), as the SDK's C3D files do ([chapter 21](21-writing-files.md)):

```
Fx   200     0     0     0     0     0
Fy     0   200     0     0     0     0
Fz     0     0   800     0     0     0
Mx     0    -6     0    72     0     0
My     6     0     0     0    72     0
Mz     0     0     0     0     0    72
```

**Candidate B** is the plain diagonal (200, 200, 800, 72, 72, 72) with the plate origin 30 mm below the top surface, if XINGYING offers an origin field; its sign convention is still to be confirmed with NOKOV.

The signs are the FDT's wire signs (the signs the FDT sends), in the axes of the type-2 plates in the SDK's C3D files. They are the push on the plate; a C3D file holds the opposite, the force of the floor on the person. Look at a C3D file that XINGYING has written: if Fz is positive under load there, turn the sign of all six rows of the matrix. Fy and Mx have the opposite sign to Movetrics Studio's CSV ([chapter 19](19-vocabulary-and-units.md)).

**Still to confirm with NOKOV:**

- which plate type fits a six-channel conditioned plate (no generic type is documented; the AMTI and Bertec analog types take six channels and a matrix);
- whether its matrix takes moments per volt in N·m or N·mm;
- the axis convention of the chosen type, and how the plate is oriented in the lab;
- whether an origin field exists;
- which way the FDT plate's +x and +y point relative to its cable connector.

**Check on site before use:**

1. Set Force Units to newtons (Force Plate Data window). Zero with the plates empty, either with XINGYING's Zeroing Option or by subtracting each channel's empty mean: the FDT's analog zero differs per unit by up to tens of mV, and 58 mV is 46 N of Fz. Check which zeroing default is set.
2. Stick a marker on each of the plate's four corners (the 4.6 manual's own check). In XINGYING's 3D view the four markers should sit on the corners of the drawn plate. If they do not, correct the plate's position and direction first.
3. Put a known weight at the plate centre. Fz should read the weight (within the 1.8 % gain tolerance), Fx and Fy should be near 0, and the centre of pressure should be at the plate centre.
4. Move the weight 100 mm along the long side, then 100 mm along the short side. The centre of pressure should move 100 mm the same way in XINGYING. If it moves the wrong way, the plate is rotated in XINGYING or a moment row has the wrong sign. If it moves 1,000 times too little or too much, the moment unit is wrong.
5. Push horizontally along XINGYING's +x and +y. Fx and Fy should take the sign XINGYING shows for that direction.
6. Later, record the same take digitally with `nokov-record` and compare it with XINGYING's force export.

**Limits.**

- The outputs change at most 500 times per second per plate; sampling them faster adds nothing.
- The outputs show a force about 16 to 19 ms after it happened at Studio's settings ([chapter 23, section 23.4](23-analog-outputs.md)), so the forces sit that far behind the markers unless you subtract a delay measured on your setup.
- Moments move in whole N·m, so the centre of pressure moves in steps of 1 N·m / Fz: 1.25 mm at 800 N, 10 mm at 100 N.
- XINGYING's manual says analog force plates and EMG cannot be used interchangeably with digital force plates or digital EMG (Noraxon over its SDK, for example). If XINGYING receives digital EMG, use take sync (24.2) or LSL ([chapter 22](22-lsl-and-sync.md)) instead of the analog route.

**How it was tested.** The setup is derived from the analog contract (`contracts/analog-outputs.v1.json`) and the SDK's C3D convention. The unit tests check computed consistency: applied to voltages made from known forces and moments, the matrix gives the same centre of pressure as `plate_cop` ([chapter 19](19-vocabulary-and-units.md)) and as the SDK's C3D writer, read back with ezc3d (a C3D reader library). The analog route is not run in XINGYING.

## 24.5 Sample-level alignment

NOKOV's Sync Unit has 5 V and 3.3 V TTL (logic-level signal) outputs and TTL inputs (the manual). There are two ways to align samples with it:

- **Camera sync into the FDT.** Wire a Sync Unit TTL output to the FDT's sync input, SYNC IN, and switch on event frames (`set_sync_mode(SyncMode.EVENT_FRAMES)`). Each edge (the moment the signal switches) then arrives in the stream with its FDT time, and `merge-c3d --align edges` uses the edges to line the FDT up with the camera frames ([chapter 25, section 25.3](25-motion-capture.md)).
- **The FDT's pulse into XINGYING.** With the analog route (24.4), record the pulse train of the FDT's sync output, SYNC OUT, on a spare NI channel next to the analog plates.

The FDT's sync modes run in every SDK client and in the simulator (simulated); with a Sync Unit: not yet measured.

## 24.6 XINGYING's data in Python

XINGYING also streams what it tracks to programs that use NOKOV's SDK: labeled and unlabeled markers, rigid bodies, skeletons and the force plates it reads, from any maker. The module `movetrics_fdt.nokov_sdk` reads that stream with NOKOV's own library. NOKOV publishes it for Linux (x64, aarch64, armhf) in its ROS repositories on GitHub, for example `mocap_nokov/deps/nokov_sdk/lib/x64/libnokov_sdk.so` (BSD-3-Clause). The Movetrics SDK does not include the library, so you point to your own copy.

1. In XINGYING's data broadcast panel, switch on the SDK.
2. Point the module to the library, check it, and start reading:

```sh
export MOVETRICS_NOKOV_SDK=/path/to/libnokov_sdk.so
movetrics-fdt nokov-sdk-check                      # the library's version and the layout check
movetrics-fdt nokov-stream --server 10.1.1.198     # the address shown in XINGYING's data broadcast panel
```

To read the stream from your own program, use `NokovClient`. Keep the `if __name__ == "__main__":` guard, because the library runs in a child process:

```python
from movetrics_fdt.nokov_sdk import NokovClient, NokovForcePlates

if __name__ == "__main__":                          # the library runs in a child process
    with NokovClient("10.1.1.198") as nokov:
        print(nokov.server, nokov.descriptions.force_plates)
        for item in nokov.items():                  # NokovFrame, NokovForcePlates or NokovMessage
            if isinstance(item, NokovForcePlates):
                print(item.frame, [plate.force for plate in item.plates])
```

**How it works.** Every build of the library exports a flat C interface that no header declares. The module calls it with ctypes, using the data layouts of NOKOV's header, `NokovSDKTypes.h`. The header comes in two generations with the same version comment:

| Library | The frame data | `NokovLibrary.frame_layout` |
|---|---|---|
| Builds 2.5.51.57 and 2.5.53.12 | Ends after `params` (152,208 bytes on x64) | `classic` |
| SDK 4.1.0 (its header is also the current one on GitHub) | Goes on with an extension block of 880,168 bytes (rigid-body angles, velocities and accelerations), 1,032,376 bytes in all | `extended` |

Before it connects, the module checks the layout. It writes a full-size frame with known values in every field and in the extension block, lets the library copy it and reads everything back. It refuses a library that differs. `NokovLibrary.frame_layout` says which generation the library copies. The buffers are full size, so neither generation can write past them.

The library runs in a child process, so a fault in the library cannot take your program down. Items arrive through a bounded queue; what does not fit is counted in `dropped`, not lost silently.

**Force plates per sub-frame and notices (SDK 4.1.0).** Libraries built with SDK 4.1.0 also export `SetAnalogChCallback` and `SetNotifyMsgCallback`, and the module reads both when they are there (`NokovLibrary.analog_channels`, `NokovLibrary.notifications`).

- XINGYING sends every analog channel it streams, force plate channels among them, with all the sub-frames (the analog samples within one camera frame) of that camera frame: up to 80 channels by 30 sub-frames. Each arrives as a `NokovAnalogFrame`, where `channels[c][s]` is channel c in sub-frame s.
- A `NokovNotice` says that something changed in XINGYING, for example the frame rate (`notice.frame_rate`). The camera frame rate also comes with the descriptions (`descriptions.frame_rate`).

```python
from movetrics_fdt.nokov_sdk import NokovAnalogFrame, NokovClient, NokovNotice

if __name__ == "__main__":
    with NokovClient("10.1.1.198") as nokov:
        print("frame rate", nokov.descriptions.frame_rate)
        for item in nokov.items():
            if isinstance(item, NokovAnalogFrame):
                print(item.frame, len(item.channels), "channels x", item.subframes, "sub-frames")
            elif isinstance(item, NokovNotice) and item.frame_rate:
                print("frame rate now", item.frame_rate)
```

**Nothing is converted.** The module passes the values on as the library gives them:

- Positions are in millimetres.
- Force-plate forces are in XINGYING's Force Units setting (N, kgf or lbf; the stream does not say which).
- The force plate's point and free moment come as the library gives them: the header defines neither their units nor their frame.
- Each item carries its arrival time (`time.monotonic()`). The frame's own `timestamp` is in milliseconds since 1 January 1970, as NOKOV's SDK documentation states.

On Windows, NOKOV's library comes from its download page; with that build the module is not yet measured.

**How it was tested.**

- In CI (automated test runs), against NOKOV's GitHub builds 2.5.51.57 and 2.5.53.12 (x64), without a XINGYING server: loading, version, the layout check (both builds copy the `classic` frame), a connection attempt that fails within the library's 5 s with its reason, and a clean shutdown.
- The SDK 4.1.0 parts (the extended frame, analog channels, notices and the frame rate) run end to end against a stand-in library compiled in the tests with the header's sizes and offsets. With a library built with SDK 4.1.0: not yet measured.
- The conversions are tested on frames built in memory.
- Not yet run against XINGYING.

## 24.7 Native support in XINGYING

Native support means a driver inside XINGYING that reads the FDT over USB, like the serial force plates XINGYING already supports, with no NI card. It would also work next to digital EMG, which the analog route (24.4) cannot. This table says what such a driver needs:

| Topic | What the FDT does | Where |
|---|---|---|
| Connection | USB serial port (FTDI FT232R), 1,500,000 baud, 8N1, no flow control; Bluetooth LE carries the same bytes | [chapter 02](02-transports.md) |
| Framing | Requests and replies start `FE ED` or `BE EF`, end `04 04`, CRC-16/CCITT-FALSE | [chapter 03](03-host-link-framing.md) |
| Start, stop, rate | START_STREAM 0x01, STOP_STREAM 0x05; SET_FILTER 0x1C sets 50 to 2,000 frames per second per plate and the low-pass | [chapter 04](04-host-commands.md) |
| Forces | One 24-byte frame per plate and sample: plate address, uint32 stamp (the sample's time on the FDT clock) in 0.1 ms ticks, Fx Fy Fz in N and Mx My Mz in N·m as int16 | [chapter 05](05-measurement-stream.md) |
| Axes and origin | Plate 350 mm by 600 mm; moments about a point 30 mm below the top surface | [chapter 19](19-vocabulary-and-units.md) |
| Camera sync | On FDTs with a sync jack: start on a rising edge on SYNC IN (the sync input), and every edge as an event frame in the stream (SET_SYNC_MODE 0x28) | [chapters 04](04-host-commands.md) and [22](22-lsl-and-sync.md) |
| Plate geometry | Each plate's size, place and turn in XINGYING's plate file, `forceplate.ini` | 24.7.1 |
| Testing without hardware | Byte test vectors for a parser; the simulator with two plates, or four with `--plates 4`, on a COM port (`--serial`, with a virtual pair such as com0com on Windows), a pseudo-terminal (`--pty`) or TCP | [chapters 15](15-conformance-and-testing.md) and [20](20-simulator.md) |

The reference clients in Python, TypeScript, MATLAB and C++ are complete implementations under Apache-2.0. The C++ client (24.7.2) is the closest starting point for a driver.

### 24.7.1 The plates in XINGYING's plate file

XINGYING keeps the geometry of its force plates in a plain text file, `forceplate.ini`. For each plate the file holds the type, the size, a serial, an origin offset, the centre of the top surface in the lab and a 3x3 rotation, then a rigid-body binding (a rigid body attached to the plate). It holds no calibration matrix, because a digital plate sends calibrated values. The SDK writes the file for F1-3D plates:

```sh
movetrics-fdt nokov-forceplate-ini --plate 0,300 --plate 400,300,180 --out forceplate.ini
```

Give one `--plate X,Y[,TURN]` per FDT plate, in plate order:

- `X,Y` is the centre of the top surface in the lab, in mm.
- `TURN` is the turn of the plate's +x from the lab's +x in degrees, counterclockwise seen from above (default 0).

The other options:

- `--height` sets the z of the top surfaces.
- `--type` sets the type name (default `Movetrics F1-3D`).
- `--serial` sets a serial per plate (default `FDT plate N`).
- `--keep FILE` keeps the plates already in a file, first and unchanged.

In Python, use `f1_3d_plate()`, `forceplate_ini()` and `read_forceplate_ini()` in `movetrics_fdt.nokov`. The SDK writes these lines:

| Line | What the SDK writes |
|---|---|
| Size | `1`, then 350 (the plate's x) and 600 (its y), in mm |
| Origin | `0 0 0`: the moments a driver hands over are about the centre of the top surface |
| Centre | The centre of the top surface in the lab, in mm |
| Rotation | `c s 0 / s -c 0 / 0 0 -1` for a turn a (c = cos a, s = sin a): the plate's axes in the lab, z down as in C3D type 2. The matrix is symmetric, so it reads the same whichever way it is applied |
| BindRigid | Offset `0 0 0` and the identity: no rigid body bound to the plate |

The FDT's moments refer to a point 30 mm below the top surface ([chapter 19](19-vocabulary-and-units.md)), so a driver moves them up to the top surface before it hands them over: `Mx - 0.03 Fy` and `My + 0.03 Fx` on the wire values (the values the FDT sends), in N·m and N, as the SDK's C3D writer does. The file is ASCII with Windows line ends, and every number has three decimals followed by two tabs.

Tested: an example file from XINGYING, read and written back, is identical byte for byte (measured). XINGYING reading a file written by the SDK: not yet measured.

### 24.7.2 A C++ starting point

The C++ library in `cpp/` (C++17, no dependencies, built with CMake) opens the FDT on a Windows COM port, a Linux or macOS serial port, or TCP for the simulator. It sets the rate, starts and stops the stream, and returns each plate's samples, sync events and gaps (samples that did not arrive) in SI units. `examples/sample_client.cpp` is a complete console program, and `cpp/README.md` shows how to build it with Visual Studio, MinGW-w64, GCC or Clang.

`examples/mocap_adapter.hpp` holds the arithmetic between the FDT's stream and the forms of force plate data that a motion capture program reads:

| Function | Gives |
|---|---|
| `amti_channels()` | The six channels of an AMTI-type plate: the force the subject applies to the plate, z down, moments about the centre of the top surface, in N and N·m |
| `c3d_type2_channels()` | The same as C3D FORCE_PLATFORM TYPE 2 channels: the ground reaction, in N and N·mm, as `merge-c3d` writes them |
| `lab_wrench()` | Force, centre of pressure and free moment in the lab, for a plate placed as in the plate file |
| `AnalogBlocks` | Samples packed per camera frame, channel by channel, as analog sub-frames (1,000 frames per second and a 100 Hz camera give 10 sub-frames) |

The adapter is tested by the firmware. It is a starting point for a driver: it has not been run inside XINGYING.

## 24.8 Ask for more

Tell Movetrics if your lab needs any of these:

- XINGYING's stream on Lab Streaming Layer next to the FDT;
- XINGYING's exports (C3D, `.forces`, `.anc`) imported into Movetrics Cloud (send a sample file of each);
- this chapter in Chinese.

NOKOV and XINGYING are NOKOV's names. Nothing here is tested or endorsed by NOKOV.
