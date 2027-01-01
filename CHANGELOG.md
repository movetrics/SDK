# Changelog

All notable changes to the Movetrics SDK (software development kit), newest first. The FDT (Force Data Terminal) is the box the force plates connect to; a host is the computer or phone that talks to it. Each entry says how it was checked: **measured** (a real FDT or a real recording), **simulated** (the SDK's simulator), or not yet run.

## Unreleased (2027-01-01): an FDT's Bluetooth name may end with four digits

- **From bridge 1.4.1.3** an FDT advertises `Movetrics-BLE` and the last four digits of its Bluetooth address, for example `Movetrics-BLE 82F5`, so two FDTs can be told apart. `discover_bridges()` and `BleTransport("Movetrics-BLE")` (Python) find both forms; `BleTransport("Movetrics-BLE 82F5")` picks one FDT. In a browser, filter by the service or with `namePrefix`.
- Tested: against a stand-in for the Bluetooth library (simulated).

## Unreleased 0.5.0 (2026-12-27): results from the Cloud say where they come from

Version 0.5.0 holds this entry and the two below. **If you wrote C3D or OpenSim files, or used `comb_mz`, with an earlier version, read those two: such files need to be written again, or corrected with one line.**

- **`origin` on every result** of the Cloud API: `movetrics_engine` for a value computed from the recording, `movetrics_capture` for one measured at the plates by a guided test in Movetrics Capture. A Capture result has a `metric_id` that starts with `capture.` and an `engine_version` of `null`. A recording can hold both, so filter on `origin` before you average ([chapter 18](docs/18-export-formats.md), section 6). The API contract, the Excel page and `CloudClient.results()` describe it.
- `examples/python/cloud_results.py` says "measured in Capture" for such a result.
- Tested: against a stand-in server that sends both kinds (simulated).

## Unreleased 0.5.0 (2026-12-24): C3D and OpenSim files hold the force of the floor on the person

- **Corrected: the horizontal forces in `write_c3d`, `write_mot`** (Python) and `movetrics.writeMot` (MATLAB). The files held the push on the plate where body models expect the force of the floor on the person, in a room mirrored front to back. Vertical force and centre of pressure on the plate were right. Write C3D and `.mot` files again from their recordings. New C3D files carry `MOVETRICS:ACTS_ON`; `merge-c3d` reads both kinds and was not affected.
- **Corrected: missing samples.** A sample missing on one plate only was written as 0 N. It now counts as a gap: refused, split, or closed on request (`gaps="fill"`, up to 20 ms, counted in the file).
- **Corrected: long recordings.** A C3D file counts at most 65,535 frames. Longer recordings now get several samples per frame, so readers see all of them.
- **Corrected: where the plates lie.** `Recording.from_studio` takes place, size and orientation of every plate from the exam's configuration, also for plates apart, turned or of different models. `write_csv` adds the `comb_` columns for any plates with a layout, with the true distance.
- **F1-3D S**: C3D and `.mot` files say no twist, and `comb_mz` stays empty, because this plate does not measure it (`Recording.no_twist`).
- **Corrected: `analog.to_vocabulary`** gives centre of pressure x of an F1-3D with the right sign.
- **Changed: `Recording.layout`.** The room is right-handed: X right, Y front, Z up. Corners made for the earlier room are refused with an explanation.
- **Reading files back**: a CSV with its `.csv.json`, a C3D of this SDK and a Studio CSV with its `-configuration.csv` now give `merge-c3d` the plates' layout and `no_twist`, so an F1-3D S gets no twist in the merged file.
- **`nokov-record --format c3d`** also writes the CSV when a take has moments in which a plate has no sample, so nothing a plate measured is lost. `--configuration` takes a Studio `-configuration.csv` of the set-up (`Recording.set_configuration`).
- **C3D files** hold any number of events (`LABELS2`, `TIMES2`, ...), and `MOVETRICS:TRIMMED` counts the rows of a ragged end that were left out.
- **New:** `combine()` takes the plates' centres (`centres_m`, TypeScript `centresM`).
- Tested: a simulated foot on plates in three orientations comes back from ezc3d with its force, centre of pressure and twist (simulated); the centre of pressure agrees with Studio's CSV within 0.5 mm on a real exam (measured). A run through OpenSim itself is not yet measured.

## Unreleased 0.5.0 (2026-12-23): the moment about the vertical of two plates, and the torque in OpenSim files

- **Corrected: `comb_mz` and `combine()`** (Python, TypeScript). The part that comes from pushing forward or back had the wrong sign. A left foot that pushes 100 N forward and a right foot that pushes 100 N back turn the floor clockwise seen from above, +35 N·m; the SDK gave -35. All other columns were right. To correct a CSV written before, add 0.35·(p1_fy − p2_fy) to its `comb_mz`. Studio's own `comb_MomentZ` counts this part the earlier way; the same line turns it into the SDK's `comb_mz` ([chapter 19](docs/19-vocabulary-and-units.md), section 3).
- **Corrected: the torque in `write_mot`** (Python) and `movetrics.writeMot` (MATLAB), for the same reason: a push along y beside the middle of a plate appeared as a torque. Write the `.mot` file again from its recording.
- **Vocabulary 1.1.0-draft**: the JSON file next to a CSV and the `MOVETRICS:VOCABULARY` entry of a C3D name it, so you can tell files with the corrected column from earlier ones (`1.0.0-draft`).
- **New in chapter 19**: the twist of one foot on its plate, and why r × F does not hold in the signs of the vocabulary. An F1-3D S does not measure `mz`; its value is 0.02 m · `fx`.
- Tested: six new cases in `vectors/vocabulary.json` start from the feet on the plates and give what one large plate under both would send; Python and TypeScript pass them. The sign follows from the firmware and from recordings on real F1-3D plates (measured). One push of known place and direction on a plate is not yet measured.

## Unreleased 0.4.2 (2026-12-20): Studio exports with plates on any FDT port

- **Studio exports name plates by FDT port.** Studio's current exports write each plate's columns under the port it is on, so an F1-3D S pair on ports 3 and 4 arrives as `p3_` and `p4_` with its own `comb_` columns. `read_studio_csv` (Python) and `movetrics.readStudioCsv` (MATLAB) now read any port; before, such a file was refused as having unexpected columns. `Recording.from_studio` keeps the port numbers, and `merge-c3d` recognises a Studio C3D with plates on any port.
- **The exam's plate layout.** `read_studio_csv` also reads the exam's `-configuration.csv` (`read_studio_configuration()` on its own), and `StudioRecording.plate_centres_m()` gives each plate's centre in the frame of the `comb_` columns: -0.155 / +0.155 m for an S pair 31 cm apart and -0.175 / +0.175 m for an F1-3D pair, each within 0.4 mm of a fit of Studio's own combined columns on a real export (measured). For plates side by side, `Recording.from_studio` turns the layout into C3D corners; with mixed models or orientations it states none rather than guess, and the writers ask for `recording.layout`.
- `StudioRecording.recorded_length_s` reads the recorded length under its current name (`Recorded data length (seconds)`) or its earlier one (`Recording duration (seconds)`).
- [Export formats](docs/18-export-formats.md): plate names are ports, the F1-3D S size, the current `-details.csv` fields (sample rate, timestamp unit, CoP threshold, session and recorded length), new sections on `-configuration.csv` and `-motion.csv`.
- Tested: Python and MATLAB tests with exams in Studio's current layout (an S pair on ports 3 and 4, an F1-3D pair on ports 1 and 2, mixed orientations), and the existing tests on the real 14 Oct 2026 export. The centre values above were measured on real exports; the new reader code ran on files written in their layout.

## Unreleased (2026-12-14): the sync cable starts from the system that gives the trigger

Documentation only; no change to the protocol or the clients.

- **Record with EMG and cameras**, section "With a cable": it now starts from the system that starts the session (connect its trigger or sync output to SYNC IN, turn event frames on, and optionally use START_ON_RISE). It gives the pulse length that SYNC IN needs at the default debounce of 0.5 ms (the minimum time a signal must hold) and says how to lower the debounce. It keeps the FDT's pulse train for systems that only have a trigger input, and gives SYNC OUT's 3.3 V level. The LSL list no longer names Delsys, which has no LSL app of its own; it points such systems to the sync jack and the analog outputs.
- Tested: the code on the page against the simulator (sync profile, a SYNC IN pulse every 0.5 s): every pulse arrived as `sync_in_rise` with the default and with a 0.1 ms debounce, and the pulse train reported its SYNC OUT edges (simulated).

## Unreleased 0.4.1 (2026-12-05): a C++ client, and XINGYING's SDK 4.1.0

- **C++ client** ([`cpp/`](cpp/)): a C++17 library with no dependencies, built with CMake on Windows (Visual Studio 2022, MinGW-w64), Linux (GCC, Clang) and macOS (Apple Clang). It opens the FDT on a COM port or a serial device at 1,500,000 baud, or the simulator over TCP, sets the rate, starts and stops the stream, and returns each plate's samples in SI units, sync events and gaps, like the other clients. It sends the same eight commands and refuses every other code before a byte is written. `examples/sample_client.cpp` is a complete console program; `examples/mocap_adapter.hpp` shows the conversions a motion capture driver needs (AMTI-type channels, C3D type-2 channels, lab-frame force, centre of pressure and free moment, analog sub-frames per camera frame). Site page "C++ in 5 minutes".
- **XINGYING's SDK 4.1.0** in `movetrics_fdt.nokov_sdk`: the current `NokovSDKTypes.h` continues the frame with an extension block, 1,032,376 bytes on x64 instead of 152,208. The layout check now copies full-size frames, so a library of either generation copies without writing past the buffer, and `NokovLibrary.frame_layout` says which one it copies (`classic` or `extended`). Before, the check gave the library a buffer of the older size, which a library built with the current header would overrun. With 4.1.0 libraries, XINGYING's analog channels arrive as `NokovAnalogFrame` (force plate channels among them, up to 80 channels by 30 sub-frames per camera frame), its notices as `NokovNotice` (for example a new frame rate), and the frame rate also in `descriptions.frame_rate`. `timestamp` is milliseconds since 1970. [Chapter 24](docs/24-nokov.md), section 24.6.
- **XINGYING's plate file**: `movetrics-fdt nokov-forceplate-ini` and `forceplate_ini()` write F1-3D plates (350 x 600 mm, placed and turned in the lab) into `forceplate.ini`, the file in which XINGYING keeps its plates' geometry; `read_forceplate_ini()` reads one, and `--keep` keeps the plates already in it. [Chapter 24](docs/24-nokov.md), section 24.7.1.
- **Simulator**: `--plates N` sets how many plates it serves (two by default, four like a four-plate FDT), and `--serial PORT` serves a COM port (with a virtual pair such as com0com on Windows), so a program's serial code runs without an FDT. SYNC IN pulses keep their exact times when the event loop wakes late. [Chapter 20](docs/20-simulator.md).
- **Fixed**: `NokovClient` raised `TypeError` when XINGYING sent a frame before the descriptions were read; such frames are now kept and returned first.
- Tested: the C++ client passes the 53 byte-level cases, the sync events and the vocabulary, runs against a scripted FDT, and runs end to end against the simulator over TCP and a pseudo-terminal with two and four plates (simulated; Linux with GCC and Clang and warnings as errors, and in CI also with Visual Studio 2022 on Windows and Apple Clang on macOS). The SDK 4.1.0 parts run against a stand-in library compiled in the tests to the header's sizes and offsets; NOKOV's two published Linux builds pass the layout check and copy the classic frame. The plate file reproduces an example file from XINGYING byte for byte (measured), and a XINGYING take with two plates of its own keeps its markers, channels and plates through `merge-c3d`, the added plate reading back with the sign convention of XINGYING's plates (measured, one file). Not yet run: the C++ client with a real FDT, a library built with SDK 4.1.0, and XINGYING reading a plate file written by the SDK.

## Unreleased (2026-12-02): every page says what works, what you do and how you know

Documentation only; no change to the protocol or the clients.

- **What ran on a real FDT, everywhere it applies**: the Python client's run of 2 November 2026 (two plates at 2,000 samples per second each over USB, three runs of 30 s without a lost sample; version, status, keep-alive and sync-mode replies; Bluetooth from a desktop at 100 to 500 per second per plate) now appears in the overview, chapters 02, 04, 05, 06 and 15, the start pages, the Python, TypeScript and MATLAB READMEs and the conformance report, which said before that nothing had run on hardware.
- **Units**: [chapter 5](docs/05-measurement-stream.md), section 3.3, states that the stream's integers are newtons and newton-metres, as the vocabulary and the analog scale already did.
- **What you do**: [chapter 15](docs/15-conformance-and-testing.md) gives the L2 and L3 run on your own FDT step by step; [chapter 22](docs/22-lsl-and-sync.md) gives the wiring and modes for two FDTs as one; [chapter 24](docs/24-nokov.md) gives both ways to align samples with NOKOV's Sync Unit; the OpenSim and file pages say how to check the horizontal force direction with one push.
- **How you know it worked**: the camera merge, the sync helpers and the LSL pages lead with the checks every run reports (read-back, residual, missed edges), and keep the evidence labels (measured, simulated, not yet measured) in a "How it was tested" place instead of the first lines.
- Fixed: the overview lists chapters 24 and 25; references to sections that are not part of the public chapters are gone; the simulator chapter installs from GitHub; the browser example serves the SDK's root folder; AGENTS.md points a client author to the right chapters.

## 0.4.0 (2026-12-02): the plates inside a camera system's C3D

Version 0.4.0 holds this entry and the XINGYING 4.6 entry below.

- **`movetrics-fdt merge-c3d camera.c3d fdt.c3d`** and `movetrics_fdt.mocap.merge_c3d()` write one C3D from a camera system's file of a take (NOKOV XINGYING, Vicon, Qualisys, OptiTrack and others) and the FDT recording of the same take: the camera's markers, analog channels and force plates untouched, each FDT plate added as a TYPE-2 force platform in the camera's lab frame, the way camera systems write their own (of 31 TYPE-2 plates in 12 files from other makers' systems, all have the plate's z axis down, and 23 of the 24 that carry load give an upward force). Plates are placed from four corner markers found by shape, or from a setup saved from an earlier take; rod taps show which way round each plate lies. The clocks are lined up by SYNC IN edges, rod taps, XINGYING's trigger as `nokov-record` recorded it, or an offset given by hand, and the FDT signal is resampled onto the file's analog clock (a whole number of samples per camera frame). The report (`.merge.json`, and a `MOVETRICS_MERGE` parameter group in the file) gives the verdict (`PASS`, `PASS_WITH_WARNINGS`, `REJECTED`), the time method with its residual and 95 % statistical uncertainty, the centre of pressure against the rod tip, a test of the horizontal force signs from slanted pushes, and what was not measured. After writing, the file is read back with ezc3d and compared. [Chapter 25](docs/25-motion-capture.md), the site page "Plates in your camera's C3D".
- Tested: synthetic takes (plate turns, camera rates of 100 to 250 Hz, two plates, 80 ppm drift, SYNC IN edges, setups, metre and cropped files, more than 255 analog channels, holes, reversed horizontal forces, refusals, the command line), where the offset comes back within about 0.2 ms (simulated); 23 real C3D files from other makers' systems, which keep their markers, analog channels and plates (read back with ezc3d; the `c3d` package reads the added channels the same). Not yet run with a real FDT next to a camera system, and merged files not yet checked in Visual3D or OpenSim; the directions of the horizontal forces follow from the plate convention and are tested by slanted rod pushes in a take.

## Unreleased (2026-12-02): XINGYING 4.6's capture messages are read too

- **Take sync with XINGYING 4.6**: the 4.5 and 4.6 manuals write the path field of the Remote Trigger and Remote Control messages as `<Database Path VALUE=…>` (two words, not well-formed XML), and one 4.6 example has `< Delay`; the 4.7 manual writes `DatabasePath`. `parse_capture_message()` now repairs both, so `nokov-record` cuts a take whichever spelling XINGYING sends. Before, such a message was refused and no take was cut. The field is always called `DatabasePath`, and each repair is listed in the message's warnings.
- **Remote Control**: `nokov-control start --spaced-path` (Python: `capture_start_message(..., path_element="Database Path")`) sends the path the 4.6 way, for a XINGYING that ignores `DatabasePath`. The default is unchanged.
- **[Chapter 24](docs/24-nokov.md)**: checked against the 4.6 manual; names its Enable AD option; the on-site check list starts with the manual's four-corner marker check.
- Tested: the 4.6 manual's three differing examples byte for byte (same fields as the 4.7 examples), and a take cut from the 4.6 trigger pair in a unit test. Not yet run with XINGYING.

## 0.3.4 (2026-11-29): the Cloud token stays on https, and status reads are bounded

- **Cloud token**: Python `CloudClient` and MATLAB `movetrics.Cloud` require an https base URL (plain http only for a local test server on `localhost`, `127.0.0.1` or `[::1]`). Python `CloudClient` refuses a redirect to another scheme, host or port instead of following it, so the bearer token is never sent outside the base URL's origin ([chapter 18](docs/18-export-formats.md), section 6). The MATLAB example keeps `MOVETRICS_TOKEN` in the environment, never in `startup.m`.
- **Status reads**: `get_status()` and `getStatus()` stop at five records, the most a reply holds; only status records extend the quiet window, and an overall time limit caps the whole read. The Python reply buffer is bounded. [Chapter 3](docs/03-host-link-framing.md), section 3.6, says how a client ends a GET_STATUS reply.
- **API page**: the Cloud API reference loads its viewer script (Scalar 1.74.0) with Subresource Integrity, so the browser refuses it if the CDN serves different bytes.
- Tested: Python Cloud and client tests, a TypeScript test that a reply ends at the fifth record, MATLAB checks of the https rule (no network needed). Not yet run against an FDT.

## Unreleased (2026-11-28): analog timing and sync, stated in full

Documentation only; no change to the protocol or the clients.

- **[Chapter 23.4](docs/23-analog-outputs.md)**: the delay of the analog outputs in its four parts (frame latency, output updates, low-pass filter, output stage): about 16 to 19 ms at Studio's 1,000 frames/s and 50 Hz, about 11 to 13 ms with the low-pass off (computed from the firmware code, not yet measured on an FDT). The earlier "about 12 ms" counted the frame latency at 500 frames/s only. Why a trigger on SYNC IN does not remove the delay today, how to measure it with a tap test, and two planned changes: outputs without the low-pass, and the SYNC IN level sent out with the analog forces, so that the delay cancels.
- **[Chapter 22](docs/22-lsl-and-sync.md)**: what a sync edge corrects and what it cannot (a filter's delay, the plate's electronics); the LSL clock map keeps the frame latency as its constant part.
- **[Chapter 5](docs/05-measurement-stream.md)**, sections 4.8 and 4.10: the frame latency delays when a frame leaves the FDT, not its stamp. Chapter 24, the NOKOV worksheet and the site's Time and sync and EMG and cameras pages carry the same numbers.

## Unreleased 0.3.3 (2026-11-22): Bluetooth bridge 1.4.1.1 and 1.4.1.2, version 0.3.3

Version 0.3.3 holds this entry and the four entries of 16 November below.

- **Bridge 1.4.1.0 refused paired hosts**: it answered every write of a paired host to RX and to the update characteristics with ATT error 0x05, so a paired host looked unpaired. When the status line reads `fw=1.4.1.0`, a refused write in the Python `BleTransport` now also says to update the bridge to 1.4.1.1 or later, since pairing again does not help there (`refusal_hint`). Tested against a fake bleak.
- **[Chapter 2.12](docs/02-transports.md)**: use bridge 1.4.1.1 or later; from 1.4.1.1 a Just Works build no longer insists on Secure Connections; from 1.4.1.2 the bridge starts nothing at the connection (security request after 1 s, link requests after access); the reset button's double press did not yet forget paired devices on a real unit; what was measured on one FDT with bridge 1.4.1.1.
- **Public copy of the SDK**: a call such as `len(firmware)` in `relay.py` and the link to `docs/` in the README now keep their text; `tools/gen_clock_map_vectors.py` is part of the repository, so the vectors README links to it.

## Unreleased (2026-11-16): XINGYING's stream in Python through NOKOV's library, experimental

- **`movetrics_fdt.nokov_sdk`**: `NokovClient(server)` reads what XINGYING streams to SDK programs (labeled and unlabeled markers, rigid bodies, skeletons, analog values, and the force plates XINGYING reads from any maker, with their descriptions: size, corners, calibration matrix, C3D type, channel names) through NOKOV's own `libnokov_sdk.so`, which the SDK does not include (`MOVETRICS_NOKOV_SDK`). It calls the library's undeclared flat C interface with ctypes and the layouts of NOKOV's `NokovSDKTypes.h` 1.3.0.12, refuses a library whose layout differs (a known frame copied by the library and read back field by field), runs the library in a child process, and counts what a full queue drops. Nothing is converted: positions in mm, forces in XINGYING's Force Units, names decoded as UTF-8 or GBK. CLI: `nokov-sdk-check`, `nokov-stream`. Tested: the layouts against offsets compiled from the header, the conversions on frames built in memory, and, in a new CI job that fetches NOKOV's library from its GitHub repositories at pinned commits, both published builds (2.5.51.57, 2.5.53.12): version, layout check, a connection that fails within the library's 5 s with its reason, clean shutdown. Not yet run against XINGYING.
- **NOTICE** carries NOKOV's BSD-3-Clause notice for the re-declared layouts.

## Unreleased (2026-11-16): NOKOV XINGYING take sync and analog plate worksheet

The FDT next to NOKOV's XINGYING motion capture software, from XINGYING's manual (4.7, English and Chinese) and NOKOV's public GitHub. No XINGYING system was available: nothing in this entry has run with XINGYING; what was run is said for each item.

- **A file for every XINGYING take**: `movetrics-fdt nokov-record` streams the FDT continuously and cuts a take at each of XINGYING's Remote Trigger messages (UDP, port 7061): `<take>.csv` or `.c3d`, named like the take, plus `<take>.nokov.json` with the messages, their arrival and the cut in FDT time. The arrival is mapped onto the FDT clock with the LSL clock map (`ClockMap.to_device`, new, its exact inverse), so takes are aligned to the trigger's arrival, not to the sample. Repeats from a second network card count once; stray stops, a start before a stop, a stop naming another take, `RESULT` other than `SUCCESS` and messages that needed repair are noted in the take; nothing is overwritten; take names keep their script and lose what file systems refuse. `--lsl` also publishes the FDT on LSL with one marker per trigger. Tested: the manual's four example messages byte for byte, UTF-8 and GBK names, hostile datagrams, the cutter on synthetic streams, and end to end over local UDP with the simulator, where a 2.16 s take held 2,162 samples per plate at 1,000 frames/s (simulated). A Windows CI job runs these tests.
- **Start and stop XINGYING**: `movetrics-fdt nokov-control start|stop` sends the Remote Control messages (UDP, port 7060) as in the manual's examples; `nokov-listen` shows what XINGYING sends. Not yet sent to XINGYING.
- **The analog outputs as a XINGYING force plate**: `movetrics-fdt nokov-analog-setup` prints the wiring (XINGYING channels 1 to 6 = A2, A3, A1, A5, A6, A4 for plate 1), a calibration matrix in N per V and N·m per V with the moments moved to the top surface as the SDK's C3D files do, what XINGYING's manual leaves open, the known-load check to run first and the limits. It refuses firmware before 1.2.8.21. Computed consistency only: the matrix gives the same centre of pressure as `plate_cop` and as the C3D writer read back with ezc3d. Not run in XINGYING.
- **Docs**: [chapter 24](docs/24-nokov.md), the site page "Work with NOKOV XINGYING", cross-references in chapters 22 and 23, the EMG and cameras page, the READMEs and AGENTS.md.

## Unreleased (2026-11-16): LSL from a web page and from MATLAB, the clock map pinned down

The FDT reaches LabRecorder from every client: Python as before, a web page through a local relay, and MATLAB. Nothing in this entry was run with a real FDT, LabRecorder, a browser, MATLAB itself or Noraxon hardware; what was run is said for each item.

- **LSL relay for web pages**: `movetrics-fdt lsl-relay` (Python, extra `relay`: pylsl and websockets) takes what a page's `FdtClient.samples()` yields over a WebSocket on 127.0.0.1 and publishes it with `LslBridge`, so a browser recorder and LabRecorder can share one FDT. It accepts pages served from this computer and programs without an Origin header, other sites only with `--allow-origin`; one page at a time (1013 to a second); it refuses bad data with 1007 or 1008 and a reason, and takes the streams off the network when the page leaves. TypeScript `LslRelay` (no runtime dependencies) sends the items within 10 ms, a missing centre of pressure as `null`, and stops with `LslRelayError` when the relay closes. Tested: message checks without a network, the relay end to end with a WebSocket page and an LSL inlet, `LslRelay` against a fake socket, and the whole chain with the simulator: the TypeScript client in Node read it over TCP for 8 s at 1,000 frames per second per plate, and all 8,000 samples of plate 1 reached an LSL inlet within 0.07 ms of the 1 ms spacing after the warm-up (simulated).
- **MATLAB**: `movetrics.LslBridge` publishes the same streams (names, channels, units, description, device label) with liblsl-Matlab, from what `movetrics.Fdt.read` returns; `movetrics.ClockMap` is the clock map. Tested in GNU Octave 8.4 with liblsl-Matlab and liblsl 1.18: 20 ms reads arriving 3 to 13 ms late gave rising stamps within 0.2 ms of the 1 ms spacing after the warm-up, NaN centre of pressure and markers kept (simulated). The Octave suite has 68 checks, one more with liblsl-Matlab on the path. Not yet run in MATLAB.
- **The clock map, exactly**: [chapter 22](docs/22-lsl-and-sync.md) states the method step by step, and `vectors/clock_map.json` (3 cases, from `tools/gen_clock_map_vectors.py`, not from a client) pins it pair by pair. The Python and MATLAB clock maps pass it, the MATLAB one also in batches of 7.
- **`LslBridge.close()`** (Python) pushes what is pending and takes the streams off the network; pushing afterwards raises `RuntimeError`.
- **Next to Noraxon EMG**: chapter 22 and the EMG page say how to record Noraxon EMG with the FDT in LabRecorder through Noraxon's own MIT-licensed bridge, Noraxon-LSL. Written from its published code and README; not run with Noraxon software or hardware.
- **Docs**: the Python, TypeScript and MATLAB READMEs, the EMG and cameras page, the tested page, the vectors README and AGENTS.md describe the relay and the MATLAB bridge.

## Unreleased (2026-11-16): LSL install line, two FDTs on one network

- **LSL install line**: [chapter 22](docs/22-lsl-and-sync.md) and `examples/python/lsl_stream.py` said `pip install 'movetrics-fdt[lsl,serial]'`, which fails because the package is not on PyPI. Both now give the GitHub install, as the README and the site already did; the example also gives the editable install from a checkout, and so does the examples README. The LSL test's skip message names `pylsl`. Checked on Linux: the GitHub install, pylsl 1.18.7 from the `lsl` extra, and the LSL test.
- **Two FDTs on LSL**: `LslBridge(..., device="B")` publishes `Movetrics FDT B plate 1`, … with source ids `movetrics-fdt-B-plate1`, …, and writes the label into each plate stream's description; `examples/python/lsl_stream.py` takes `--device B` and prints the stream names to tick in LabRecorder. Before, two FDTs on one network published the same names and ids, and the module docstring said the id held the FDT's serial number, which the SDK does not read. Without `device`, names and ids are unchanged. Tested with two bridges through pylsl on one machine (Linux, pylsl 1.18.7); not run with two real FDTs.

## Unreleased 0.3.2 (2026-11-15): one stream owner, paired Bluetooth, analog zero

Newer FDT firmware keeps a stream with the host that started it, and newer Bluetooth bridges talk only to a paired host. Nothing in this entry was run on a real FDT by the SDK; the firmware facts are read from the firmware's code and its own tests.

- **The error for a NACK 8** (the FDT refusing START or STOP) now says what it most likely means: from firmware 1.2.8.28 the stream stays with the port (USB or Bluetooth) that started it, and the other port may only ask seven questions. `NackError.hint` (Python) and `FdtNackError.hint` (TypeScript) carry the explanation. Tested against fake transports.
- **Bluetooth pairing**: `BleTransport(address, pair=True)` asks the system to pair before subscribing (Linux, or a system that does not ask by itself); `bridge_needs_pairing(transport.bridge_status)` tells a pairing bridge (1.4 and later) from an older one. When the bridge refuses an unpaired host, `open()` or the write raises `TransportError` that explains the pairing window. Tested against a fake bleak. The Bluetooth example gained `--pair`.
- **Bytes between frames**: after a press of the FDT's reset button a Bluetooth host can receive up to three 8-byte bursts between replies. The Python and TypeScript decoders skip them; new tests feed every nonce (a 16-bit number inside the burst) of both kinds of burst, including those that put a frame header inside the burst.
- **Docs**: [chapter 2](docs/02-transports.md) sections 2.3 and 2.12 (stream owner, pairing, status fields, the burst), [chapter 5](docs/05-measurement-stream.md) section 4.5, the command registry gains 0x66 (factory test). The capability table gains `stream_stays_with_starting_port`.
- **Analog outputs** ([chapter 23](docs/23-analog-outputs.md), `contracts/analog-outputs.v1.json` 1.1.0): the zero offset is per unit (tens of mV possible; subtract the empty-plate mean), firmware before 1.2.8.21 gives moment outputs 100 times too large, keep the plates empty while Studio starts a test, start recording after the stream runs, use one rate and filter, and on an F1-3D S plate Mz is computed from Fx. The scale applies from 1.2.8.21.
- **Docs site**: the Python page shows Bluetooth with pairing; the EMG and cameras page adds the analog zero and firmware notes.

## Unreleased 0.3.1 (2026-11-08): four plates on one FDT

Some FDTs read four plates. Nothing in this entry was run on a real FDT by the SDK; the firmware facts are **measured** on real FDTs or read from the firmware's code.

- **Status from a four-plate FDT**: `get_status()` (Python) and `getStatus()` (TypeScript) accept up to five records, the general one and plates 1 to 4. Version 0.3.0 refused that reply. Tested on derived records.
- **`combine()`** refuses a plate other than 1 and 2, and the CSV writer adds `comb_` columns only for exactly plates 1 and 2. Before, a recording of plates 3 and 4 alone got `comb_` columns as if both stood in the middle.
- **Ask the FDT**: builds numbered 1.2.8.24 and 1.2.8.25 differ. Probe with GET_SYNC_MODE and count the plates in the stream instead of trusting the version. The capability table says so and gains four-plate rows ([chapter 5](docs/05-measurement-stream.md), section 14).
- **Four plates in the docs** ([chapter 5](docs/05-measurement-stream.md) section 14, [chapter 6](docs/06-status-health-versions.md) section 2.1): plate addresses 1 to 4, one START placeholder per plate slot, up to 1,000 frames per second per plate with four plates (2,000 loses about 22 %, measured), a first frame 2.4 s after a reset (measured), a watchdog restart after a hang (send START again), and the pad clip bit in the SATURATION event.
- **Docs site**: "Four plates on one FDT" on the units page; the sync page says to ask the FDT for sync.
- **Docs wording**: the reference chapters now describe the protocol a host relies on. Internal review notes (lists of open questions and of differences between sources) are no longer published.

## Unreleased (Python, 2026-11-02)

First run of the Python client against a real FDT (firmware 1.2.8.24, two plates), **measured** on a Mac.

- **USB**: firmware and status replies decode; KEEP_ALIVE 300 is accepted and 0 is refused before sending; 30 s at 2,000 frames per second per plate arrived complete in three runs; opening the port does not reset the FDT; after STOP the port is silent.
- **Bluetooth**: 100 to 500 frames per second stream; 1,000 drops the Mac's link within about a second (a phone streams faster through the same bridge). When a link drops without STOP, the bridge stops the stream itself.
- **`BleTransport`** refuses the name `Movetrics-BLE` when more than one FDT answers to it, and lists their addresses. Every FDT advertises that name.
- **`discover_bridges()`** (new) lists the FDTs in Bluetooth range, strongest signal first.
- **STOP and KEEP_ALIVE** are retried for up to about 4.5 s when the bridge is busy (ATT error 0x11). START and the other commands are never retried.
- **`set_rate()`**: a low rate needs a lower filter, for example `set_rate(100, cutoff_hz=40)`; the default 50 Hz cutoff must be below half the rate.

## Unreleased (docs, 2026-11-01)

No code or protocol change; the packages stay at 0.3.0.

- **Android app CSV** ([chapter 18](docs/18-export-formats.md), section 7): the Movetrics Android app's "Data as CSV" now writes the same wide table as the SDK's CSV writer (newtons, newton-metres, metres, Studio's signs, CoP empty below 50 N), named with the FDT firmware. Read from the app's code, not run on a phone here.
- **Where each client stands** ([chapter 19](docs/19-vocabulary-and-units.md), section 7): TypeScript, MATLAB and the Android app now use the shared vocabulary (the common names and units); the table said "not yet" or "raw wire values" for them. The Cloud API still uses Studio's channel names.
- **Compatibility**: the sync-modes row says which firmware line 1.2.8.24 is built on; versions 1.2.8.21 to 1.2.8.23 have no sync. Not yet measured on hardware.
- **Wording**: chapter 18's sources and the Cloud export note name the Cloud, not the firmware, as their source; chapter 22 says where the sync wiring will appear instead of a garbled internal reference.
- **Docs site**: the Cloud API page uses the Movetrics brand colours and fonts, light and dark (already live since 28 Oct; now kept in the source).

## 0.3.0 (2026-10-28): first public release

One vocabulary for every client, a simulator, files for other tools, and sync.

### Added

- **Shared vocabulary** ([chapter 19](docs/19-vocabulary-and-units.md), [`contracts/vocabulary.v1.json`](contracts/vocabulary.v1.json)): `t` in seconds from the FDT clock, `fx fy fz` in N, `mx my mz` in N·m, `cop_x cop_y` in m, plus `events` and `gaps`, with the signs of Movetrics Studio's files. Python `FdtClient.samples()`, TypeScript `client.samples()`, MATLAB `Fdt.read()`. Combined two-plate moments and CoP agree with Studio's export within 0.004 N·m and 0.29 mm rms (measured).
- **Simulator** (`movetrics-fdt simulate`, [chapter 20](docs/20-simulator.md)): a virtual FDT on TCP or a pseudo-terminal that speaks the real protocol, with standing, jumping or empty plates, a Studio replay, sleep and wake, dropped frames, stalls and clock drift.
- **File writers** ([chapter 21](docs/21-writing-files.md)): CSV with a JSON companion (units, gaps, events), C3D that OpenSim's reader places within 0.30 mm rms of Studio's CoP (measured), and OpenSim `.mot` external loads. Gaps are refused or split, never hidden.
- **Lab Streaming Layer** ([chapter 22](docs/22-lsl-and-sync.md)): one outlet per plate plus markers, FDT time mapped to the LSL clock (drift 0.13 ppm, residual 0.012 ms, simulated).
- **Sync**: clock alignment from sync pulses (`movetrics_fdt.sync`), and the FDT's sync modes (start or stop on the SYNC IN jack, SYNC OUT pulses, event frames) on firmware with the sync jack, found by asking the FDT (`get_sync_mode()`). Not yet measured on hardware.
- **Analog outputs** ([chapter 23](docs/23-analog-outputs.md)): scale, signs and limits of the sixteen ±10 V outputs, and `movetrics_fdt.analog` to turn recorded volts back into the vocabulary.
- **Excel**: a ready workbook and Power Query code that pull Movetrics Cloud results, recordings and samples. Not yet run in Excel itself.
- **TypeScript client 0.3.0**: `setRate`, `setSyncMode`, `getSyncMode`, event frames and the vocabulary.
- **MATLAB toolbox**: vocabulary output, sync modes, `writeMot`. Tested in GNU Octave 8.4, not yet in MATLAB.
- **Contracts**: firmware capabilities by version ([`COMPATIBILITY.md`](COMPATIBILITY.md)), the Cloud API as OpenAPI 3.1, and the analog scale.
- **Conformance**: `vectors/vocabulary.json` and `tools/conformance.py`, which runs every client and writes [`CONFORMANCE.md`](CONFORMANCE.md).
- **Docs site** for [developers.movetrics.com](https://developers.movetrics.com), `AGENTS.md` and a start prompt for AI assistants.

### Changed

- Python `keep_alive(0)` is now refused, as in the TypeScript client: 0 would turn the FDT's sleep off and drain its battery.

## 0.2.0 (2026-10-28): rate setting, Studio files, Cloud API, MATLAB

- `set_rate(frames_per_second, cutoff_hz)`: 50 to 2,000 frames per second per plate on firmware 1.2.8.0 and later. 2,000 per plate over USB lost no frame (measured on an FDT with the firmware team's tool).
- Readers for Movetrics Studio CSV, details and C3D exports, tested on real exports.
- `CloudClient` for the Movetrics Cloud read API (personal access token from the environment).
- MATLAB toolbox `+movetrics`: live stream, Studio files, Cloud API, `plateCop`.
- Chapter 18: the files and streams a Movetrics system produces.

## 0.1.0 (2026-10-08): the host link

- The protocol specification of the FDT host link: transports, framing, commands, the stream, status and versions.
- Byte-level test vectors and two reference clients, Python and TypeScript, that pass them.
