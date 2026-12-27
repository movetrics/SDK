# 18 Export formats: Studio files, the live stream and the Cloud API

The units, axes, timestamps, filtering and layout of every file and stream that a Movetrics system produces.

This chapter covers three sources of data:

- the live stream from the FDT (Force Data Terminal, the box the force plates connect to), over USB or Bluetooth;
- the files that Movetrics Studio (Studio below), the desktop recorder, writes for each exam (one recording session): `-channels.csv`, `-details.csv`, `-configuration.csv`, `.c3d`, and `-motion.csv` when the exam has motion capture;
- the Movetrics Cloud read API.

For each, it gives the units, axes, origins, timestamps, filtering and sample rate, with one annotated example. To read these files and the API in code, use the Python modules `movetrics_fdt.files` and `movetrics_fdt.cloud`, or the MATLAB package in `matlab/+movetrics`.

Each statement is marked with its source:

| Mark | Meaning |
|---|---|
| **measured** | checked on a real file or capture, which is named |
| **Movetrics** | decided by Movetrics |
| **code** | read from the firmware or from Studio's configuration |
| **format** | taken from Studio's export format description, December 2026, Studio 0.28.4 |
| **inferred** | fitted to data, not confirmed by the plate maker |

Terms used throughout: **CoP** is the centre of pressure, the point on the plate surface where the force acts. **rms** is the root mean square error. **C3D** is a standard binary file format for motion capture data.

## 1. The plates and their axes

- An F1-3D plate is 35 cm by 60 cm (Movetrics, 26 Oct 2026). An F1-3D S plate is 40 cm by 28 cm. Both are 30 mm thick.
- A double-platform system puts two F1-3D plates side by side, with the 35 cm sides along x and touching, and the 60 cm sides along y.
- Plate 1 (`p1`) is at negative x and plate 2 (`p2`) at positive x (inferred: fitted from the 14 Oct export, residual 0.37 mm, and the same order as the C3D corners in Section 4).

**Plate names are FDT ports.** The `pN_` prefix of a column is the port that the plate is on. It is the same number as `platform_id` in `-configuration.csv` (format). For example, two plates on ports 1 and 2 are `p1_` and `p2_`, and an F1-3D S pair on ports 3 and 4 is `p3_` and `p4_`, with its own `comb_` (combined) columns. Where a plate stands follows from the configuration (Section 5.1), not from its number. The readers accept any port: `StudioRecording.plates` lists them in port order, and `StudioRecording.plate_centres_m()` gives each plate's centre in the `comb_` frame.

| Quantity | Unit | Direction | Status |
|---|---|---|---|
| Fx, Fy, Fz | N | Fz is vertical, positive when loaded. Fx runs along the 35 cm side, Fy along the 60 cm side | Movetrics (14 Oct 2026). To find which way +x and +y point relative to the cable connector, push the plate once horizontally ([Add the plates to a camera system's C3D](25-motion-capture.md), section 25.4) |
| Mx, My, Mz | N·m | Moments about a point 30 mm below the centre of the top surface | inferred (fit, 0.28 mm rms) and stated by the C3D ORIGIN z = -30 mm |
| CoP x, y | m | The CoP of one plate is measured from the centre of that plate; the combined CoP from the midpoint between the two plates | measured (14 Oct export) |

### Computing the CoP from a Studio export

The CoP of one plate follows from that plate's own columns:

    x = (-My - d·Fx) / Fz        y = (-Mx + d·Fy) / Fz        d = 0.030 m

- Here d is the 0.030 m depth of the moment reference point below the top surface.
- This reproduces Studio's CoP columns to 0.28 mm rms on both plates of the 14 Oct export. That difference is the 1 mm rounding of those columns (measured).
- The y formula has the opposite sign to the textbook -Mx/Fz because Studio negates Fy and Mx (Section 2.3).
- If you use the moments alone (d = 0), the CoP is 0.3 to 3.4 mm off.
- Studio writes no CoP below |Fz| = 50 N (`CopForceThreshold`, code).

**Combined values** (the `comb_` columns):

- The combined CoP is the Fz-weighted mean of the plate CoPs, after each is moved to its plate centre.
- The `comb_` moments are about the centroid (mean position) of the plate centres (format).
- For the F1-3D pair the plate centres are ∓0.175 m in x (measured on the 14 Oct export, within 2 mm, the rounding).
- For an F1-3D S pair 31 cm apart they are ∓0.155 m (measured on a December 2026 export, 0.4 mm).
- The same CoP formula with d = 0.030 m reproduces the S plates' CoP columns to 0.27-0.36 mm rms (measured).

## 2. The live stream (USB and Bluetooth)

### 2.1 Frame

Each plate sends one 24-byte frame per sample. All values are little-endian (code, [Measurement stream](05-measurement-stream.md) Section 2). A frame holds, in order:

1. the header `BE EF`;
2. the plate address (1 or 2);
3. the code `01`;
4. a uint32 stamp (the time, Section 2.4);
5. six int16 values: Fx, Fy, Fz, Mx, My, Mz;
6. a CRC-16/CCITT-FALSE checksum over bytes 2 to 19;
7. the end marker `04 04`.

The format is shared with Studio and the apps, and it changes only with Movetrics' approval.

Annotated example (stream vector `stream-derived-decode-fdt-index-19056`):

    be ef | 01 | 01 | 85 0d 03 00 | de ff | 00 00 | 05 00 | ff ff | 00 00 | 02 00 | b7 d3 | 04 04
    head  | plate 1 | START | stamp 200,069 = 20.0069 s | Fx -34 | Fy 0 | Fz 5 | Mx -1 | My 0 | Mz 2 | CRC | end

### 2.2 Values

- The integers are whole newtons and whole newton-metres (Movetrics, 14 Oct 2026; the firmware source names no unit). The resolution is therefore 1 N and 1 N·m.
- At Fz = 700 N, a moment step of 1 N·m moves the CoP by 1.4 mm. For a finer CoP, compute it from an export that has decimals (the Studio `comb_` columns), or average over several samples.
- Values beyond ±32,767 wrap around instead of clipping (code, [Measurement stream](05-measurement-stream.md) Section 3.2). Firmware 1.2.8.24 and later clips them at the int16 limit instead ([Measurement stream](05-measurement-stream.md) Section 13).
- The firmware has already removed the tare offset (the zero reading), which it takes at power-up or on SET_TARE (code).

### 2.3 Signs: stream versus Studio files

Studio maps the stream to its files with `QuadrantTransform = 4,3,2,1`, which negates Fy and Mx (code: Studio `config.ini`). So for the same load:

- `Fy_file = -Fy_stream` and `Mx_file = -Mx_stream`;
- in stream values, the plate CoP is `x = (-My - d·Fx)/Fz`, `y = (Mx - d·Fy)/Fz`.

Status: from Studio's configuration, not yet confirmed by recording one known off-centre load both ways.

### 2.4 Timestamps

- The stamp counts 0.1 ms ticks of the FDT's timer (10 kHz) from START. It restarts at 0 on every START (code).
- The first frame of each plate after START is a placeholder with stamp 0 and carries no measurement. Drop it (code, [Measurement stream](05-measurement-stream.md) Section 6).
- Both plates share the clock. On 1.2.8.x, when the pads (the sensor boards inside the plates) deliver queued samples, the FDT paces and stamps the frames of both plates on one time grid. Equal stamps then mean the same sample instant (code, [Measurement stream](05-measurement-stream.md) Sections 4.2 and 5.2).
- The stamp wraps after 2^32 ticks, about 4.97 days.

### 2.5 Rate and filter

| Setting | Default after power-up or reset | Range | How to change |
|---|---|---|---|
| Frames per second per plate | 1,000 from firmware 1.2.8.8, 500 before | 50 to 2,000 | SET_FILTER 0x1C (Python `FdtClient.set_rate`, MATLAB `Fdt.setRate`), Movetrics firmware 1.2.8.0+ |
| Digital low-pass | 2nd-order Butterworth, 50 Hz | 1 to 255 Hz below half the rate, or 0 = off (raw) | same command |
| Analog input filter on the plate electronics | about 80 Hz, RC (resistor-capacitor) | fixed in hardware | not possible |

- Send SET_FILTER after every connect, with the stream stopped, and wait 100 ms before START. The setting is held in RAM (code and lab practice). Your program then does not depend on the default.
- 2,000 frames per second per plate over USB loses no frames on 1.2.8.1 and later (measured on a real FDT, 10 Oct 2026).
- Because of the 80 Hz analog filter, content above about 80 Hz is attenuated whatever the digital setting (code and a hardware note; a measured frequency response is not yet published).
- The plate's own mechanical resonance was measured at about 60 Hz (Movetrics, 26 Oct 2026; method to be confirmed). Impact peaks above that are partly the plate ringing.

## 3. Studio `-channels.csv`

This file holds the samples of one exam, one row per sample instant. Annotated first rows of the 14 Oct 2026 export (measured):

    Timestamp,p1_ForceX,p1_ForceY,p1_ForceZ,p1_MomentX,p1_MomentY,p1_MomentZ,p2_ForceX,...,comb_MomentZ,p1_COPx,p1_COPy,p2_COPx,p2_COPy,comb_COPx,comb_COPy
    0,-48.00,6.00,404.00,-20.00,18.00,-2.00,1.00,3.00,583.00,23.00,14.00,0.00,-47.00,9.00,987.00,3.00,0.67,-2.52,-0.041,0.050,-0.024,-0.039,0.001,-0.003

- `Timestamp`: FDT ticks of 0.1 ms from the start of the recording. The step is 10 ticks (1,000 rows/s) in the 14 Oct export and 20 ticks (500 rows/s) in the 10 Oct export (measured). Whether Studio passes the FDT stamp through or re-times the rows is not confirmed.
- **Gaps are real.** A gap is a stretch with missing samples. The 14 Oct export has one step of 410 ticks, a 41 ms hole at 5.28 s (measured). Use the Timestamp column as time, never the row number. The readers report gaps (`StudioRecording.gaps`, MATLAB `rec.gaps`).
- `pN_*` (`p1_*`, `p2_*`, or `p3_*`, `p4_*` for plates on ports 3 and 4): the values of one plate, in N and N·m, with Studio's signs (Section 2.3). In the October 2026 exports they are whole numbers written with two decimals. A June 2026 export carries fractions such as 336.61875 (measured), so the Studio version matters.
- `comb_*`: all plates combined. Forces are the sums (987 = 404 + 583). Moments are about the centroid of the plate centres (the midpoint for a pair) and carry decimals (measured). `comb_MomentZ` counts the lever of ForceY the other way round than the SDK's `comb_mz`; [Vocabulary](19-vocabulary-and-units.md) section 3 has the line that turns one into the other.
- `*_COPx`, `*_COPy`: the CoP in m with three decimals (1 mm), on the top surface (corrected for the 30 mm depth). The cell is empty at or below the `COP threshold (N)` in `-details.csv`, 50 N by default (measured; Section 1). Exports from before October 2026 have no CoP columns (June 2026 files, measured): compute the CoP with the formula in Section 1.
- Filtering: whatever the FDT applied (Section 2.5). With its default `CutoffFreq = 0`, Studio sends no filter setting (code), so Studio files carry the FDT's 50 Hz low-pass unless something else set it.

## 4. Studio `.c3d`

The 14 Oct 2026 C3D file of the same exam, read with ezc3d, a C3D library (measured):

| Parameter | Value |
|---|---|
| `ANALOG:RATE` | 1,000 Hz; 10,561 samples |
| `ANALOG:LABELS` / `UNITS` | the 18 force and moment columns of the CSV, same names, `N` and `Nm`; no CoP channels |
| `ANALOG:SCALE` / `OFFSET` | 1 / 0: values are stored in N and N·m |
| `FORCE_PLATFORM:TYPE` | 2 and 2 (six channels per plate) |
| `FORCE_PLATFORM:CORNERS` | mm. Plate 1: x 0 to 350, y 0 to 600; plate 2: x 350 to 700, y 0 to 600; z 0 |
| `FORCE_PLATFORM:ORIGIN` | (0, 0, -30) mm for both plates: the moment reference 30 mm below the top |
| `POINT:RATE` | 1,000 Hz; no markers |

**The C3D file hides gaps.**

- It has the same 10,561 samples as the CSV but places them on a uniform 1 ms grid. After the 41 ms hole, every C3D time is 41 ms earlier than the FDT clock, and the file ends at 10.560 s where the CSV ends at 10.600 s (measured).
- Align C3D data with other devices only before a gap, or use the CSV.

**The C3D coordinates differ from the CSV coordinates.** The C3D lab frame has its origin at a corner of plate 1. The CSV CoP columns are measured from the plate centres. Convert between them with the `CORNERS` values above.

**Channel names.** The analog channels carry the same names as the CSV columns, so plates on ports 3 and 4 are `p3_*` and `p4_*`. CoP points, where Studio writes them, are named `pN_COP` with the same N (earlier exports: `COP1`, `COP2`) (format).

## 5. Studio `-details.csv`

This file describes the exam. It has two columns, `Field,Value`. **It holds personal data about the subject.** Fields seen (measured):

- Exam: Exam ID, Examinator, Exam Type (for example `CMJ Analysis`, `Free Run`), Exam Date, Start Time, End Time, Duration (seconds), Recording duration (seconds)
- Subject: Subject First Name, Subject Last Name, Subject Height (mm), Subject Weight (g), Subject Date of Birth, Subject Sex
- Project and configuration: Project Name, Project Description, Configuration Name (`Double Platform`), Configuration Description, Notes

`Duration` is the exam window. `Recording duration` matches the last Timestamp (10.600 s, measured).

Studio 0.28.4 renames two fields and adds three (format):

| Field | Meaning | Before 0.28.4 |
|---|---|---|
| `Session length (seconds)` | End time minus start time on the computer's clock | `Duration (seconds)` |
| `Recorded data length (seconds)` | Last Timestamp minus first Timestamp | `Recording duration (seconds)` |
| `Sample rate (Hz)` | Nominal rate, from the median Timestamp step | not written |
| `Timestamp unit` | `100 us device ticks` | not written |
| `COP threshold (N)` | CoP is empty at or below this Fz | not written |

`Subject Date of Birth` is `yyyy-MM-dd`, empty when unknown. Use the Timestamp column for time with either version. `StudioRecording.recorded_length_s` reads whichever of the two length fields the file has.

### 5.1 Studio `-configuration.csv`

This file holds the plate layout of the exam. Its `[Platforms]` section has one row per plate (format):

    [Platforms]
    platform_id,x_position,y_position,orientation,model,thickness,is_real_address
    3,28,0,E,single,30,1
    4,59,0,E,single,30,1

- `platform_id`: the FDT port, the N of the `pN_` columns. A Combi platform uses two ports (n and n+1) and has one row (n).
- `x_position`, `y_position`: cm, the position on the floor of the plate's marked corner, which depends on the orientation.
- `orientation`: N, E, S or W.
- `model`: `double` (F1-3D, 35 x 60 cm, the long side along y at N and S) or `single` (F1-3D S, 40 x 28 cm, the long side along x at N and S). E and W turn a plate by 90 degrees.
- `thickness`: mm, the depth d of the CoP formula in Section 1.

**Where a plate lies.** The position is that of the plate's marked corner, at own −x and −y. At N the plate's own x points to the right and its y to the back, so it lies to the right and to the back of that corner. At E it is turned by 90 degrees: own x points to the back, own y to the left (both measured on real exams). S and W follow the same rule (inferred). The second plate of a Combi lies behind the first along own y. The `comb_` frame has its origin in the middle of all plate centres. For example, 28 and 59 cm give ∓0.155 m for an F1-3D S pair at E, and 0 and 35 cm give ∓0.175 m for an F1-3D pair at N, within 0.4 mm of a fit of Studio's own `comb_` columns (measured).

**The `pN_` columns stay in the plate's own axes** whatever the orientation, and Studio's `comb_` columns add them as they are. For plates at E, S or W, front to back and side to side are therefore mixed in Studio's `comb_` columns. `write_csv` turns each plate back first.

The readers do this (`read_studio_configuration`, `studio_plate_poses`, `StudioRecording.plate_centres_m()`), and `Recording.from_studio` turns it into C3D corners. When the configuration does not place every plate, or names a model the SDK does not know, there is no layout, and the C3D and OpenSim writers ask for `recording.layout`. An exam without a configuration file is taken as an F1-3D pair on ports 1 and 2.

### 5.2 Studio `-motion.csv`

Studio writes this file only when the exam has motion capture, with the same file prefix (format). The SDK does not read it yet. To put camera data and plate data in one file, use `merge-c3d` ([Add the plates to a camera system's C3D](25-motion-capture.md)).

## 6. Movetrics Cloud read API v1

Base URL: `https://beta.movetrics.com/api/v1` (beta).

**Authentication**

1. Create an access token in the Cloud under Account > Access tokens.
2. Send it as `Authorization: Bearer mvt_…`. In Excel's From Web, choose Basic sign-in and enter any user name, with the token as the password.

A token is read-only and reads one workspace, with the current role of the member who owns it. Removing that member ends the token. Athletes appear as codes unless the token was created with names on (code).

**Token protection in the SDK** (from SDK 0.3.4):

- Python `CloudClient` and MATLAB `movetrics.Cloud` refuse a base URL that is not https. The exceptions are `http://localhost`, `127.0.0.1` and `[::1]`, for a local mock server.
- Python `CloudClient` also refuses a redirect to another scheme, host or port instead of following it, so the bearer token is never sent outside the base URL's origin.
- Keep the token in the environment variable `MOVETRICS_TOKEN`, not in a script or a startup file.

**Endpoints**

| Endpoint | Returns |
|---|---|
| `GET /me` | workspace, role, whether names are shown, token expiry |
| `GET /athletes` | athletes (codes, names if allowed) |
| `GET /recordings?since=&until=&athlete_id=&cursor=&limit=` | recordings newest first, each with the movement, key result and every engine result; follow `next_cursor` |
| `GET /recordings/{id}` | one recording, its channel list (`id`, `quantity`, `unit`, `component`) and sample count |
| `GET /recordings/{id}/samples?start=&stop=&channel=&format=json|csv` | stored samples, unfiltered, at most 100,000 per page; JSON gives `next_start`, CSV the header `X-Movetrics-Next-Start` |
| `GET /recordings/{id}/samples.parquet` | the stored signal file, byte for byte |
| `GET /results?metric_id=&since=&format=json|csv` | one row per result: recording_id, recorded_at, athlete_code, movement, metric_id, label, value, unit, method, method_version, engine_version, origin |

**What the data holds**

- Samples are the recording as uploaded, after unit mapping and before any analysis filter. A Studio upload keeps Studio's columns and signs. Channel ids look like `channel-4-p1_ForceZ` for CSV, and `c3d-analog-3-p1_ForceZ` and `c3d-platform-1-center_of_pressure-x` for C3D.
- Time is in seconds (`time_s`).
- Results use SI units (m, s, N, W) and name the method and version that computed them.
- `origin` says where a result comes from. `movetrics_engine` is computed by the Cloud from the recording. `movetrics_capture` was measured at the plates by a guided test of Movetrics Capture, in the browser; its `metric_id` starts with `capture.` and its `engine_version` is `null`. A recording can hold both. Where the engine does not compute that test, the `movetrics_capture` rows are the result, and the engine's rows describe the recording as a whole. Filter on `origin` before you average or compare (code).
- The contract is additive within v1: fields may be added, never renamed or removed (code).

The files that the Cloud derives for download have their own specification, the Cloud's normalized export spec, which this chapter does not cover.

## 7. Movetrics Android app "Data as CSV"

From the app build of 29 Oct 2026 on, "Data as CSV" on a recording writes a wide table (one row per instant, one column per plate and quantity). It has the same layout as the SDK's CSV writer ([Writing files](21-writing-files.md)) and the same names as the [shared vocabulary](19-vocabulary-and-units.md) (code). Builds before that wrote the raw integers from the stream frame, with empty SI columns, in a file named `-fz-uncalibrated` (code). Read those values as Section 2.2 says.

    t,p1_fx,p1_fy,p1_fz,p1_mx,p1_my,p1_mz,p1_cop_x,p1_cop_y,p2_fx,...,p2_cop_y,comb_fx,...,comb_cop_y

- File name: `<recording>-newtons-fw<firmware>.csv`, for example `-newtons-fw1.2.8.24.csv`. The firmware is the FDT's GET_FW_VERSION, kept with the recording. A recording made before the app kept it gets `<recording>-newtons.csv` (code).
- `t`: seconds, the FDT stamp / 10,000. A recording can have several parts, each with a new START, so the stamp restarts. The app continues each later part from the phone's clock, so `t` never runs backwards (code).
- `p1_*`, `p2_*`: N, N·m and m in the plate frame, with Studio's signs (`fy` and `mx` negated against the stream, Section 2.3). The CoP uses the 30 mm sensor depth and is empty below 50 N (code).
- `comb_*`: both plates in the pair frame (origin midway between the two plate centres), by the same rule as the SDK's `combine` (code). Files with vocabulary `1.0.0-draft` hold the earlier `comb_mz`; [Vocabulary](19-vocabulary-and-units.md) section 3 has the line that corrects it.
- A plate with no frame at an instant leaves its cells empty, and `comb_` is empty at that instant too. A hole shows as a jump in `t` and is never filled (code).
- The app applies no bodyweight gain and no filter: the values are the FDT's whole newtons, as in Studio and the SDK (code).

The app's support bundle and its Cloud upload still carry the raw integers from the stream. The Cloud handles those as described in Section 6.

## Sources

The sources were checked on 28 Oct 2026, except where a date says otherwise:

- Studio export of 10 Oct 2026 (Free Run, 7,761 rows);
- Studio export of 14 Oct 2026 (CMJ Analysis, double platform, 10,561 rows, CSV and C3D of the same exam);
- FDT firmware 1.2.8.2;
- Studio's `config.ini`;
- the API and file-handling code in the Movetrics Cloud source (private): `services/api/app/api_v1.py`, `profiles/movetrics-studio/1.0.0.json` and `python/movetrics-ingestion/movetrics_ingestion/fdt_geometry.py`;
- the Android app's CSV export code, checked on 1 Nov 2026 (Section 7).

