# 18 Export formats: Studio files, the live stream and the Cloud API

This document says what is in each file or stream a customer gets from a Movetrics system: units, axes, origins, timestamps, filtering and sample rate, with one annotated example each. It covers the live FDT stream (USB or Bluetooth), the files Movetrics Studio writes per exam (`-channels.csv`, `-details.csv`, `-configuration.csv`, `.c3d`, and `-motion.csv` when the exam has motion capture), and the Movetrics Cloud read API. Each statement is marked **measured** (checked on a real file or capture, named), **owner** (decided by Movetrics), **code** (read from firmware or Studio configuration), **format** (Studio's export format description, December 2026, Studio 0.28.4) or **inferred** (fitted, not confirmed by the plate maker). Readers: Python `movetrics_fdt.files` and `movetrics_fdt.cloud`, MATLAB `matlab/+movetrics`.

Sources checked on 28 Oct 2026: Studio exports of 10 Oct 2026 (Free Run, 7,761 rows) and 14 Oct 2026 (CMJ Analysis, double platform, 10,561 rows, CSV and C3D of the same exam); discovery firmware 1.2.8.2; Studio's `config.ini`; `the Movetrics Cloud source (private)` `services/api/app/api_v1.py`, `profiles/movetrics-studio/1.0.0.json` and `python/movetrics-ingestion/movetrics_ingestion/fdt_geometry.py`; on 1 Nov 2026, the Android app's CSV export code (Section 7).

## 1. The plates and their axes

An F1-3D plate is 35 cm by 60 cm (owner, 26 Oct 2026); an F1-3D S plate is 40 cm by 28 cm; both are 30 mm thick. A double-platform system puts two F1-3D plates side by side, the 35 cm sides along x and touching, the 60 cm sides along y. Plate 1 (`p1`) is at negative x, plate 2 (`p2`) at positive x (inferred: fitted from the 14 Oct export, residual 0.37 mm, and the same order as the C3D corners in Section 4).

**Plate names are FDT ports.** The `pN_` prefix of a column is the port the plate is on, the same number as `platform_id` in `-configuration.csv` (format). Two plates on ports 1 and 2 are `p1_` and `p2_`; an F1-3D S pair on ports 3 and 4 is `p3_` and `p4_`, with its own `comb_` columns. Where a plate stands follows from the configuration (Section 5.1), not from its number. The readers accept any port: `StudioRecording.plates` lists them in port order, and `StudioRecording.plate_centres_m()` gives each plate's centre in the `comb_` frame.

| Quantity | Unit | Direction | Status |
|---|---|---|---|
| Fx, Fy, Fz | N | Fz vertical, positive when loaded. Fx along the 35 cm side, Fy along the 60 cm side | owner (14 Oct 2026); which way +x and +y point relative to the cable connector is shown by one horizontal push ([25-motion-capture.md](25-motion-capture.md), section 25.4) |
| Mx, My, Mz | N·m | Moments about a point 30 mm below the centre of the top surface | inferred (fit, 0.28 mm rms) and stated by the C3D ORIGIN z = -30 mm |
| CoP x, y | m | Plate CoP from the centre of that plate; combined CoP from the midpoint between the two plates | measured (14 Oct export) |

The plate CoP follows from its own columns of a Studio export as

    x = (-My - d·Fx) / Fz        y = (-Mx + d·Fy) / Fz        d = 0.030 m

This reproduces Studio's CoP columns to 0.28 mm rms on both plates of the 14 Oct export, which is the 1 mm rounding of those columns (measured). The y formula has the opposite sign to the textbook -Mx/Fz because Studio negates Fy and Mx (Section 2.3). Moments alone (d = 0) are 0.3 to 3.4 mm off. Studio writes no CoP below |Fz| = 50 N (`CopForceThreshold`, code). The combined CoP is the Fz-weighted mean of the plate CoPs moved to the plate centres; the `comb_` moments are about the centroid of the plate centres (format). For the F1-3D pair the centres are ∓0.175 m in x (measured on the 14 Oct export, within 2 mm, the rounding); for an F1-3D S pair 31 cm apart they are ∓0.155 m (measured on a December 2026 export, 0.4 mm). The same formula with d = 0.030 m reproduces the S plates' CoP columns to 0.27-0.36 mm rms (measured).

## 2. The live stream (USB and Bluetooth)

### 2.1 Frame

Each plate sends one 24-byte frame per sample: `BE EF`, plate address (1 or 2), `01`, a uint32 stamp, six int16 values Fx Fy Fz Mx My Mz, a CRC-16/CCITT-FALSE over bytes 2 to 19, `04 04`; all little-endian (code, [05-measurement-stream.md](05-measurement-stream.md) Section 2). The format is shared with Studio and the apps and does not change without Movetrics.

Annotated example (stream vector `stream-derived-decode-fdt-index-19056`):

    be ef | 01 | 01 | 85 0d 03 00 | de ff | 00 00 | 05 00 | ff ff | 00 00 | 02 00 | b7 d3 | 04 04
    head  | plate 1 | START | stamp 200,069 = 20.0069 s | Fx -34 | Fy 0 | Fz 5 | Mx -1 | My 0 | Mz 2 | CRC | end

### 2.2 Values

The integers are whole newtons and whole newton-metres (owner, 14 Oct 2026; the firmware source names no unit). Resolution is therefore 1 N and 1 N·m: a moment of 1 N·m at Fz = 700 N is 1.4 mm of CoP, so compute CoP from an export with decimals (Studio comb columns) or average over samples. Values beyond ±32,767 wrap instead of clipping (code, doc 05 Section 3.2). The firmware has already removed the tare offset taken at power-up or by SET_TARE (code).

### 2.3 Signs: stream versus Studio files

Studio maps the stream to its files with `QuadrantTransform = 4,3,2,1`, which negates Fy and Mx. So for the same load: `Fy_file = -Fy_stream` and `Mx_file = -Mx_stream`, and in stream terms the plate CoP is `x = (-My - d·Fx)/Fz`, `y = (Mx - d·Fy)/Fz`. Status: from Studio's configuration, not yet confirmed by recording one known off-centre load both ways.

### 2.4 Timestamps

The stamp counts 0.1 ms ticks of the FDT's timer (10 kHz) from START and restarts at 0 on every START (code). The first frame of each plate after START is a placeholder with stamp 0: drop it (code, doc 05 Section 6). Both plates share the clock. On 1.2.8.x the frames of both plates are paced and stamped on one grid when the pads use queued samples, so equal stamps mean the same sample instant (code, doc 05 Sections 4.2 and 5.2). The stamp wraps after 2^32 ticks, about 4.97 days.

### 2.5 Rate and filter

| Setting | Default after power-up or reset | Range | How to change |
|---|---|---|---|
| Frames per second per plate | 500 | 50 to 2,000 | SET_FILTER 0x1C (Python `FdtClient.set_rate`, MATLAB `Fdt.setRate`), Movetrics firmware 1.2.8.0+ |
| Digital low-pass | 2nd-order Butterworth, 50 Hz | 1 to 255 Hz below half the rate, or 0 = off (raw) | same command |
| Analog input filter on the plate electronics | about 80 Hz, RC | fixed in hardware | — |

2,000 frames per second per plate over USB loses no frames on 1.2.8.1 and later (measured on a real FDT, 10 Oct 2026). The setting lives in RAM: send it after every connect, with the stream stopped, and wait 100 ms before START (code and lab practice). Because of the 80 Hz analog filter, content above about 80 Hz is attenuated whatever the digital setting (code/hardware note; a measured frequency response is not yet written up). The plate's own mechanical resonance was measured at about 60 Hz (26 Oct 2026; method to be confirmed): impact peaks above that are partly plate ringing.

## 3. Studio `-channels.csv`

Annotated first rows of the 14 Oct 2026 export (measured):

    Timestamp,p1_ForceX,p1_ForceY,p1_ForceZ,p1_MomentX,p1_MomentY,p1_MomentZ,p2_ForceX,...,comb_MomentZ,p1_COPx,p1_COPy,p2_COPx,p2_COPy,comb_COPx,comb_COPy
    0,-48.00,6.00,404.00,-20.00,18.00,-2.00,1.00,3.00,583.00,23.00,14.00,0.00,-47.00,9.00,987.00,3.00,0.67,-2.52,-0.041,0.050,-0.024,-0.039,0.001,-0.003

- `Timestamp`: FDT ticks of 0.1 ms from the start of the recording. Steps of 10 ticks (1,000 rows/s) in the 14 Oct export, 20 ticks (500 rows/s) in the 10 Oct export (measured). Whether Studio passes the FDT stamp through or re-times rows is not confirmed.
- **Gaps are real**: the 14 Oct export has one step of 410 ticks, a 41 ms hole at 5.28 s (measured). Use the Timestamp column, never the row number, as time. The readers report gaps (`StudioRecording.gaps`, MATLAB `rec.gaps`).
- `pN_*` (`p1_*`, `p2_*`, or `p3_*`, `p4_*` for plates on ports 3 and 4): per plate, N and N·m, Studio signs (Section 2.3). In the October 2026 exports the values are whole numbers written with two decimals; a June 2026 export carries fractions such as 336.61875 (measured), so the Studio version matters.
- `comb_*`: all plates combined. Forces are the sums (987 = 404 + 583). Moments are about the centroid of the plate centres, the midpoint for a pair, and carry decimals (measured).
- `*_COPx`, `*_COPy`: m, three decimals (1 mm), on the top surface (corrected for the 30 mm depth), empty at or below the `COP threshold (N)` in `-details.csv`, 50 N by default (measured; Section 1). Exports from before October 2026 have no CoP columns (June 2026 files, measured): compute CoP with the formula in Section 1.
- Filtering: whatever the FDT applied (Section 2.5). Studio does not send a filter setting with its default `CutoffFreq = 0` (code), so Studio files carry the FDT's 50 Hz low-pass unless something else set it.

## 4. Studio `.c3d`

The 14 Oct 2026 C3D of the same exam (measured with ezc3d):

| Parameter | Value |
|---|---|
| `ANALOG:RATE` | 1,000 Hz; 10,561 samples |
| `ANALOG:LABELS` / `UNITS` | the 18 force and moment columns of the CSV, same names, `N` and `Nm`; no CoP channels |
| `ANALOG:SCALE` / `OFFSET` | 1 / 0: values are stored in N and N·m |
| `FORCE_PLATFORM:TYPE` | 2 and 2 (six channels per plate) |
| `FORCE_PLATFORM:CORNERS` | mm. Plate 1: x 0 to 350, y 0 to 600; plate 2: x 350 to 700, y 0 to 600; z 0 |
| `FORCE_PLATFORM:ORIGIN` | (0, 0, -30) mm for both plates: the moment reference 30 mm below the top |
| `POINT:RATE` | 1,000 Hz; no markers |

**The C3D hides gaps.** It has the same 10,561 samples as the CSV but places them on a uniform 1 ms grid, so after the 41 ms hole every C3D time is 41 ms earlier than the FDT clock, and the file ends at 10.560 s where the CSV ends at 10.600 s (measured). Align C3D data with other devices only before a gap, or use the CSV. The C3D lab frame (origin at a corner of plate 1) differs from the CSV CoP frame (plate centres): convert with the corners above. The analog channels carry the same names as the CSV columns, so plates on ports 3 and 4 are `p3_*` and `p4_*`; CoP points, where Studio writes them, are named `pN_COP` with the same N (earlier exports: `COP1`, `COP2`) (format).

## 5. Studio `-details.csv`

Two columns, `Field,Value`. Fields seen (measured): Exam ID, Examinator, Exam Type (for example `CMJ Analysis`, `Free Run`), Exam Date, Start Time, End Time, Duration (seconds), Recording duration (seconds), Subject First Name, Subject Last Name, Subject Height (mm), Subject Weight (g), Subject Date of Birth, Subject Sex, Project Name, Project Description, Configuration Name (`Double Platform`), Configuration Description, Notes. It holds personal data. `Duration` is the exam window; `Recording duration` matches the last Timestamp (10.600 s, measured).

Studio 0.28.4 renames two fields and adds three (format):

| Field | Meaning | Before 0.28.4 |
|---|---|---|
| `Session length (seconds)` | End time minus start time on the computer's clock | `Duration (seconds)` |
| `Recorded data length (seconds)` | Last Timestamp minus first Timestamp | `Recording duration (seconds)` |
| `Sample rate (Hz)` | Nominal rate, from the median Timestamp step | not written |
| `Timestamp unit` | `100 us device ticks` | not written |
| `COP threshold (N)` | CoP is empty at or below this Fz | not written |

`Subject Date of Birth` is `yyyy-MM-dd`, empty when unknown. Use the Timestamp column for time either way; `StudioRecording.recorded_length_s` reads whichever of the two length fields the file has.

### 5.1 Studio `-configuration.csv`

The exam's plate layout. Its `[Platforms]` section has one row per plate (format):

    [Platforms]
    platform_id,x_position,y_position,orientation,model,thickness,is_real_address
    3,28,0,E,single,30,1
    4,59,0,E,single,30,1

- `platform_id`: the FDT port, the N of the `pN_` columns. A Combi platform uses two ports (n and n+1) and has one row (n).
- `x_position`, `y_position`: cm, the position of the plate's marked corner on the floor, which depends on the orientation.
- `orientation`: N, E, S or W. `model`: `double` (F1-3D, 35 x 60 cm, the long side along y at N and S) or `single` (F1-3D S, 40 x 28 cm, the long side along x at N and S); E and W turn a plate by 90 degrees.
- `thickness`: mm, the depth d of the CoP formula in Section 1.

When every plate has a row and all share one model and orientation, the corner offsets cancel and the plate centres in the `comb_` frame are the positions about their mean: 28 and 59 cm give ∓0.155 m, matching a fit of Studio's own `comb_` columns within 0.4 mm (measured, F1-3D S pair at E; and ∓0.175 m for an F1-3D pair at N, 0 and 35 cm). The readers do exactly this (`read_studio_configuration`, `StudioRecording.plate_centres_m()`), and `Recording.from_studio` turns side-by-side layouts into C3D corners. With mixed models or orientations, or a Combi platform, they return no centres rather than guess: set `recording.layout` yourself before writing C3D or OpenSim files.

### 5.2 Studio `-motion.csv`

Written only when the exam has motion capture, with the same file prefix (format). The SDK does not read it yet; to put camera data and plates in one file, use `merge-c3d` ([25-motion-capture.md](25-motion-capture.md)).

## 6. Movetrics Cloud read API v1

Base URL `https://beta.movetrics.com/api/v1` (beta). Authentication: an access token from Account > Access tokens, sent as `Authorization: Bearer mvt_…`; Excel's From Web uses Basic sign-in with any user name and the token as password. A token reads one workspace, read only, with its owner's current role; removing the member ends it. Athletes appear as codes unless the token was created with names on (code).

The SDK's Cloud clients protect the token (from SDK 0.3.4): Python `CloudClient` and MATLAB `movetrics.Cloud` refuse a base URL that is not https, except `http://localhost`, `127.0.0.1` or `[::1]` for a local mock server, and Python `CloudClient` refuses a redirect to another scheme, host or port instead of following it, so the bearer token is never sent outside the base URL's origin. Keep the token in the environment (`MOVETRICS_TOKEN`), not in a script or a startup file.

| Endpoint | Returns |
|---|---|
| `GET /me` | workspace, role, whether names are shown, token expiry |
| `GET /athletes` | athletes (codes, names if allowed) |
| `GET /recordings?since=&until=&athlete_id=&cursor=&limit=` | recordings newest first, each with the movement, key result and every engine result; follow `next_cursor` |
| `GET /recordings/{id}` | one recording, its channel list (`id`, `quantity`, `unit`, `component`) and sample count |
| `GET /recordings/{id}/samples?start=&stop=&channel=&format=json|csv` | stored samples, unfiltered, at most 100,000 per page; JSON gives `next_start`, CSV the header `X-Movetrics-Next-Start` |
| `GET /recordings/{id}/samples.parquet` | the stored signal file, byte for byte |
| `GET /results?metric_id=&since=&format=json|csv` | one row per result: recording_id, recorded_at, athlete_code, movement, metric_id, label, value, unit, method, method_version, engine_version, origin |

Samples are the recording as uploaded, after unit mapping and before any analysis filter: a Studio upload keeps Studio's columns and signs (channel ids such as `channel-4-p1_ForceZ` for CSV, `c3d-analog-3-p1_ForceZ` and `c3d-platform-1-center_of_pressure-x` for C3D). Time is in seconds (`time_s`). Results use SI units (m, s, N, W) and name the method and version that computed them. The contract is additive within v1: fields may be added, never renamed or removed (code). The Cloud's own derived downloads are specified in the Cloud's normalized export spec.

## 7. Movetrics Android app "Data as CSV"

From the app's 29 Oct 2026 build line, "Data as CSV" on a recording writes the shared vocabulary's wide table, the same layout as the SDK's CSV writer (doc 21, CSV) and the same names as doc 19 (code). Builds before that wrote wire integers with empty SI columns, in a file named `-fz-uncalibrated` (code); read those values as Section 2.2 says.

    t,p1_fx,p1_fy,p1_fz,p1_mx,p1_my,p1_mz,p1_cop_x,p1_cop_y,p2_fx,...,p2_cop_y,comb_fx,...,comb_cop_y

- File name `<recording>-newtons-fw<firmware>.csv`, for example `-newtons-fw1.2.8.24.csv`, where the firmware is the FDT's GET_FW_VERSION kept with the recording; a recording made before the app kept it gets `<recording>-newtons.csv` (code).
- `t`: seconds, the FDT stamp / 10,000. A recording in several parts (each a new START, so the stamp restarts) continues each later part from the phone's clock, so `t` never runs backwards (code).
- `p1_*`, `p2_*`: N, N·m and m in the plate frame, Studio's signs (`fy` and `mx` negated against the stream, Section 2.3); CoP with the 30 mm sensor depth, empty below 50 N (code).
- `comb_*`: both plates in the pair frame, by the same rule as the SDK's `combine` (code).
- A plate with no frame at an instant leaves its cells empty, and so does `comb_` at that instant; a hole shows as a jump in `t`, never filled (code).
- No bodyweight gain or filter is applied by the app: the values are the FDT's whole newtons, as in Studio and the SDK (code).

The app's support bundle and its Cloud upload still carry the wire values; the Cloud reads those as Section 6 says.

