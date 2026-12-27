# 25 Add the plates to a camera system's C3D

Merge a camera system's C3D with the FDT recording of the same take, with each force plate placed in the camera's lab.

A camera system (NOKOV XINGYING, Vicon Nexus, Qualisys QTM, OptiTrack Motive and others) writes its markers to a C3D file, a common file format for motion capture data. The FDT (Force Data Terminal), the Movetrics unit that the force plates connect to, records the forces on its own clock. `movetrics-fdt merge-c3d` writes one C3D from the two: the camera file as it was, plus each FDT plate as a standard force platform placed in the camera's lab frame (the camera system's coordinates). A C3D reader then computes the forces and the centre of pressure (CoP, the point on the plate where the total force acts) where the plate really is. The merged file also says how the two clocks were lined up and how well. Python module: `movetrics_fdt.mocap`.

**How you know a merge worked.** Every merge measures itself. The report gives the clock alignment's residual and uncertainty, how far the centre of pressure lay from the rod tip (the end of a marked rod that you tap on the plates, section 25.2), and a read-back of the written file with ezc3d (a C3D reader library). All are measured in that take, and the verdict refuses a file that fails them. The limits behind the verdict are design choices, not specifications. The merge is tested on synthetic takes and on 23 real camera files from other makers' systems (25.9). With a real FDT next to a camera system it is not yet measured, so open the first merged file of a new lab setup once in your camera software and check the plates against its own view.

## 25.1 Quick start

Install the SDK with its `c3d` extra, then merge the camera file of a take with the FDT recording of the same take:

```sh
pip install "movetrics-fdt[c3d] @ git+https://github.com/movetrics/sdk#subdirectory=python"
movetrics-fdt merge-c3d jump01.c3d jump01-fdt.c3d --save-setup lab.json
```

`jump01.c3d` is the camera file of the take. `jump01-fdt.c3d` is the FDT recording of the same take: a C3D or CSV written by this SDK (`write_c3d`, `write_csv`, `nokov-record`'s take files), or a Movetrics Studio export. The command writes:

- `jump01-movetrics.c3d`: the combined file (`-o` names another);
- `jump01-movetrics.c3d.merge.json`: the report (25.6);
- with `--save-setup`, `lab.json`: where the plates lie and which way round, for later takes in the same lab (25.2).

It prints the report and exits with 0 when the file passed (`PASS` or `PASS_WITH_WARNINGS`), or with 2 when it was refused (`REJECTED`, nothing written). `--check` says what a merge would do and writes nothing.

On a synthetic take, the output looks like this. It shows the verdict, what was read from each file, how the clocks were lined up (section 25.3), where each plate was placed and how close the centre of pressure came to the rod tip, and the read-back checks:

```text
Verdict  PASS -> jump01-movetrics.c3d
Camera   1200 frames at 200 Hz, 8 markers, no analog channels, 0 plate(s) already in the file
FDT      plates [1] at 1000 Hz, 6.999 s (sdk-c3d), written at 1000 Hz (5 per camera frame)
Time     taps: offset -1234.5678 s, drift 0 ppm (not fitted), residual 0.09 ms rms over 5, +/-0.09 ms (95 %, statistical)
Plate 1 -> C3D plate 1: placed from markers (FP1_A FP1_B FP1_C FP1_D), orientation from taps; CoP vs rod tip 0.1 mm rms, max 0.1 mm over 5 tap(s)
Checks   markers_unchanged yes; readback_force_max_n 0.0; readback_cop_max_mm 0.0
Note     clocks not compared for drift: at 66 ppm (the difference measured between an FDT and a phone) this take's far end would be 0.2 ms off
```

Simulated takes agree this well because the simulation is exact; a real take shows larger numbers, and the report gives them.

## 25.2 Record a take that merges well

To record a take that merges well, put markers on the plate corners, tap the plates with a marked rod, keep the plate setup for later takes, and record the FDT without its low-pass filter.

**Corner markers.** Put a small marker on each corner of each plate's top surface and leave them there.

- The merge finds the markers by shape: four markers that stay still (95 % of their movement within 3 mm) and form a rectangle the size of an F1-3D (350 by 600 mm, sides within 40 mm, so markers set in a little from the corners are fine).
- If the markers sit higher than the top surface, give the height of their centres with `--marker-height` (mm). On a floor-level plate, this moves the plate down by that much.
- When other still markers form a similar rectangle, name the four with `--corners 1=FP1_A,FP1_B,FP1_C,FP1_D` (any order, one option per plate).
- The merge finds the lab's up direction from the plates themselves (the other markers lie above them); `--up z` sets it.

**Rod taps.** Corner markers show where a plate lies but not which way round it lies: a rectangle looks the same turned by 180°. A rod with a marker at its tip settles that.

1. Name the tip marker with `rod`, `tap`, `wand`, `stick` or `pointer` in it, or `tip` alone, or give it with `--tap-marker`.
2. Tap each plate firmly 3 to 5 times near different corners, a second or more apart, holding each tap for about half a second.

The number of taps decides what they can do:

- 2 taps on a plate decide which way round it lies;
- 3 taps seen by both systems line up the clocks without a cable (25.3);
- 4 or more taps spread over 20 s or longer also measure the drift between the clocks;
- every tap checks the placement: the centre of pressure should lie under the rod tip.

To also test the horizontal force signs, add a second marker near the rod's top (`--rod-top-marker`, or a name with `top`, `upper`, `head`, `end` or `back`). Then push the rod into the plate at a slant: the horizontal force must point along the rod (25.4).

**Save the setup.** The first take with taps in a new lab layout gives the plates' positions and which way round they lie. Save them with `--save-setup lab.json`, and pass `--setup lab.json` for later takes. Those takes then need no taps, and the corner markers, when present, still place each plate in its take:

- A plate more than 5 mm from where the setup has it gets a warning.
- Without taps, markers more than 50 mm from the setup's plate are not taken as that plate. The plate is then placed from the setup, with a warning that it may have moved.
- A plate whose corner markers lie turned by more than 10° against the setup is refused, unless the take's taps show which way round it lies.
- A take without corner markers is placed from the setup alone, which the report notes.

**Timing.** Record the FDT with its low-pass filter off for timing work (`set_rate(rate, 0)`), because a filter delays slow force changes against the markers (25.3). Start the FDT recording before the camera's and stop it after, so the FDT recording covers the whole camera take.

## 25.3 Line up the clocks

The camera system and the FDT run on different clocks. The merge maps FDT time onto camera time as

```text
t_camera = t_fdt + offset + drift * (t_fdt - t_ref)
```

Camera time is 0 at the first frame of the capture (a file cropped to start at frame 40 starts at 40 / rate). Drift is the rate at which the two clocks run apart, in parts per million (ppm), and `t_ref` is the reference time of the fit (`reference_s` in the report).

`--align auto` (the default) uses the first of these methods that the take supports, in this order:

| Method | `--align` | What it needs | What it gives |
|---|---|---|---|
| Hand offset | `offset` | `--fdt-start-ms MS`: the FDT's first sample this many ms after the camera's first frame | offset only, unchecked unless the take has taps |
| SYNC IN edges | `edges` | the camera system's sync or frame output wired to the FDT's SYNC IN (its sync input), recorded as `sync_in_rise` events (`--edge` for another event) | one edge: offset; one edge per camera frame: offset and drift |
| Rod taps | `taps` | 3 or more taps seen by both systems (25.2) | offset; drift with 4 taps over 20 s or more |
| XINGYING's trigger | `trigger` | a take recorded with `movetrics-fdt nokov-record` ([chapter 24](24-nokov.md), section 24.2), its `.nokov.json` next to the FDT file | offset at take level |

**SYNC IN edges.** A single edge (the moment the sync signal switches) is taken as the camera's frame 0, which is what a "recording" sync output usually means. `--edge-delay-ms` adds the output's delay after frame 0, if you measured it. With 10 or more edges at the camera's frame interval (within 2 %), each edge is a frame and the drift is fitted. Edges need FDT firmware with the sync modes ([chapter 22](22-lsl-and-sync.md)).

**Rod taps.** The FDT sees a tap where the force starts to rise (the first sample above the noise of the quiet signal before it, interpolated). The camera sees it where the tip, coming down, reaches its resting height (a line through the last frames of the approach). The merge searches all pairings of force taps and marker taps for the offset that matches most of them within 30 ms, and breaks ties by where the taps land on the plate. Each pair then gives one estimate of the offset, and their spread gives the residual.

**XINGYING's trigger.** `nokov-record` maps the arrival of XINGYING's CaptureStart message onto the FDT clock. That message leaves XINGYING over the network, so its network delay is in the offset. When a take has both the trigger and taps or edges, the report measures that delay in the take, and `--save-setup` keeps it; later takes aligned by the trigger alone are then corrected by it. How much the delay varies between takes on your network is not yet measured, so align by taps or edges when milliseconds matter.

**Cross-checks.** When a take has taps and another method was used, the taps check that method, and the report says how far apart the two are.

**What the uncertainty covers.** The report gives the residual (the rms, or root mean square, of the pairs around the fit) and a 95 % statistical uncertainty of the offset (2 σ / √n) and, when fitted, of the drift. Both describe the scatter in this take only. They do not include:

- the FDT's low-pass filter: at 50 Hz it delays slow force changes by about 4.5 to 5.4 ms (computed, [chapter 23](23-analog-outputs.md)), so record with the low-pass off;
- the camera system's own latency between exposure and frame time, and the delay of its sync output (unless given);
- an unfitted drift: without a fitted drift, the report says what a drift of 66 ppm would cost at the take's far end, as a note below 1 ms and a warning above. 66 ppm is the difference measured between an FDT's clock and a phone's; your camera system's clock will differ, and 4 or more taps over 20 s measure it.

## 25.4 The plate's frame

The FDT reports for each plate the forces `fx fy fz` (N) and moments `mx my mz` (N·m) with Movetrics Studio's signs ([chapter 19](19-vocabulary-and-units.md)), the moments about a point 30 mm below the plate's top surface, and the centre of pressure

```text
cop_x = (-my - 0.030 * fx) / fz        cop_y = (-mx + 0.030 * fy) / fz
```

in metres from the plate's centre. To put the plate into a lab, the merge needs the plate's axes, and it takes them from this formula. The formula is the one for a right-handed frame whose z axis points **down** into the plate, with the moment reference on its z axis 30 mm deep, after Studio's sign map has reversed the signs of `fy` and `mx`. The merge therefore takes the CoP's x and y as that frame's x and y (so x × y points down), and the `fy` of the shared vocabulary (chapter 19) as the force along −y.

**Check the horizontal force directions with one slanted push in your lab.** The corner markers place the CoP and the vertical force, and the rod taps check them in every take. The directions of `fx` and `fy` in the lab follow from the CoP formula and Studio's sign map; the push to the side and to the front agree with the firmware and with real recordings (measured, [chapter 19](19-vocabulary-and-units.md), section 2), but not yet with a camera. To test them, push a two-marker rod (section 25.2) into the plate at a slant. The report's `shear_check` gives the median angle between the horizontal force and the rod over the pushes. It warns above 45° and refuses the file above 120° over two or more pushes, which is the sign of a reversed axis. If your analysis depends on the horizontal forces (braking and propulsion, joint moments), include such pushes in the take that saves your setup.

The x axis runs along the plate's 350 mm side and y along the 600 mm side.

## 25.5 How the plates are written

Camera systems write their force plates in one convention, and the merge follows it. In C3D, a TYPE 2 force platform has six channels (three forces, three moments). Of 31 TYPE-2 plates in 12 files from other makers' systems, all have corners numbered so that the plate's local z axis points down into the plate. On 23 of the 24 plates that carry load, the force a C3D reader computes from their channels points up: the channels carry the ground's reaction on the subject, in the plate's z-down frame.

For each FDT plate, the merge appends:

- six analog channels `Movetrics.Fx1 Fy1 Fz1 Mx1 My1 Mz1` (the number is the FDT's plate), forces in N, moments in N × the file's point unit (`Nmm` in a mm file, `Nm` in a metre file), about the centre of the top surface;
- one `FORCE_PLATFORM` of TYPE 2 with those channels, `CORNERS` from the placement in the file's point unit, `ORIGIN` 0 0 0 (the moments are already about the centre of the top surface), and an identity `CAL_MATRIX`.

The merge computes the channel values from the FDT's channels:

```text
Fx = -fx    Fy = fy    Fz = -fz
Mx = (mx - 0.030 * fy) * k    My = -(my + 0.030 * fx) * k    Mz = -mz * k
```

Here k = 1000 for a mm file (N·m to N·mm) and 1 for a metre file. Corners are numbered as C3D readers expect: corner 1 at +x +y, 2 at −x +y, 3 at −x −y, 4 at +x −y in the plate's frame.

**Rate.** C3D stores analog data at a whole number of samples per camera frame.

- When the camera file has analog channels, the FDT channels join them at their rate. Otherwise the rate is the smallest multiple of the camera rate at or above the FDT's (`--analog-rate` sets it).
- The FDT signal is resampled onto that clock through the time mapping of section 25.3 with a band-limited kernel (Lanczos, 6 lobes). A sine up to 150 Hz at 1,000 or 2,000 samples/s comes through within 0.25 % of its amplitude, and within 0.4 % at 200 Hz (computed).
- When the new rate is lower, the kernel also filters out what the new rate cannot hold, so nothing folds back.
- Camera frames that the FDT recording does not cover get zero forces and a warning.
- Missing samples in the FDT recording (gaps) refuse the file, unless `--fill-gaps` bridges them with straight lines, which the report lists.

**What stays as it was.** The camera file's markers, its header's first frame, its analog channels and its own force plates keep their values and numbers; the FDT plates are added after them. Files with more than 255 analog channels continue their parameters in `LABELS2`, `UNITS2` and so on, as Vicon writes them. Where the plates of a camera file name channels that the file does not have, the merge first adds empty channels, so that the FDT channels are not read as theirs; the report lists that as a repair.

**Read back.** After writing, the merge reads the file again with ezc3d. It checks that the markers and the camera's analog channels are unchanged, and that the force and centre of pressure that ezc3d reads for the FDT plates match what was meant (within 0.1 N and, where Fz is above 50 N, 0.1 mm). A difference beyond these limits refuses the file.

**In the file.** A `MOVETRICS_MERGE` parameter group records:

- `FORMAT` (`movetrics-merge/1`), `SDK_VERSION` and `VERDICT`;
- `FDT_PLATES`, the C3D plate number of each FDT plate;
- `TIME_METHOD`, `OFFSET_S`, `DRIFT_PPM`, `DRIFT_FITTED`, `TIME_RESIDUAL_MS` and `TIME_UNCERTAINTY_MS`;
- `COP_TIP_RMS_MM`, `TAPS`, `ORIENTATION` and `PLACEMENT`;
- the SHA-256 of both input files (`CAMERA_SHA256`, `FDT_SHA256`);
- a `NOTE` that the values are measured in this take.

## 25.6 The report and the verdict

The report (`movetrics-merge-report/1`, JSON) holds the inputs (frames, rates, markers, file hashes), the time fit with its pairs, each plate's placement and taps, the checks, and the lists `errors`, `warnings`, `repairs` and `notes`. Its verdict is one of:

- `PASS`: no errors, warnings or repairs;
- `PASS_WITH_WARNINGS`: written, with warnings or repairs to read;
- `REJECTED`: at least one error. Nothing is written unless you pass `--force`, and the report keeps the verdict `REJECTED` either way.

| Check | Warning | Error |
|---|---|---|
| CoP against the rod tip, rms per plate | above 10 mm | above 25 mm |
| Plate against its saved setup | more than 5 mm away; markers beyond 50 mm left unmatched | turned by more than 10° without taps; setup axes that are no plate frame in this lab |
| Which way round a plate lies | | not shown by taps or setup |
| Slanted push against the force, median angle | above 45° | above 120° over 2 or more pushes |
| FDT coverage of the camera take | frames without FDT data | |
| `FORCE_PLATFORM:ZERO` frames of the camera file | load on an FDT plate there (readers that follow the C3D format zero every plate over those frames) | |
| Gaps in the FDT recording | bridged with `--fill-gaps` | not bridged |
| Read-back of the written file | | any difference beyond 25.5's limits |
| Clocks | hand offset unchecked; one SYNC IN edge; trigger only | no method available |

Taps decide which way round a plate lies when there are 2 or more, the better way puts the CoP within 25 mm of the tip (rms), and the other way is at least twice as far and 20 mm further.

## 25.7 Python

```python
from movetrics_fdt.mocap import merge_c3d, MergeError

try:
    report = merge_c3d("jump01.c3d", "jump01-fdt.c3d", "jump01-movetrics.c3d", setup="lab.json")
except MergeError as error:
    report = error.report          # verdict REJECTED, reasons in report.errors
print(report.verdict, report.time["method"], report.time["uncertainty_ms"])
```

`merge_c3d(camera, fdt, out=None, ...)` takes paths or objects. `camera` is a path or a `CameraTake` (from `read_camera_c3d`). `fdt` is a path, a `Recording` or an `FdtTake` (from `read_fdt_recording`). With `out=None`, it checks and writes nothing.

The keyword arguments match the command's options: `setup`, `corners` (`{1: ["A", "B", "C", "D"]}`), `marker_height_mm`, `lab_up`, `align`, `fdt_start_ms`, `edge_event`, `edge_delay_ms`, `tap_marker`, `rod_top_marker`, `analog_rate_hz`, `plate_size_mm`, `fill_gaps`, `save_setup`, `report_path`, `force`.

It returns a `MergeReport` (`verdict`, `time`, `plates`, `checks`, `errors`, `warnings`, `repairs`, `notes`, `to_json()`, `text()`).

The individual steps of the merge are public too: `find_plate_rectangles(camera)`, `detect_force_taps(recording)`, `detect_marker_taps(camera, marker, rectangles, down)`, `PlatePlacement` (`corners_mm()`, `to_lab()`, `turned()`), `load_setup(path)` and `TimeFit` (`to_camera()`, `to_fdt()`).

## 25.8 Plate setup file

A plate setup file records where the plates lie, so that later takes in the same lab can reuse it. `--save-setup` writes it as `movetrics-plate-setup/1` JSON:

- for each FDT plate, its centre and x and y axes in the camera's lab frame (mm), the corner markers' names, where the orientation came from, the CoP-to-tip rms and the number of taps;
- the marker height, the plate size, the trigger delay when one was measured, and the hashes of the take it came from.

A setup is saved only when every plate's orientation came from taps or from an earlier setup. When the merge reads a setup, it must give each plate unit x and y axes at right angles, with x × y pointing down into the plate in the take's lab; otherwise the setup is refused.

## 25.9 What has been tested

- **Synthetic takes** (`python/tests/test_mocap.py`). Cases: a plate turned 0°, 30°, 90°, 180° and 270° at camera rates of 100, 120 and 250 Hz; two plates with swapped numbering; drift of 80 ppm fitted from taps; a single SYNC IN edge and an edge per frame; a setup from one take placing the next, with and without corner markers, and correcting XINGYING's trigger delay; metre files and files cropped to start at frame 40; a camera file with its own analog channels and plate, one with more than 255 analog channels, one whose plates name missing channels; FDT files written by this SDK as C3D and CSV; holes in the FDT recording; slanted pushes with the horizontal force reversed; refusals; the command line. On these takes, the offset comes back within about 0.2 ms and the CoP lies within 0.1 mm of the tip (simulated: the simulation has no filter, no camera latency and no marker noise beyond what it adds).
- **23 camera files from other systems** (Vicon Nexus and Workstation, Qualisys QTM, BTS, Motion Analysis, Codamotion, MotionMonitor and the C3D.org samples). An FDT plate is written into each, and the markers and the file's own analog channels and plates read back unchanged with ezc3d. The files do not ship with the SDK; to run this test on your own files, set `MOVETRICS_VENDOR_C3D` to their folder.
- **A second reader.** The `c3d` Python package reads the FDT plates' analog channels with the same values as ezc3d.
- **Not yet measured:** a real FDT next to a camera system; a merged file opened in Visual3D, OpenSim, Mokka or the camera maker's own software; XINGYING's trigger with XINGYING running; the slanted-push test of 25.4 on a real plate. The report's numbers are measured in each of your takes, and the first merged file of a new setup, opened once in your own analysis software, confirms the placement.
