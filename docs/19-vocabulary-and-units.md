# 19 Vocabulary, units and frames

The names, units, signs and coordinate frames that every Movetrics client, file writer and API uses.

Because they are the same everywhere, a sample read live in Python, decoded in MATLAB, captured in Chrome, recorded on Android or downloaded from the Cloud is the same sample with the same numbers.

- The machine-readable form is the [vocabulary contract](../contracts/vocabulary.v1.json) (`contracts/vocabulary.v1.json`).
- The Python reference implementation is the module `movetrics_fdt.vocabulary`.

Status: version **1.1.0-draft**, the identifier that files carry. Version 1.0.0-draft was published on 28 Oct 2026; 1.1.0-draft of 23 Dec 2026 corrects one column, `comb_mz` (section 3), and changes nothing else. The SDK, the Cloud and the Android app share it. It becomes 1.1.0 when all three agree. A later change bumps the version and keeps 1.x readable.

Each fact is marked measured, code, Movetrics or inferred, as defined in [Export formats](18-export-formats.md).

In this chapter, a **frame** is a coordinate frame (an origin and axis directions), except where it says stream frame. The **FDT** (Force Data Terminal) is the box the force plates connect to. The **host** is the computer or phone that talks to the FDT.

## 1. Names and units

| Name | Unit | Meaning |
|---|---|---|
| `t` | s | Time from the FDT clock: stamp / 10,000. Live: time since START (the stamp restarts at 0 on every START). In files: time since the first row. Never the host's receive time, never the row number. |
| `stamp` | tick (0.1 ms) | The stamp as sent by the FDT, unwrapped past 2^32 (the uint32 wraps after about 4.97 days). |
| `plate` | | 1 or 2, the FDT's plate address (1 to 4 on firmware with four plates). When two FDTs are merged, plates 3 and 4 are plates 1 and 2 of the second FDT. |
| `fx` `fy` `fz` | N | Force, in the plate frame. `fz` is vertical, positive when loaded. |
| `mx` `my` `mz` | N·m | Moment about the plate's moment reference, 30 mm below the centre of the top surface (measured, section 3). |
| `cop_x` `cop_y` | m | Centre of pressure (CoP, the point on the surface where the force acts), from the plate centre, in the plate frame. Empty (`null`, `NaN` in arrays) below 50 N. |
| `raw` | N, N·m | The six int16 integers of the stream frame, in their order and with their signs as sent (forceX, forceY, forceZ, momentX, momentY, momentZ). Whole newtons and newton-metres (Movetrics, 14 Oct 2026). |
| `events` | | Things that happen at an instant: sync edges (a change of level on the sync input or output), trigger start and saturation (from the FDT), gaps and notes (from the host). Section 4. |
| `gaps` | | Holes in the stream: `plate`, `start_t`, `end_t`, `missing`. Section 5. |
| `t_host` | s | Optional: the host clock when a frame was read. Use it only for diagnostics and for mapping clocks (LSL, Lab Streaming Layer). |

**Wide tables** (CSV, spreadsheets, MATLAB tables) have one row per instant, and each column name starts with a plate prefix:

`t, p1_fx, …, p1_cop_y, p2_fx, …, comb_fx, …, comb_cop_y`

- `comb_` is the two plates together in the pair frame (Section 2). The word comes from Movetrics Studio and is kept so that Studio users find it.
- Units are never in the column name. They are fixed here and repeated in the file's metadata.

## 2. Frames

- **Plate frame**: the origin is at the centre of the plate's top surface. x runs along the 35 cm side, y along the 60 cm side, z is vertical. The signs are those of Movetrics Studio's `-channels.csv`. For a plate at Studio's orientation N, x points to the right and y to the back of a person who faces the front, and `cop_x`, `cop_y` count that way. `fx` is the push to the right, and `fy` the push **to the front**, against y, because Studio turns its sign (measured on real recordings and from the firmware, 23 Dec 2026). A plate that lies turned keeps its own axes. A merge with camera data checks it with a slanted rod push ([Add the plates to a camera system's C3D](25-motion-capture.md), section 25.4).
- **Pair frame**: the origin is midway between the two plate centres, with the same axes. The plate 1 centre is at x = −0.175 m and the plate 2 centre at x = +0.175 m (inferred, fitted on the 14 Oct 2026 export, residual 0.37 mm). The `comb_` quantities live here.
- **Lab frame**: right-handed, X to the right, Y to the front, Z up. The origin and the placement of the plates come from a layout file. The Movetrics Cloud lab setup and the SDK writers share one format ([Writing files](21-writing-files.md)). The default is an F1-3D pair side by side, with the origin at the left rear corner of plate 1.

### Stream to plate frame

The integers in the stream frame carry the FDT's own signs. Studio's `QuadrantTransform = 4,3,2,1` negates Fy and Mx when it writes its files (code: Studio `config.ini`, [Export formats](18-export-formats.md) section 2.3). The vocabulary takes the signs of the Studio files as the plate frame, so:

    fx = +forceX   fy = −forceY   fz = +forceZ   mx = −momentX   my = +momentY   mz = +momentZ

`fy` and `mx` change their sign, `mz` and the direction of `cop_y` do not. The textbook rule M = r × F therefore does not hold in these signs. Use the formulas of section 3, or go back to the FDT's own signs (`raw`), where it holds with the CoP as the place and z pointing down into the plate.

Why Studio's signs and not the FDT's: every customer file in existence uses them, the CoP formula and the C3D geometry were measured against them, and the Cloud stores Studio uploads as they are. Converting the live stream once is cheaper than converting every file.

Status: from Studio's configuration (code). A check with one known off-centre load, recorded both live and as a Studio export, is not yet measured.

## 3. Centre of pressure and moments

    cop_x = (−my − d·fx) / fz        cop_y = (−mx + d·fy) / fz        d = 0.030 m, fz ≥ 50 N

- Here d is the 0.030 m depth of the moment reference below the top surface.
- This reproduces Studio's CoP columns to 0.28 mm rms (root mean square error) on both plates of the 14 Oct 2026 export. That difference is the 1 mm rounding of those columns (measured).
- With the moments alone (d = 0), the CoP is 0.3 to 3.4 mm off.
- Below 50 N Studio writes no CoP (`CopForceThreshold`). The vocabulary does the same.

**Combined values (`comb_`).** The rule for the usual pair, two F1-3D plates side by side:

1. The forces of the two plates add.
2. The moments move to the pair origin. With cx, the x position of a plate's centre (−0.175 m for plate 1, +0.175 m for plate 2), summed over both plates:

        comb_mx = Σ mx        comb_my = Σ (my − cx·fz)        comb_mz = Σ (mz − cx·fy)

   For plates that stand elsewhere, with a centre at (cx, cy), the general form is Σ (mx − cy·fz), Σ (my − cx·fz) and Σ (mz − cx·fy − cy·fx). `combine()` takes the centres as `centres_m`; an F1-3D S pair 31 cm apart has cx = ∓0.155 m.

3. The combined CoP follows from the combined force and moment with the same formula, so a lightly loaded plate still counts.

The result is what one large plate under both feet would send. Like a plate's own `mz`, `comb_mz` counts clockwise seen from above: a left foot that pushes 100 N forward and a right foot that pushes 100 N back give +35 N·m, though each plate alone reads 0. `vectors/vocabulary.json` holds this case and five others under `combine`, calculated from the feet and not from the formula.

Where the minus comes from: in the FDT's own signs the rule is M + r × F, and its z part is Mz + cx·Fy. The vocabulary turns the sign of `fy` but not that of `mz` (section 2), so in its signs the lever of `fy` counts the other way.

Checked against all 10,561 rows of the 14 Oct export: `comb_mx` and `comb_my` agree within 0.004 N·m rms, and the combined CoP within 0.29 mm rms in x and 0.23 mm in y, at most 0.5 mm (measured, `movetrics_fdt.vocabulary.combine`).

**`comb_mz` changed in version 1.1.0-draft.** Files of version 1.0.0-draft hold Σ (mz + cx·fy) in this column, the same sum as Studio's `comb_MomentZ`. All other columns were right. To correct such a column without the recording, for a pair of F1-3D plates side by side:

    comb_mz = comb_mz of the old file + 0.35·(p1_fy − p2_fy)
    comb_mz = comb_MomentZ of a Studio file + 0.35·(p1_ForceY − p2_ForceY)

Checked on 400 rows of the 14 Oct export: the second line gives `comb_mz` within 0.005 N·m, the rounding of Studio's columns (measured).

**The twist of one foot (free moment).** `mz` is the moment about the vertical through the middle of the plate, so it also holds what a push beside the middle turns. What is left at the CoP is the twist of the foot on the plate, positive clockwise seen from above:

    twist = mz + cop_x·fy + cop_y·fx

- The plate turns the foot with the same number the other way round.
- Only the F1-3D measures it. The F1-3D S has no sensor for it: its FDT sends `mz` = 0.02 m · `fx`, so neither its `mz` nor a twist or a `comb_mz` made from it is a measurement.
- The moments arrive as whole N·m, so a twist is good to about 1 N·m.

## 4. Events

Each recording has one list of events, ordered by `t`. Each event has the fields `t`, `stamp`, `offset_us`, `type`, `name`, `source`, `count` and `detail`. Its time is `t` = stamp / 10,000 + offset_us / 10^6: the FDT reports where inside its 0.1 ms tick the edge fell.

| type | name | From | source, detail |
|---|---|---|---|
| 1 | `sync_in_rise` | FDT | input 0 |
| 2 | `sync_in_fall` | FDT | input 0 |
| 3 | `sync_out_rise` | FDT (master out, pulse train) | output 0 |
| 4 | `sync_out_fall` | FDT | output 0 |
| 5 | `stream_armed` | FDT: START received, waiting for SYNC IN | detail = arm timeout, min |
| 6 | `stream_started_by_trigger` | FDT: the edge that started the stream | stamp 0 or 1 with its offset |
| 7 | `saturation` | FDT: a plate value left int16, or a pad channel clipped | source = plate, detail = channel mask (bits 0-5 fx..mz, bit 6 pad) |
| 8 | `frames_dropped` | FDT | detail = frames |
| 9 | `saturation_end` | FDT | as 7 |
| 10 | `arm_expired` | FDT: armed START timed out | detail = arm timeout, min |
| 100 | `gap` | host: a hole was found (also in `gaps`) | |
| 101 | `note` | host: a text note (annotation, LabRecorder marker) | |

A **pad** is a sensor board inside a plate. **Armed** means that the FDT has received START and waits for a signal on its SYNC IN input before it streams.

Types 1 to 10 come from the event frame of FDT 1.2.8.24 (plate address 0xFD, code 0x0E), which you switch on with `SET_SYNC_MODE` 0x28. The layout is in [Measurement stream](05-measurement-stream.md), section 13, and the test vectors are in `vectors/sync_events.json`. Only firmware with the sync jack sends events: ask with GET_SYNC_MODE. The SDK decodes every case of its vectors.

## 5. Gaps

A gap is a step between two consecutive samples of one plate that is longer than 1.5 nominal periods (a nominal period is 1 divided by the set rate). The number of lost samples is the step divided by the period, rounded, minus 1. At 2,000 frames per second the period is 5 stamp ticks (0.5 ms), so a step of 30 ticks means 5 lost samples.

- Every reader and decoder reports gaps and never fills, re-times or hides them.
- A writer that needs a uniform clock (C3D, OpenSim `.mot`) states what it did: it refuses, splits into segments, or resamples with a flag column and a warning.
- Studio's C3D does none of these: it places the 14 Oct samples on a uniform grid, and every sample after the 41 ms hole is 41 ms early (measured, [Export formats](18-export-formats.md) section 4).

## 6. Metadata every file and stream carries

| Field | Meaning |
|---|---|
| `rate_hz` | nominal frames per second per plate |
| `lowpass_hz` | the FDT's digital low-pass filter; 0 = off, null = unknown |
| `firmware` | the GET_FW_VERSION string |
| `source` | `live`, `studio_csv`, `studio_c3d`, `cloud` or `simulator` |
| `fdt_serial` | optional |

Every file and stream also carries the vocabulary version.

## 7. Where each client stands

| Client | Vocabulary | Notes |
|---|---|---|
| Python `movetrics_fdt` 0.5.0 | yes: `FdtClient.samples()`, `SampleConverter`, `plate_cop`, `combine` | tested against the simulator, the 14 Oct export and a real FDT (measured) |
| TypeScript `movetrics-fdt-sdk` 0.5.0 | yes: `FdtClient.samples()`, `SampleConverter`, `plateCop`, `combine` | passes `vectors/vocabulary.json` (code, `ts/src/vocabulary.ts`) |
| C++ `movetrics_fdt` 0.5.0 | yes: `Client::poll()` returns plate-frame samples, events and gaps (`SampleConverter`, `plate_cop`) | passes `vectors/vocabulary.json` (`cpp/tests/test_vectors.cpp`) and runs end to end against the simulator (simulated) |
| MATLAB `+movetrics` | yes: `Fdt.read` and `convertFrames` return plate-frame samples, events and gaps; `readStudioCsv` gives gaps and CoP | passes the vocabulary vectors in Octave 8; not yet run in MATLAB itself |
| Android app (`fdt-core`) | yes since 29 Oct 2026: "Data as CSV" writes the wide table of [Writing files](21-writing-files.md) (format `movetrics-csv/1`; vocabulary `1.0.0-draft`, and `1.1.0-draft` from the correction of `comb_mz` on), file name `<recording>-newtons-fw<firmware>.csv` | code; the app carries the same `vocabulary.json` vectors in its JVM tests. Its support bundle and Cloud upload still carry the raw integers. Builds before 29 Oct 2026 export the raw integers |
| Cloud API v1 | channel ids keep Studio's names (`channel-4-p1_ForceZ`) | the values are already in these units and signs: `p1_ForceZ` is plate 1's `fz`, `p1_MomentX` its `mx` ([Export formats](18-export-formats.md), section 3) |
