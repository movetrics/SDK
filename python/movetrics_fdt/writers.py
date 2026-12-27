"""Writers for the formats labs already use: CSV (with a JSON companion), C3D and OpenSim .mot external loads.

All three start from a Recording in the shared vocabulary (docs/19): SI units, plate frame, t from the FDT
clock, gaps and events kept. None of them hides a gap. Formats that need a uniform clock (C3D, .mot) refuse a
recording with gaps unless the caller says what to do: split it into gap-free parts, or (.mot only) resample with a
flag column.

The two formats for body models hold the force of the floor ON THE PERSON. The FDT measures the push of the person on
the plate, so every number is turned round on the way out. Up to 24 Dec 2026 it was not: the C3D held the FDT's own
signs in a room that was mirrored front to back, and the .mot the push to the side. The vertical force and the CoP on the
plate were right; a push to the side or to the front pointed the wrong way.

C3D: moments are in N*mm to match the mm geometry (a reader moves them with the mm offset without converting), about the
middle of the top surface. ezc3d (OpenSim 4.x reads C3D through it) puts the CoP within 0.3 mm rms of Studio's own CSV
(14 Oct 2026 export, 1 mm rounding), and gives a simulated foot's force, CoP and twist back as they were put in.
"""

from __future__ import annotations

import csv
import json
import math
import statistics
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from .vocabulary import (
    CHANNELS,
    COP_MIN_FZ_N,
    GAP_FACTOR,
    MOMENT_REFERENCE_DEPTH_M,
    STREAM_SIGN,
    TICKS_PER_SECOND,
    Event,
    Gap,
    Sample,
    combine,
    plate_cop,
)

VOCABULARY_VERSION: Final = "1.1.0-draft"
# The usual pair of F1-3D plates side by side, in mm. The room is right-handed: X to the right, Y to the front, Z up. A
# plate's own x points to the right, its y to the back and its z down; corners 1 to 4 lie at own (+x +y), (-x +y),
# (-x -y), (+x -y), as a C3D reader expects. So corner 1 is the right rear one.
STUDIO_CORNERS_MM: Final = {
    1: ((350.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 600.0, 0.0), (350.0, 600.0, 0.0)),
    2: ((700.0, 0.0, 0.0), (350.0, 0.0, 0.0), (350.0, 600.0, 0.0), (700.0, 600.0, 0.0)),
}
_QUADRANTS: Final = ((1, 1), (-1, 1), (-1, -1), (1, -1))
# A C3D file counts its frames in 16 bits. A longer recording gets several samples per frame, as camera systems do.
MAX_C3D_FRAMES: Final = 65_535
# The longest hole that gaps="fill" closes with a straight line, and the longest ragged end (one plate starts or stops a
# little before the others) that is left out without asking. Same limit as Movetrics Cloud.
MAX_FILLED_HOLE_S: Final = 0.020
NO_TWIST_BELOW_N: Final = 20.0
# Moments are moved from the FDT's reference 30 mm below the top to the top surface centre before writing, so
# FORCE_PLATFORM:ORIGIN is (0, 0, 0). Readers can differ on the sign of a non-zero ORIGIN (inferred, not tested
# across vendors); with ORIGIN 0 the sign cannot matter. Same convention as the Cloud writer
# (contract K5). ezc3d CoP against Studio's CSV on the 14 Oct 2026 export: 0.23-0.29 mm rms either way (measured).
ORIGIN_MM: Final = (0.0, 0.0, 0.0)


def studio_layout_mm(recording: Any) -> dict[int, tuple[tuple[float, float, float], ...]]:
    """Corners (mm, in the order and the room of STUDIO_CORNERS_MM) of each plate of a files.StudioRecording, from its
    -configuration.csv: any place, orientation and mix of models it states. The origin is the left rear end of the plates.
    {} when the configuration does not say where every plate lies, so the writers ask for recording.layout instead of
    guessing."""
    return _configured_layout_mm(recording.plates, getattr(recording, "configuration", {}) or {})


def _configured_layout_mm(plates: list[str], configuration: Mapping[str, Mapping[str, object]]
                          ) -> dict[int, tuple[tuple[float, float, float], ...]]:
    from .files import studio_plate_poses

    poses = studio_plate_poses(plates, configuration)
    if not poses:
        return {}
    corners = {}
    for plate, pose in poses.items():
        (cx, cy), (hx, hy) = pose.centre_m, (pose.size_m[0] / 2, pose.size_m[1] / 2)
        # The configuration's y points to the back, the room's Y to the front.
        corners[int(plate[1:])] = [(cx + a * hx * pose.own_x[0] + b * hy * pose.own_y[0],
                                    -(cy + a * hx * pose.own_x[1] + b * hy * pose.own_y[1])) for a, b in _QUADRANTS]
    x0 = min(x for points in corners.values() for x, _ in points)
    y0 = min(y for points in corners.values() for _, y in points)
    return {plate: tuple((round((x - x0) * 1000, 3) + 0.0, round((y - y0) * 1000, 3) + 0.0, 0.0) for x, y in points)
            for plate, points in sorted(corners.items())}


@dataclass(frozen=True)
class _Pose:
    """A plate in the room: its middle (m) and where its own x and y point (X right, Y front)."""

    centre: tuple[float, float]
    x: tuple[float, float]
    y: tuple[float, float]


def _pose(plate: int, corners: Sequence[Sequence[float]]) -> _Pose:
    if len(corners) != 4 or any(len(c) != 3 for c in corners):
        raise ValueError(f"plate {plate}: a layout needs four corners of three numbers in mm")
    if max(c[2] for c in corners) - min(c[2] for c in corners) > 1.0:
        raise ValueError(f"plate {plate}: the corners do not lie level; the writers cover plates on a level floor")
    ax, ay = corners[0][0] - corners[1][0], corners[0][1] - corners[1][1]
    bx, by = corners[1][0] - corners[2][0], corners[1][1] - corners[2][1]
    a, b = math.hypot(ax, ay), math.hypot(bx, by)
    if a < 1.0 or b < 1.0 or abs(ax * bx + ay * by) > 0.02 * a * b:
        raise ValueError(f"plate {plate}: the corners do not make a rectangle")
    if ax * by - ay * bx > 0:
        raise ValueError(f"plate {plate}: these corners mirror the plate. Seen from above, corners 1 to 4 (own +x+y, -x+y, "
                         "-x-y, +x-y; y points to the back) go round clockwise in a room with X right, Y front, Z up. "
                         "Layouts made for SDK files before 24 Dec 2026 had them the other way: turn the sign of every Y")
    centre = (sum(c[0] for c in corners) / 4000.0, sum(c[1] for c in corners) / 4000.0)
    return _Pose(centre, (ax / a, ay / a), (bx / b, by / b))


def right_handed_layout(layout: Mapping[int, Sequence[Sequence[float]]]) -> dict[int, Sequence[Sequence[float]]]:
    """The corners read back from a file of this SDK. Files from before 24 Dec 2026 have them in a room that is mirrored front
    to back: there the sign of every Y is turned."""
    def mirrored(c: Sequence[Sequence[float]]) -> bool:
        return (c[0][0] - c[1][0]) * (c[1][1] - c[2][1]) - (c[0][1] - c[1][1]) * (c[1][0] - c[2][0]) > 0

    sign = -1.0 if any(mirrored(corners) for corners in layout.values()) else 1.0
    return {plate: tuple((float(x), sign * float(y) + 0.0, float(z)) for x, y, z in corners) for plate, corners in layout.items()}


def _poses(recording: Recording, plates: Iterable[int]) -> dict[int, _Pose]:
    missing = [plate for plate in plates if plate not in recording.layout]
    if missing:
        raise ValueError(f"no layout (corners) for plate(s) {missing}; set recording.layout")
    return {plate: _pose(plate, recording.layout[plate]) for plate in plates}


class GapError(ValueError):
    """The recording has gaps and the format needs a uniform clock. Pass gaps="split" or "fill" (.mot: resample=True)."""


@dataclass
class Recording:
    """One recording in the shared vocabulary. t is the common time of each row (both plates of an FDT share the
    grid on 1.2.8.x); plates[n][name] holds fx..mz in SI units and the plate frame, NaN where that plate had no
    sample. layout maps each plate to its four corners in the room (mm; order and room as in STUDIO_CORNERS_MM).
    no_twist names the plates that measure no twist about the vertical (F1-3D S and Combi: their mz is 0.02 m * fx, sent by
    the FDT in place of a measurement). from_studio() takes both from the exam's configuration; for a live recording of
    S plates set them yourself."""

    rate_hz: float
    t: list[float]
    plates: dict[int, dict[str, list[float]]]
    events: list[Event] = field(default_factory=list)
    gaps: list[Gap] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    layout: dict[int, Sequence[Sequence[float]]] = field(default_factory=lambda: dict(STUDIO_CORNERS_MM))
    no_twist: frozenset[int] = frozenset()

    @classmethod
    def from_samples(cls, items: Iterable[Sample | Event | Gap], rate_hz: float,
                     metadata: dict[str, Any] | None = None) -> Recording:
        """Collect FdtClient.samples() (or SampleConverter output) into rows by stamp."""
        rows: dict[int, dict[int, Sample]] = {}
        events: list[Event] = []
        gaps: list[Gap] = []
        for item in items:
            if isinstance(item, Sample):
                rows.setdefault(item.stamp, {})[item.plate] = item
            elif isinstance(item, Event):
                events.append(item)
            else:
                gaps.append(item)
        stamps = sorted(rows)
        plate_ids = sorted({plate for row in rows.values() for plate in row})
        plates = {plate: {name: [] for name in CHANNELS} for plate in plate_ids}
        for stamp in stamps:
            for plate in plate_ids:
                sample = rows[stamp].get(plate)
                for name in CHANNELS:
                    plates[plate][name].append(getattr(sample, name) if sample else math.nan)
        meta = {"source": "live", **(metadata or {}), "rate_hz": rate_hz}
        return cls(rate_hz, [stamp / TICKS_PER_SECOND for stamp in stamps], plates, events, gaps, meta)

    @classmethod
    def from_studio(cls, recording: Any) -> Recording:
        """From files.read_studio_csv(): Studio's signs are the plate frame already. Plates keep their FDT port
        number (a pair on ports 3 and 4 becomes plates 3 and 4). layout comes from the exam's -configuration.csv
        (studio_layout_mm); an exam without that file is taken as the F1-3D pair on ports 1 and 2. A configuration
        that does not place every plate gives no layout."""
        names = dict(zip(("ForceX", "ForceY", "ForceZ", "MomentX", "MomentY", "MomentZ"), CHANNELS))
        plates = {
            int(prefix[1:]): {short: [math.nan if v is None else v for v in recording.columns[f"{prefix}_{long}"]]
                             for long, short in names.items()}
            for prefix in recording.plates
        }
        gaps = [Gap(plate=plate, start_t=recording.time_s[g.row - 1], end_t=recording.time_s[g.row],
                    missing=round(g.length_s * recording.sample_rate_hz) - 1)
                for g in recording.gaps for plate in plates]
        meta = {"source": "studio_csv", "rate_hz": recording.sample_rate_hz, "file": recording.path.name}
        configuration = getattr(recording, "configuration", {}) or {}
        out = cls(recording.sample_rate_hz, list(recording.time_s), plates, [], gaps, meta)
        if configuration:
            out.set_configuration(configuration)
        return out

    def set_configuration(self, configuration: Mapping[str, Mapping[str, object]]) -> None:
        """layout and no_twist from an exam's configuration (files.read_studio_configuration), also for a live recording on
        the same plates. No layout when it does not place every plate of this recording."""
        from .files import plates_without_twist

        names = [f"p{plate}" for plate in sorted(self.plates)]
        self.layout = dict(_configured_layout_mm(names, configuration))
        self.no_twist = plates_without_twist(names, configuration)

    def cop(self, plate: int, min_fz_n: float = COP_MIN_FZ_N) -> tuple[list[float], list[float]]:
        p = self.plates[plate]
        pairs = [plate_cop(p["fx"][i], p["fy"][i], p["fz"][i], p["mx"][i], p["my"][i], min_fz_n) for i in range(len(self.t))]
        return [x for x, _ in pairs], [y for _, y in pairs]

    def uniform_parts(self) -> list[tuple[int, int]]:
        """Index ranges [start, stop) of the parts between gaps, in which every plate has every value. A sample that is
        missing on one plate only is a gap too: written as a number it would be a load of 0 N in the middle of standing."""
        period = 1 / self.rate_hz
        parts: list[tuple[int, int]] = []
        start: int | None = None
        for i, whole in enumerate(self._whole_rows()):
            if start is not None and (not whole or self.t[i] - self.t[i - 1] > GAP_FACTOR * period):
                parts.append((start, i))
                start = None
            if whole and start is None:
                start = i
        if start is not None:
            parts.append((start, len(self.t)))
        return parts

    def _whole_rows(self) -> list[bool]:
        columns = [channel for ch in self.plates.values() for channel in ch.values()]
        return [not any(math.isnan(column[i]) for column in columns) for i in range(len(self.t))]

    def tidied(self) -> Recording:
        """Without rows that repeat the row before them in everything, the time included (Studio writes such rows after
        a hole), and without a ragged end: up to 20 ms at the start and at the end in which not every plate has a sample."""
        columns = [channel for ch in self.plates.values() for channel in ch.values()]
        keep = [0] if self.t else []
        for i in range(1, len(self.t)):
            step = self.t[i] - self.t[i - 1]
            if step < 0:
                raise ValueError(f"the time runs backwards at row {i}: these are two recordings, or the rows are out of order")
            if step == 0:
                if all(c[i] == c[i - 1] or (math.isnan(c[i]) and math.isnan(c[i - 1])) for c in columns):
                    continue
                raise ValueError(f"rows {i - 1} and {i} have one time and different values")
            keep.append(i)
        whole = self._whole_rows()
        full = [i for i in keep if whole[i]]
        if full:
            if self.t[full[0]] - self.t[keep[0]] <= MAX_FILLED_HOLE_S:
                keep = [i for i in keep if i >= full[0]]
            if self.t[keep[-1]] - self.t[full[-1]] <= MAX_FILLED_HOLE_S:
                keep = [i for i in keep if i <= full[-1]]
        if len(keep) == len(self.t):
            return self
        return self._with([self.t[i] for i in keep],
                          {n: {k: [v[i] for i in keep] for k, v in ch.items()} for n, ch in self.plates.items()}, self.events, self.gaps)

    def _with(self, t: list[float], plates: dict[int, dict[str, list[float]]], events: list[Event], gaps: list[Gap]) -> Recording:
        return Recording(self.rate_hz, t, plates, events, gaps, dict(self.metadata), dict(self.layout), self.no_twist)

    def slice(self, start: int, stop: int) -> Recording:
        t0, t1 = self.t[start], self.t[stop - 1]
        return self._with(self.t[start:stop], {n: {k: v[start:stop] for k, v in ch.items()} for n, ch in self.plates.items()},
                          [e for e in self.events if t0 <= e.t <= t1], [])


# ----- CSV ------------------------------------------------------------------------------------------------------

def _companion(recording: Recording, fmt: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "format": fmt,
        "vocabulary": VOCABULARY_VERSION,
        "units": {"t": "s", "fx": "N", "fy": "N", "fz": "N", "mx": "N*m", "my": "N*m", "mz": "N*m", "cop_x": "m", "cop_y": "m"},
        "frame": "plate (docs/19); comb_ in the pair frame",
        "metadata": recording.metadata,
        "layout_mm": {str(plate): recording.layout[plate] for plate in sorted(recording.plates) if plate in recording.layout},
        "no_twist_measured": sorted(recording.no_twist & set(recording.plates)),
        "gaps": [vars(g) for g in recording.gaps],
        "events": [vars(e) for e in recording.events],
        **(extra or {}),
    }


def _combined(row: Mapping[int, Sequence[float]], poses: Mapping[int, _Pose], middle: tuple[float, float]) -> dict[str, float]:
    """The plates of one row as one plate about the middle of their centres. The axes are the room's, y to the back: a
    turned plate is turned back before it is added."""
    turned = {}
    centres = {}
    for plate, (fx, fy, fz, mx, my, mz) in row.items():
        pose = poses[plate]
        # Own axes in (right, back). In the FDT's own signs (fy and mx turned) forces and moments turn like any vector.
        (ax, ay), (bx, by) = (pose.x[0], -pose.x[1]), (pose.y[0], -pose.y[1])
        wire = (fx * ax - fy * bx, fx * ay - fy * by, -mx * ax + my * bx, -mx * ay + my * by)
        turned[plate] = Sample(0.0, plate, wire[0], -wire[1], fz, -wire[2], wire[3], mz, math.nan, math.nan, 0, (0,) * 6)
        centres[plate] = (pose.centre[0] - middle[0], middle[1] - pose.centre[1])
    return combine(turned, centres_m=centres)


def write_csv(recording: Recording, path: str | Path, *, combined: bool = True) -> Path:
    """Wide table t, p1_fx ... p1_cop_y, p2_..., comb_... in SI units, plus <path>.json with units, metadata, layout,
    gaps and events. Empty cells where a plate had no sample or CoP is undefined. Rows keep their real times. The comb_
    columns (all plates as one, about the middle of their centres) come when recording.layout places every one of at
    least two plates. comb_mz stays empty when one of them measures no twist (recording.no_twist)."""
    path = Path(path)
    plates = sorted(recording.plates)
    cops = {plate: recording.cop(plate) for plate in plates}
    header = ["t"]
    for plate in plates:
        header += [f"p{plate}_{name}" for name in CHANNELS + ("cop_x", "cop_y")]
    poses = _poses(recording, plates) if combined and len(plates) > 1 and set(plates) <= set(recording.layout) else {}
    if poses:
        header += [f"comb_{name}" for name in CHANNELS + ("cop_x", "cop_y")]
        middle = (sum(p.centre[0] for p in poses.values()) / len(poses), sum(p.centre[1] for p in poses.values()) / len(poses))

    def cell(value: float) -> str:
        return "" if value is None or math.isnan(value) else repr(float(value))

    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        for i, t in enumerate(recording.t):
            row = [repr(t)]
            samples = {}
            for plate in plates:
                values = [recording.plates[plate][name][i] for name in CHANNELS]
                row += [cell(v) for v in values] + [cell(cops[plate][0][i]), cell(cops[plate][1][i])]
                if not any(math.isnan(value) for value in values):
                    samples[plate] = values
            if poses:
                if len(samples) == len(plates):
                    comb = _combined(samples, poses, middle)
                    if recording.no_twist & set(plates):
                        comb["mz"] = math.nan
                    row += [cell(comb[name]) for name in CHANNELS + ("cop_x", "cop_y")]
                else:
                    row += [""] * 8
            writer.writerow(row)
    Path(str(path) + ".json").write_text(json.dumps(_companion(recording, "movetrics-csv/1"), indent=2), encoding="utf-8")
    return path


# ----- C3D ------------------------------------------------------------------------------------------------------

def _uniform_recordings(recording: Recording, gaps: str) -> list[tuple[Recording, int]]:
    """The tidied recording as one or more without a hole, each with the number of rows that were filled."""
    if gaps not in ("refuse", "split", "fill"):
        raise ValueError("gaps must be 'refuse', 'split' or 'fill'")
    parts = recording.uniform_parts()
    if not parts:
        raise ValueError("no row has a value for every plate; take a plate without data out of recording.plates")
    if parts == [(0, len(recording.t))]:
        return [(recording, 0)]
    if gaps == "split":
        return [(recording.slice(a, b), 0) for a, b in parts]
    if gaps == "fill":
        holes = [recording.t[b[0]] - recording.t[a[1] - 1] - 1 / recording.rate_hz for a, b in zip(parts, parts[1:])]
        if parts[0][0] == 0 and parts[-1][1] == len(recording.t) and max(holes) <= MAX_FILLED_HOLE_S + 1e-9:
            filled, flags = _resample(recording)
            return [(filled, sum(flags))]
        raise GapError(f"a hole is longer than the {MAX_FILLED_HOLE_S * 1000:g} ms that may be filled. "
                       "Use gaps='split' to write one file per part without a hole.")
    raise GapError(f"{len(parts)} part(s) without a hole in the recording, samples are missing around them (on one plate or "
                   "on all); this format needs a uniform clock. Use gaps='split' to write one file per part, or "
                   f"gaps='fill' to close holes of up to {MAX_FILLED_HOLE_S * 1000:g} ms with straight lines.")


def _int_parameter(c3d: Any, group: str, name: str, values: list[int], dims: list[int] | None = None) -> None:
    """An INT parameter. ezc3d's add_parameter stores integers as float, and readers (ezc3d itself among them)
    refuse a FORCE_PLATFORM:USED that is not INT, so the parameter is built through ezc3d's own types."""
    from ezc3d import ezc3d as swig

    parameter = swig.Parameter(name, "")
    parameter.set(swig.VecInt(values), swig.VecUInt(dims or [len(values)]))
    c3d._storage["parameters"].add_parameter(group, parameter)


def write_c3d(recording: Recording, path: str | Path, *, gaps: str = "refuse") -> list[Path]:
    """Write C3D with TYPE-2 force platforms that standard readers interpret correctly (module docstring).

    Analog channels Fx1 Fy1 Fz1 Mx1 My1 Mz1 per plate at the FDT rate: the force of the floor on the person in the plate's
    own axes (x right, y back, z down, so Fz is negative under load), in N, and its moments in N*mm about the middle of the
    top surface; CORNERS from recording.layout, ORIGIN 0. A plate in recording.no_twist gets the Mz that means no twist.
    Events go to the EVENT group; what was filled or left out and the vocabulary version to a MOVETRICS group.

    A recording with holes, also of one plate only, is refused unless gaps='split', which writes <stem>-part1.c3d,
    -part2.c3d ..., or gaps='fill', which closes holes of up to 20 ms with straight lines (MOVETRICS:FILLED counts the
    rows). A ragged end of up to 20 ms, in which not every plate has a sample, is left out (MOVETRICS:TRIMMED counts its
    rows). Needs ezc3d (pip install ezc3d).
    """
    import ezc3d

    path = Path(path)
    tidy = recording.tidied()
    trimmed = len(set(recording.t)) - len(tidy.t)  # rows that only repeat another one are no loss
    parts = _uniform_recordings(tidy, gaps)
    if len(parts) == 1:
        return [_write_c3d(ezc3d, *parts[0], trimmed, path)]
    return [_write_c3d(ezc3d, part, filled, trimmed, path.with_name(f"{path.stem}-part{n}{path.suffix}"))
            for n, (part, filled) in enumerate(parts, 1)]


def _on_the_person(recording: Recording, plate: int) -> Any:
    """Six rows Fx Fy Fz (N) Mx My Mz (N*m, about the middle of the top surface): the floor on the person, plate axes."""
    import numpy as np

    # The FDT's own signs: the push on the plate, right-handed with z down. There the moment moves up by plain r x F.
    fx, fy, fz, mx, my, mz = (np.asarray(recording.plates[plate][name], dtype=float) * sign
                              for name, sign in zip(CHANNELS, STREAM_SIGN))
    mx, my = mx - MOMENT_REFERENCE_DEPTH_M * fy, my + MOMENT_REFERENCE_DEPTH_M * fx
    if plate in recording.no_twist:
        loaded = fz >= NO_TWIST_BELOW_N
        mz = np.where(loaded, (-my * fy - mx * fx) / np.where(loaded, fz, 1.0), 0.0)
    return -np.vstack((fx, fy, fz, mx, my, mz)) + 0.0


def _write_c3d(ezc3d: Any, recording: Recording, filled: int, trimmed: int, path: Path) -> Path:
    import numpy as np

    plates = sorted(recording.plates)
    _poses(recording, plates)
    # Several samples per frame when there are more than a file can count; the last few that make no whole frame go. The
    # frame rate must be exact in the file's 32 bits: 2000/3 is not, and ezc3d then finds two samples per frame, not three.
    per_frame = -(-len(recording.t) // MAX_C3D_FRAMES)
    while float(np.float32(recording.rate_hz / per_frame)) * per_frame != recording.rate_hz and per_frame & (per_frame - 1):
        per_frame += 1
    left_out = len(recording.t) % per_frame
    rows = []
    labels: list[str] = []
    units: list[str] = []
    for plate in plates:
        channels = _on_the_person(recording, plate)
        channels[3:] *= 1000.0
        rows.append(channels[:, : len(recording.t) - left_out])
        labels += [f"{name[0].upper()}{name[1]}{plate}" for name in CHANNELS]
        units += ["N"] * 3 + ["Nmm"] * 3
    c3d = ezc3d.c3d()
    c3d["parameters"]["POINT"]["RATE"]["value"] = [float(recording.rate_hz) / per_frame]
    c3d["parameters"]["POINT"]["UNITS"]["value"] = ["mm"]
    c3d["parameters"]["ANALOG"]["RATE"]["value"] = [float(recording.rate_hz)]
    c3d["parameters"]["ANALOG"]["LABELS"]["value"] = labels
    c3d["parameters"]["ANALOG"]["UNITS"]["value"] = units
    _int_parameter(c3d, "FORCE_PLATFORM", "USED", [len(plates)])
    _int_parameter(c3d, "FORCE_PLATFORM", "TYPE", [2] * len(plates))
    _int_parameter(c3d, "FORCE_PLATFORM", "ZERO", [0, 0])
    corners = np.zeros((3, 4, len(plates)))
    origin = np.zeros((3, len(plates)))
    channel = np.zeros((6, len(plates)), dtype=int)
    for n, plate in enumerate(plates):
        corners[:, :, n] = np.asarray(recording.layout[plate], dtype=float).T
        origin[:, n] = ORIGIN_MM
        channel[:, n] = np.arange(6) + 6 * n + 1
    c3d.add_parameter("FORCE_PLATFORM", "CORNERS", corners)
    c3d.add_parameter("FORCE_PLATFORM", "ORIGIN", origin)
    _int_parameter(c3d, "FORCE_PLATFORM", "CHANNEL", [int(v) for v in channel.reshape(-1, order="F")], [6, len(plates)])
    if recording.events:
        _int_parameter(c3d, "EVENT", "USED", [len(recording.events)])
        # A dimension is one byte in the file, so more than 255 events go on in LABELS2, TIMES2, ...
        for start in range(0, len(recording.events), 255):
            some, more = recording.events[start : start + 255], "" if start == 0 else str(start // 255 + 1)
            c3d.add_parameter("EVENT", f"LABELS{more}", [e.name for e in some])
            c3d.add_parameter("EVENT", f"CONTEXTS{more}", ["General"] * len(some))
            c3d.add_parameter("EVENT", f"TIMES{more}", np.array([[0.0, e.t - recording.t[0]] for e in some]).T)
    c3d.add_parameter("MOVETRICS", "VOCABULARY", [VOCABULARY_VERSION])
    c3d.add_parameter("MOVETRICS", "MOMENT_REF", ["surface"])
    c3d.add_parameter("MOVETRICS", "ACTS_ON", ["person"])
    _int_parameter(c3d, "MOVETRICS", "FILLED", [filled])
    _int_parameter(c3d, "MOVETRICS", "LEFT_OUT", [left_out])
    _int_parameter(c3d, "MOVETRICS", "TRIMMED", [trimmed])
    if recording.no_twist & set(plates):
        _int_parameter(c3d, "MOVETRICS", "NO_TWIST", sorted(recording.no_twist & set(plates)))
    c3d.add_parameter("MOVETRICS", "FIRST_T", [float(recording.t[0])])
    c3d.add_parameter("MOVETRICS", "FIRMWARE", [str(recording.metadata.get("firmware", "unknown"))])
    analogs = np.concatenate(rows)[np.newaxis, :, :]
    c3d["data"]["analogs"] = analogs
    c3d["data"]["points"] = np.zeros((4, 0, analogs.shape[2] // per_frame))
    c3d.write(str(path))
    return path


# ----- OpenSim .mot ---------------------------------------------------------------------------------------------

def write_mot(recording: Recording, path: str | Path, *, resample: bool = False,
              min_fz_n: float = 20.0, external_loads: dict[int, str] | None = None) -> Path:
    """OpenSim external loads (.mot): time, then per plate n the columns n_ground_force_vx/vy/vz,
    n_ground_force_px/py/pz, n_ground_torque_x/y/z, in OpenSim's ground frame (Y up): X = room X (right), Y = up,
    Z = -room Y (back), metres and newtons. The force is that of the floor on the person. The point is the CoP in the
    room (recording.layout), the torque the free moment about the vertical at the CoP, 0 for a plate that measures none
    (recording.no_twist). Below min_fz_n a plate's force and torque are 0 and its point is the plate centre (OpenSim
    must not see a CoP of noise over zero load).

    A recording with holes, also of one plate only, is refused unless resample=True: then the rows are linearly
    interpolated onto the nominal grid and a column 'filled' is 1 inside a hole; a warning is the caller's to show. With
    external_loads {plate: body}, also writes <stem>_ExternalLoads.xml naming those bodies (for example
    {1: 'calcn_l', 2: 'calcn_r'}).
    """
    path = Path(path)
    rec = recording.tidied()
    filled = [0] * len(rec.t)
    parts = rec.uniform_parts()
    if not parts:
        raise ValueError("no row has a value for every plate; take a plate without data out of recording.plates")
    if parts != [(0, len(rec.t))]:
        if not resample:
            raise GapError("the recording has gaps; OpenSim needs a uniform clock. Pass resample=True to fill them "
                           "by linear interpolation (marked in a 'filled' column) or split it first.")
        if parts[0][0] > 0 or parts[-1][1] < len(rec.t):
            raise GapError("a plate has no samples at the start or the end of the recording, which nothing can fill; "
                           "cut the recording there first (Recording.slice).")
        rec, filled = _resample(rec)
    plates = sorted(rec.plates)
    poses = _poses(rec, plates)
    header = ["time"]
    for plate in plates:
        header += [f"{plate}_ground_force_v{a}" for a in "xyz"] + [f"{plate}_ground_force_p{a}" for a in "xyz"]
        header += [f"{plate}_ground_torque_{a}" for a in "xyz"]
    if any(filled):
        header.append("filled")
    cops = {plate: rec.cop(plate, min_fz_n) for plate in plates}
    lines = []
    for i, t in enumerate(rec.t):
        row = [t - rec.t[0]]
        for plate in plates:
            ch = rec.plates[plate]
            pose = poses[plate]
            cx, cy = pose.centre
            fx, fy, fz, mz = ch["fx"][i], ch["fy"][i], ch["fz"][i], ch["mz"][i]
            x, y = cops[plate][0][i], cops[plate][1][i]
            if math.isnan(x) or fz < min_fz_n:
                row += [0.0, 0.0, 0.0, cx, 0.0, 0.0 - cy, 0.0, 0.0, 0.0]
                continue
            # Free moment about the vertical through the CoP, what a push beside the plate's middle turns taken off
            # (the vertical offset of the moment reference does not enter the z component). In the FDT's own signs
            # that is Mz - (x*Fy - y*Fx); the vocabulary turns fy but not mz, so both parts add here.
            # The plate turns the foot the other way round: clockwise on the plate is about the axis up on the person.
            tz = 0.0 if plate in rec.no_twist else mz + x * fy + y * fx
            # The push on the plate is fx along its x and -fy along its y; the floor pushes back.
            right, front = -fx * pose.x[0] + fy * pose.y[0], -fx * pose.x[1] + fy * pose.y[1]
            row += [right + 0.0, fz, 0.0 - front, cx + x * pose.x[0] + y * pose.y[0], 0.0,
                    0.0 - (cy + x * pose.x[1] + y * pose.y[1]), 0.0, tz, 0.0]
        if any(filled):
            row.append(filled[i])
        lines.append("\t".join(f"{v:.6f}" if isinstance(v, float) else str(v) for v in row))
    text = (f"{path.stem}\nversion=1\nnRows={len(lines)}\nnColumns={len(header)}\ninDegrees=yes\n"
            "endheader\n" + "\t".join(header) + "\n" + "\n".join(lines) + "\n")
    path.write_text(text, encoding="utf-8")
    if external_loads:
        _write_external_loads(path, external_loads)
    return path


def _resample(rec: Recording) -> tuple[Recording, list[int]]:
    """On the nominal grid, each plate along straight lines between its own samples; 1 where a row lies in a hole."""
    period = 1 / rec.rate_hz
    n = int(round((rec.t[-1] - rec.t[0]) / period)) + 1
    grid = [rec.t[0] + k * period for k in range(n)]
    filled = [0] * n
    out: dict[int, dict[str, list[float]]] = {}
    for plate, ch in rec.plates.items():
        columns = [ch[name] for name in CHANNELS]
        at = [i for i in range(len(rec.t)) if not any(math.isnan(column[i]) for column in columns)]
        lines: list[list[float]] = [[] for _ in CHANNELS]
        j = 0
        for row, t in enumerate(grid):
            while j + 1 < len(at) and rec.t[at[j + 1]] <= t + 1e-9:
                j += 1
            a, b = at[j], at[min(j + 1, len(at) - 1)]
            span = rec.t[b] - rec.t[a]
            w = 0.0 if span <= 0 else (t - rec.t[a]) / span
            # A microsecond is a hundredth of a tick: a row this close to a sample is that sample, not a filled one.
            if span > GAP_FACTOR * period and t - rec.t[a] > 1e-6 and rec.t[b] - t > 1e-6:
                filled[row] = 1
            for column, line in zip(columns, lines):
                line.append(column[a] + (column[b] - column[a]) * w)
        out[plate] = dict(zip(CHANNELS, lines))
    return rec._with(grid, out, rec.events, rec.gaps), filled


def _write_external_loads(mot: Path, bodies: dict[int, str]) -> Path:
    forces = "".join(f"""
            <ExternalForce name="plate{plate}">
                <applied_to_body>{body}</applied_to_body>
                <force_expressed_in_body>ground</force_expressed_in_body>
                <point_expressed_in_body>ground</point_expressed_in_body>
                <force_identifier>{plate}_ground_force_v</force_identifier>
                <point_identifier>{plate}_ground_force_p</point_identifier>
                <torque_identifier>{plate}_ground_torque_</torque_identifier>
            </ExternalForce>""" for plate, body in sorted(bodies.items()))
    xml = f"""<?xml version="1.0" encoding="UTF-8" ?>
<OpenSimDocument Version="40000">
    <ExternalLoads name="{mot.stem}">
        <objects>{forces}
        </objects>
        <datafile>{mot.name}</datafile>
    </ExternalLoads>
</OpenSimDocument>
"""
    out = mot.with_name(f"{mot.stem}_ExternalLoads.xml")
    out.write_text(xml, encoding="utf-8")
    return out


def median_rate(t: Sequence[float]) -> float:
    steps = [b - a for a, b in zip(t, t[1:]) if b > a]
    return 1 / statistics.median(steps) if steps else 0.0
