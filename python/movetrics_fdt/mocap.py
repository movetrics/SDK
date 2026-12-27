"""Add the FDT's plates to a camera system's C3D: one file, the markers untouched, the FDT plates as standard
force platforms (docs/25-motion-capture.md). Needs the c3d extra (ezc3d and numpy).

Any camera system that writes C3D (NOKOV XINGYING, Vicon, Qualisys, OptiTrack, ...) records the markers; the FDT
records the forces on its own clock. merge_c3d() puts the two into one file in five steps and reports each:

1. Read both: the camera C3D through ezc3d; the FDT recording as this SDK writes it (C3D or CSV, nokov-record's
   takes included), a Studio export, or a Recording.
2. Place each plate in the lab from four markers on its corners, or from a saved setup. Corner markers show where a
   plate lies but not which way round; rod taps show that once, and the setup file keeps it.
3. Line up the two clocks, best method first: SYNC IN edges recorded by the FDT, rod taps seen by both systems,
   XINGYING's Remote Trigger (nokov-record), or an offset given by hand. Taps, when the take has them, also check
   whichever method was used.
4. Resample the FDT channels onto the camera file's analog clock (a whole number of samples per camera frame, as
   C3D requires) with a band-limited kernel, through the mapping of step 3.
5. Write each plate as a TYPE-2 force platform the way camera systems write their own (31 TYPE-2 plates in 12
   files from other makers' systems, docs/25 section 25.5): channels in the plate's z-down frame carrying the ground reaction, moments
   in N*mm about the centre of the top surface, FORCE_PLATFORM:ORIGIN 0. Then read the file back with ezc3d and
   compare.

The report states the method, the residual and statistical uncertainty measured in this take, the CoP against the
rod tip when there were taps, and what was not measured. Every number in it describes that take only.

Frame convention (docs/25 section 25.4): the FDT's wire channels form a right-handed z-down frame with the moment
reference 30 mm below the top. The vocabulary's CoP x and y run along that frame's x and y, so a plate's CoP axes in
the lab satisfy x_axis x y_axis = down, and the vocabulary's fy is the force along -y (Studio's sign map). The
direction of the horizontal forces in this frame follows from the CoP formula and has not yet been confirmed with a
slanted push on a real plate; a take with a two-marker rod tests it (shear_check in the report).
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import re
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Final

from .sync import Alignment, _line
from .vocabulary import CHANNELS, MOMENT_REFERENCE_DEPTH_M, Event, Gap
from .writers import Recording, _int_parameter, right_handed_layout

MERGE_FORMAT: Final = "movetrics-merge/1"
REPORT_FORMAT: Final = "movetrics-merge-report/1"
SETUP_FORMAT: Final = "movetrics-plate-setup/1"
PLATE_SIZE_MM: Final = (350.0, 600.0)  # F1-3D: x along the 35 cm side, y along the 60 cm side
VERDICTS: Final = ("PASS", "PASS_WITH_WARNINGS", "REJECTED")
TIME_METHODS: Final = ("auto", "edges", "taps", "trigger", "offset")

# Design limits, not measured accuracies: they decide the verdict and are printed with it.
COP_TIP_WARN_MM: Final = 10.0  # CoP against the rod tip: above this the file passes with a warning
COP_TIP_REJECT_MM: Final = 25.0  # above this the plate's placement or orientation cannot be right
MOVED_WARN_MM: Final = 5.0  # a plate this far from its saved setup gets a warning
MOVED_LIMIT_MM: Final = 50.0  # beyond this the setup is not the same plate position any more
SETUP_AXIS_COS: Final = math.cos(math.radians(10.0))  # a plate's axes within 10 deg of its setup's count as the same
TAP_SEARCH_TOLERANCE_S: Final = 0.030
TAP_MIN_PAIRS: Final = 3
DRIFT_MIN_PAIRS: Final = 4
DRIFT_MIN_SPAN_S: Final = 20.0
# A clock difference measured between an FDT and a phone; used only to say what an unfitted drift could cost over a
# take, never as a property of a camera system.
REFERENCE_DRIFT_PPM: Final = 66.0

_TAP_MARKER: Final = re.compile(r"(rod|tap|wand|stick|pointer)|^tip$", re.I)  # not 'tip' inside a name (LTIP, toe tip)
_ROD_TOP: Final = re.compile(r"(top|upper|head|end|back)", re.I)
_VIRTUAL_GROUPS: Final = ("ANGLES", "FORCES", "MOMENTS", "POWERS", "SCALARS", "REACTIONS")
_LOAD_CHANNEL: Final = re.compile(r"^([FM])([xyz])(\d+)$")


Array = Any  # a numpy.ndarray; numpy comes with the c3d extra and is imported inside functions


def _numpy() -> Any:
    """numpy, imported when a function needs it (the package itself imports without its extras)."""
    try:
        import numpy
    except ImportError as error:  # pragma: no cover - depends on the environment
        raise ImportError("movetrics_fdt.mocap needs numpy and ezc3d: pip install 'movetrics-fdt[c3d]'") from error
    return numpy


class MergeError(ValueError):
    """merge_c3d refused the take. .report holds the MergeReport, with the reasons in .errors."""

    def __init__(self, message: str, report: MergeReport | None = None) -> None:
        super().__init__(message)
        self.report = report


# ----- inputs ----------------------------------------------------------------------------------------------------

def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _mm_per_unit(units: str) -> float | None:
    """mm per file unit from POINT:UNITS. Files truncate the word ('mete'), so prefixes count."""
    word = units.strip().lower()
    if word in ("mm", "millimeter", "millimeters", "millimetre", "millimetres"):
        return 1.0
    if word.startswith("cm") or word.startswith("centi"):
        return 10.0
    if word == "m" or word.startswith("met"):
        return 1000.0
    if word in ("in", "inch", "inches"):
        return 25.4
    return None


def _strings(parameter: Mapping[str, Any] | None) -> list[str]:
    if not parameter:
        return []
    value = parameter.get("value", [])
    return [str(item).strip() for item in (value if isinstance(value, list) else list(value))]


@dataclass
class CameraTake:
    """A camera system's C3D as merge_c3d needs it. points_mm is (frames, markers, 3) in mm, NaN where a marker
    was not seen. Camera time of frame i: (first_frame + i) / rate_hz, first_frame counted from 0, so a file
    cropped out of a longer capture keeps the capture's clock."""

    path: Path
    sha256: str
    rate_hz: float
    first_frame: int
    labels: list[str]
    points_mm: Array
    units: str
    mm_per_unit: float
    analog_rate_hz: float
    analog_channels: int
    force_plates: int
    zero: tuple[int, int]
    virtual: frozenset[str]
    c3d: Any = field(repr=False)
    notes: list[str] = field(default_factory=list)

    @property
    def frames(self) -> int:
        return int(self.points_mm.shape[0])

    def times(self) -> Array:
        np = _numpy()
        return (self.first_frame + np.arange(self.frames)) / self.rate_hz

    def index(self, name: str) -> int:
        """The column of a marker: exact label first, then without a 'Subject:' prefix, then ignoring case."""
        for candidates in (self.labels, [label.split(":")[-1] for label in self.labels]):
            if name in candidates:
                return candidates.index(name)
        lowered = [label.split(":")[-1].lower() for label in self.labels]
        if name.split(":")[-1].lower() in lowered:
            return lowered.index(name.split(":")[-1].lower())
        raise KeyError(f"no marker named {name!r} in the camera file")

    def describe(self) -> dict[str, Any]:
        return {
            "sha256": self.sha256, "frames": self.frames, "first_frame": self.first_frame, "rate_hz": self.rate_hz,
            "duration_s": round(self.frames / self.rate_hz, 4) if self.rate_hz else None,
            "markers": len(self.labels), "units": self.units, "analog_rate_hz": self.analog_rate_hz,
            "analog_channels": self.analog_channels, "force_plates": self.force_plates,
        }


def read_camera_c3d(path: str | Path) -> CameraTake:
    """Read a camera system's C3D with ezc3d. Raises MergeError when ezc3d cannot read it."""
    np = _numpy()
    import ezc3d

    path = Path(path)
    try:
        c3d = ezc3d.c3d(str(path), extract_forceplat_data=True)
    except Exception:  # noqa: BLE001 - some files read only without the platforms (broken vendor parameters)
        try:
            c3d = ezc3d.c3d(str(path))
        except Exception as error:  # noqa: BLE001 - ezc3d raises plain RuntimeError/OSError on bad files
            raise MergeError(f"the camera file could not be read as C3D: {error}") from error
    parameters = c3d["parameters"]
    point = parameters.get("POINT", {})
    rate = float(np.asarray(point.get("RATE", {}).get("value", [0.0])).ravel()[0]) if "RATE" in point else 0.0
    rate = rate or float(c3d["header"]["points"]["frame_rate"])
    units_list = _strings(point.get("UNITS"))
    units = units_list[0] if units_list else ""
    notes: list[str] = []
    scale = _mm_per_unit(units)
    if scale is None:
        notes.append(f"POINT:UNITS is {units!r}: read as mm")
        scale = 1.0
    raw = np.asarray(c3d["data"]["points"], dtype=float)
    count = raw.shape[1]
    labels: list[str] = []
    for key in ["LABELS"] + [f"LABELS{n}" for n in range(2, 10)]:
        labels += _strings(point.get(key))
    labels = (labels + [f"point{n + 1}" for n in range(len(labels), count)])[:count]
    virtual = {label for group in _VIRTUAL_GROUPS for label in _strings(point.get(group))}
    analog = parameters.get("ANALOG", {})
    analogs = c3d["data"]["analogs"]
    platform = parameters.get("FORCE_PLATFORM", {})
    used = int(np.asarray(platform["USED"]["value"]).ravel()[0]) if "USED" in platform else 0
    zero_values = np.asarray(platform.get("ZERO", {}).get("value", [0, 0])).ravel().tolist() + [0, 0]
    return CameraTake(
        path=path, sha256=_sha256(path), rate_hz=rate, first_frame=int(c3d["header"]["points"]["first_frame"]),
        labels=labels, points_mm=np.transpose(raw[:3], (2, 1, 0)) * scale, units=units or "mm", mm_per_unit=scale,
        analog_rate_hz=float(np.asarray(analog["RATE"]["value"]).ravel()[0]) if "RATE" in analog and analogs.shape[1] else 0.0,
        analog_channels=int(analogs.shape[1]), force_plates=used, zero=(int(zero_values[0]), int(zero_values[1])),
        virtual=frozenset(virtual), c3d=c3d, notes=notes)


@dataclass
class FdtTake:
    """An FDT recording and what came with it. trigger_start_s / trigger_stop_s: XINGYING's CaptureStart and
    CaptureStop on the FDT clock, when nokov-record cut the take."""

    recording: Recording
    source: str
    sha256: str | None = None
    trigger_start_s: float | None = None
    trigger_stop_s: float | None = None
    notes: list[str] = field(default_factory=list)

    def describe(self) -> dict[str, Any]:
        rec = self.recording
        counts: dict[str, int] = {}
        for event in rec.events:
            counts[event.name] = counts.get(event.name, 0) + 1
        return {
            "sha256": self.sha256, "source": self.source, "plates": sorted(rec.plates), "rate_hz": rec.rate_hz,
            "samples": len(rec.t), "first_t": rec.t[0] if rec.t else None,
            "duration_s": round(rec.t[-1] - rec.t[0], 4) if len(rec.t) > 1 else 0.0,
            "gaps": len(rec.uniform_parts()) - 1 if rec.t else 0, "events": counts,
            "trigger_start_s": self.trigger_start_s, "trigger_stop_s": self.trigger_stop_s,
        }


def _nokov_sidecar(path: Path) -> dict[str, Any] | None:
    stem = re.sub(r"-part\d+$", "", path.stem)
    sidecar = path.with_name(f"{stem}.nokov.json")
    if sidecar.exists():
        return json.loads(sidecar.read_text(encoding="utf-8"))
    return None


def _event(values: Mapping[str, Any]) -> Event:
    known = {"t", "type", "name", "source", "count", "detail", "stamp", "offset_us"}
    return Event(**{key: value for key, value in values.items() if key in known})


def _read_sdk_csv(path: Path) -> FdtTake:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.reader(handle)
        header = next(reader)
        rows = [row for row in reader if row]
    plates = sorted({int(m.group(1)) for name in header if (m := re.match(r"^p(\d+)_fx$", name))})
    column = {name: k for k, name in enumerate(header)}

    def number(cell: str) -> float:
        return float(cell) if cell else math.nan

    t = [float(row[0]) for row in rows]
    data = {p: {name: [number(row[column[f"p{p}_{name}"]]) for row in rows] for name in CHANNELS} for p in plates}
    companion_path = Path(str(path) + ".json")
    companion = json.loads(companion_path.read_text(encoding="utf-8")) if companion_path.exists() else {}
    metadata = dict(companion.get("metadata", {}))
    rate = float(metadata.get("rate_hz") or 0) or _median_rate(t)
    events = [_event(e) for e in companion.get("events", [])]
    gaps = [Gap(**g) for g in companion.get("gaps", [])]
    take = FdtTake(Recording(rate, t, data, events, gaps, metadata), "sdk-csv", _sha256(path))
    if "layout_mm" in companion:
        take.recording.layout = right_handed_layout({int(p): corners for p, corners in companion["layout_mm"].items()})
    take.recording.no_twist = frozenset(int(plate) for plate in companion.get("no_twist_measured", []))
    if not companion:
        take.notes.append(f"no {companion_path.name}: events (sync edges) and the trigger time are not known, nor where the "
                          "plates lie and whether they measure a twist (an F1-3D S does not)")
    nokov = metadata.get("nokov") or _nokov_sidecar(path)
    if nokov:
        take.trigger_start_s, take.trigger_stop_s = nokov.get("start_fdt_s"), nokov.get("stop_fdt_s")
    return take


def _read_c3d_fdt(path: Path) -> FdtTake:
    np = _numpy()
    import ezc3d

    c3d = ezc3d.c3d(str(path))
    parameters = c3d["parameters"]
    labels = _strings(parameters["ANALOG"].get("LABELS"))
    if any(re.match(r"p\d{1,2}_Force[XYZ]$", label) for label in labels):
        from .files import read_studio_c3d

        studio = read_studio_c3d(path)
        columns = studio["columns"]
        names = dict(zip(("ForceX", "ForceY", "ForceZ", "MomentX", "MomentY", "MomentZ"), CHANNELS))
        ports = sorted({int(label[1:].split("_", 1)[0]) for label in columns if re.match(r"p\d{1,2}_ForceZ$", label)})
        plates = {port: {short: list(columns[f"p{port}_{long}"]) for long, short in names.items()} for port in ports}
        rec = Recording(float(studio["rate_hz"]), list(studio["time_s"]), plates, metadata={"source": "studio_c3d"})
        take = FdtTake(rec, "studio-c3d", _sha256(path))
        take.notes.append("Studio's C3D puts its rows on a uniform grid and hides holes in the stream: "
                          "the -channels.csv of the same exam shows them")
        return take
    if "MOVETRICS" not in parameters:
        raise MergeError(f"{path.name} is neither a Movetrics SDK C3D nor a Studio C3D")
    first_t = float(np.asarray(parameters["MOVETRICS"]["FIRST_T"]["value"]).ravel()[0])
    rate = float(np.asarray(parameters["ANALOG"]["RATE"]["value"]).ravel()[0])
    data = np.asarray(c3d["data"]["analogs"][0], dtype=float)
    channels: dict[int, dict[str, Array]] = {}
    for k, label in enumerate(labels):
        match = _LOAD_CHANNEL.match(label)
        if match:
            channels.setdefault(int(match.group(3)), {})[f"{match.group(1).lower()}{match.group(2)}"] = data[k]
    d = MOMENT_REFERENCE_DEPTH_M
    turn = -1.0 if _strings(parameters["MOVETRICS"].get("ACTS_ON")) == ["person"] else 1.0
    plates = {}
    for plate, ch in sorted(channels.items()):
        # Inverse of writers.write_c3d: N*mm moments about the surface, the floor on the person. Files from before
        # 24 Dec 2026 have no ACTS_ON and hold the opposite, the push on the plate in the FDT's own signs.
        ch = {name: turn * values for name, values in ch.items()}
        fx, fy, fz = ch["fx"], -ch["fy"], ch["fz"]
        plates[plate] = {"fx": fx.tolist(), "fy": fy.tolist(), "fz": fz.tolist(),
                         "mx": (-ch["mx"] / 1000.0 + d * fy).tolist(), "my": (ch["my"] / 1000.0 - d * fx).tolist(),
                         "mz": (ch["mz"] / 1000.0).tolist()}
    t = (first_t + np.arange(data.shape[1]) / rate).tolist()
    events = []
    event = parameters.get("EVENT", {})
    group = 1
    while (key := "TIMES" if group == 1 else f"TIMES{group}") in event:  # TIMES, TIMES2, ...: 255 events each
        times = np.asarray(event[key]["value"], dtype=float).reshape(2, -1)
        for name, minutes, seconds in zip(_strings(event.get(key.replace("TIMES", "LABELS"))), times[0], times[1]):
            events.append(Event(t=first_t + 60.0 * minutes + seconds, type=0, name=name))
        group += 1
    silent = parameters["MOVETRICS"].get("NO_TWIST", {}).get("value", [])
    no_twist = frozenset(int(plate) for plate in np.asarray(silent).ravel())
    corners = np.asarray(parameters["FORCE_PLATFORM"]["CORNERS"]["value"], dtype=float).reshape(3, 4, -1)
    layout = right_handed_layout({plate: corners[:, :, k].T.tolist() for k, plate in enumerate(plates)})
    take = FdtTake(Recording(rate, t, plates, events, [], {"source": "sdk_c3d"}, layout, no_twist), "sdk-c3d", _sha256(path))
    nokov = _nokov_sidecar(path)
    if nokov:
        take.trigger_start_s, take.trigger_stop_s = nokov.get("start_fdt_s"), nokov.get("stop_fdt_s")
    return take


def read_fdt_recording(source: str | Path | Recording | FdtTake) -> FdtTake:
    """The FDT side of a take: this SDK's .c3d or .csv (with <stem>.nokov.json from nokov-record when it exists), a
    Studio -channels.csv or .c3d, or a Recording already in memory."""
    if isinstance(source, FdtTake):
        return source
    if isinstance(source, Recording):
        take = FdtTake(source, "recording")
        nokov = source.metadata.get("nokov") if isinstance(source.metadata, dict) else None
        if nokov:
            take.trigger_start_s, take.trigger_stop_s = nokov.get("start_fdt_s"), nokov.get("stop_fdt_s")
        return take
    path = Path(source)
    if path.suffix.lower() == ".c3d":
        return _read_c3d_fdt(path)
    with path.open(newline="", encoding="utf-8-sig") as handle:
        first = handle.readline().strip().split(",")[0]
    if first == "t":
        return _read_sdk_csv(path)
    if first == "Timestamp":
        from .files import attach_studio_configuration, read_studio_csv

        studio = read_studio_csv(path, details=False)  # the details hold personal data, and nothing here needs them
        attach_studio_configuration(studio)
        rec = Recording.from_studio(studio)
        take = FdtTake(rec, "studio-csv", _sha256(path))
        take.notes.append("Studio's CSV starts its time at 0: only taps or an offset by hand can align it")
        if not studio.configuration:
            take.notes.append(f"no -configuration.csv beside {path.name}: whether its plates measure a twist is not known "
                              "(an F1-3D S does not)")
        return take
    raise MergeError(f"{path.name}: not an FDT recording this SDK reads (SDK .csv/.c3d or Studio export)")


def _median_rate(t: Sequence[float]) -> float:
    np = _numpy()
    steps = np.diff(np.asarray(t, dtype=float))
    steps = steps[steps > 0]
    return float(1.0 / np.median(steps)) if steps.size else 0.0


# ----- plate placement ----------------------------------------------------------------------------------------

@dataclass
class PlatePlacement:
    """Where one FDT plate lies in the camera's lab, in mm. centre_mm is the centre of the top surface; x_axis and
    y_axis are the lab directions of the plate's CoP x and y (vocabulary), x_axis x y_axis pointing down."""

    fdt_plate: int
    centre_mm: Array
    x_axis: Array
    y_axis: Array
    source: str
    orientation: str = "unresolved"
    markers: tuple[str, ...] = ()
    sides_mm: tuple[float, float] | None = None
    fit_rms_mm: float | None = None
    size_mm: tuple[float, float] = PLATE_SIZE_MM

    @property
    def down(self) -> Array:
        np = _numpy()
        return np.cross(self.x_axis, self.y_axis)

    def corners_mm(self) -> Array:
        """(4, 3) in C3D corner order: the reader's plate x runs from corner 2 to corner 1, y from 4 to 1, and its
        z (x cross y) points down, which is the FDT's wire frame (module docstring)."""
        np = _numpy()
        a, b = self.size_mm[0] / 2, self.size_mm[1] / 2
        c, x, y = self.centre_mm, self.x_axis, self.y_axis
        return np.array([c + a * x + b * y, c - a * x + b * y, c - a * x - b * y, c + a * x - b * y])

    def to_lab(self, x_m: Any, y_m: Any) -> Array:
        """Lab position (mm) of plate-frame CoP coordinates in m (arrays broadcast; result has a last axis of 3)."""
        np = _numpy()
        x = np.asarray(x_m, dtype=float)[..., None]
        y = np.asarray(y_m, dtype=float)[..., None]
        return self.centre_mm + 1000.0 * (x * self.x_axis + y * self.y_axis)

    def turned(self) -> PlatePlacement:
        """The same rectangle turned 180 degrees about the vertical: the other way the markers allow."""
        return replace(self, x_axis=-self.x_axis, y_axis=-self.y_axis)

    def to_dict(self) -> dict[str, Any]:
        return {
            "fdt_plate": self.fdt_plate, "source": self.source, "orientation": self.orientation,
            "markers": list(self.markers), "centre_mm": _round(self.centre_mm), "x_axis": _round(self.x_axis, 5),
            "y_axis": _round(self.y_axis, 5), "sides_mm": None if self.sides_mm is None else _round(self.sides_mm),
            "fit_rms_mm": None if self.fit_rms_mm is None else round(self.fit_rms_mm, 2),
            "corners_mm": [_round(c) for c in self.corners_mm()],
        }


def _round(values: Any, digits: int = 2) -> list[float]:
    np = _numpy()
    return [round(float(v), digits) for v in np.asarray(values, dtype=float).ravel()]


@dataclass
class _Rectangle:
    markers: tuple[str, ...]
    centre: Array  # centre of the four marker centres
    short_axis: Array
    long_axis: Array
    normal: Array
    sides: tuple[float, float]  # short, long (mm), between marker centres
    fit_rms: float  # markers against a perfect rectangle of those sides (mm)
    score: float = 0.0

    def inside(self, points: Array, margin: float = 30.0) -> Array:
        np = _numpy()
        rel = points - self.centre
        u = np.abs(rel @ self.short_axis)
        v = np.abs(rel @ self.long_axis)
        return (u <= self.sides[0] / 2 + margin) & (v <= self.sides[1] / 2 + margin)


def _fit_rectangle(names: Sequence[str], points: Array) -> _Rectangle:
    """The rectangle through four points: for a rectangle's corners the covariance is diagonal along the sides with
    the half sides squared on the diagonal, so an SVD gives the axes and side lengths in closed form."""
    np = _numpy()
    centre = points.mean(axis=0)
    rel = points - centre
    _, singular, vt = np.linalg.svd(rel)
    long_axis, short_axis, normal = vt[0], vt[1], vt[2]
    long_side, short_side = float(singular[0]), float(singular[1])  # 2*sqrt(4*(b^2))/2 = 2b: the full side
    template = np.array([[su * short_side / 2, sv * long_side / 2] for su in (-1, 1) for sv in (-1, 1)])
    planar = np.stack([rel @ short_axis, rel @ long_axis], axis=1)
    errors = []
    for p, q in zip(planar, rel @ normal):
        nearest = np.min(np.linalg.norm(template - p, axis=1))
        errors.append(nearest ** 2 + q ** 2)
    return _Rectangle(tuple(names), centre, short_axis, long_axis, normal, (short_side, long_side),
                      float(math.sqrt(sum(errors) / 4)))


def _median_position(points: Array, min_fraction: float = 0.1) -> Array | None:
    np = _numpy()
    valid = ~np.isnan(points[:, 0])
    if valid.sum() < max(3, min_fraction * len(points)):
        return None
    return np.median(points[valid], axis=0)


def _still_markers(camera: CameraTake, exclude: set[str]) -> dict[str, Array]:
    """Markers that stay put through the take (95 % of frames within 3 mm of their median, seen in half of them)."""
    np = _numpy()
    still = {}
    for k, label in enumerate(camera.labels):
        if label in exclude or label in camera.virtual:
            continue
        track = camera.points_mm[:, k]
        valid = ~np.isnan(track[:, 0])
        if valid.sum() < max(5, 0.5 * camera.frames):
            continue
        median = np.median(track[valid], axis=0)
        if np.percentile(np.linalg.norm(track[valid] - median, axis=1), 95) <= 3.0:
            still[label] = median
    return still


def find_plate_rectangles(camera: CameraTake, *, size_mm: tuple[float, float] = PLATE_SIZE_MM,
                          exclude: Sequence[str] = ()) -> list[_Rectangle]:
    """Groups of four still markers that form a plate-sized rectangle, best first, no marker used twice.

    Two pairs of markers whose distances match the plate's diagonal and that share a midpoint are the diagonals of
    a rectangle; its sides must then match the plate's within 40 mm (markers set in from the corners shrink it)."""
    np = _numpy()
    still = _still_markers(camera, set(exclude))
    names = list(still)
    if len(names) < 4:
        return []
    pos = np.array([still[n] for n in names])
    short, long = size_mm
    diagonal = math.hypot(short, long)
    dist = np.linalg.norm(pos[:, None] - pos[None], axis=2)
    pairs = [(i, j) for i in range(len(names)) for j in range(i + 1, len(names)) if abs(dist[i, j] - diagonal) <= 50]
    found: list[_Rectangle] = []
    for n, (i, j) in enumerate(pairs):
        for k, l in pairs[n + 1:]:
            if len({i, j, k, l}) < 4:
                continue
            if np.linalg.norm((pos[i] + pos[j]) / 2 - (pos[k] + pos[l]) / 2) > 10 or abs(dist[i, j] - dist[k, l]) > 10:
                continue
            rect = _fit_rectangle([names[i], names[k], names[j], names[l]], pos[[i, k, j, l]])
            s, g = rect.sides
            if abs(s - short) > 40 or abs(g - long) > 40:
                continue
            rect.score = abs(s - short) + abs(g - long) + rect.fit_rms
            found.append(rect)
    found.sort(key=lambda r: r.score)
    chosen: list[_Rectangle] = []
    for rect in found:
        if not set(rect.markers) & {m for c in chosen for m in c.markers}:
            chosen.append(rect)
    return chosen


def _rectangle_from_names(camera: CameraTake, names: Sequence[str]) -> _Rectangle:
    np = _numpy()
    if len(names) != 4:
        raise MergeError(f"a plate needs four corner markers, got {len(names)}: {list(names)}")
    points = []
    for name in names:
        position = _median_position(camera.points_mm[:, camera.index(name)])
        if position is None:
            raise MergeError(f"corner marker {name!r} is missing in most frames")
        points.append(position)
    return _fit_rectangle([camera.labels[camera.index(n)] for n in names], np.array(points))


def _lab_down(camera: CameraTake, floor: Sequence[_Rectangle], lab_up: str, notes: list[str]) -> Array:
    """Down in the lab. Given (lab_up 'z', '-y', ...), or the floor plane's normal on the side away from the other
    markers: a body, a rod, anything not on the floor stands above it."""
    np = _numpy()
    if lab_up != "auto":
        match = re.fullmatch(r"([+-]?)([xyz])", lab_up.strip().lower())
        if not match:
            raise MergeError(f"lab_up must be auto, x, y, z, -x, -y or -z, got {lab_up!r}")
        up = np.eye(3)["xyz".index(match.group(2))] * (-1.0 if match.group(1) == "-" else 1.0)
        return -up
    if not floor:
        notes.append("no corner markers in this take: 'up' is the lab's +z")
        return np.array([0.0, 0.0, -1.0])
    corner_points = np.array([r.centre + s * r.short_axis * r.sides[0] / 2 + t * r.long_axis * r.sides[1] / 2
                              for r in floor for s in (-1, 1) for t in (-1, 1)])
    centre = corner_points.mean(axis=0)
    normal = np.linalg.svd(corner_points - centre)[2][2]
    floor_names = {m for r in floor for m in r.markers}
    heights = []
    for k, label in enumerate(camera.labels):
        if label in floor_names or label in camera.virtual:
            continue
        position = _median_position(camera.points_mm[:, k])
        if position is not None:
            heights.append(float((position - centre) @ normal))
    if heights and abs(float(np.median(heights))) > 5.0:
        return -normal if float(np.median(heights)) > 0 else normal
    notes.append("no markers above the plates to tell up from down: 'up' is the side of the lab's +z")
    return normal if normal[2] < 0 else -normal


def _placement(rect: _Rectangle, plate: int, down: Array, marker_height_mm: float, sign: float,
               size_mm: tuple[float, float]) -> PlatePlacement:
    np = _numpy()
    x = rect.short_axis.copy()
    y = rect.long_axis.copy()
    if np.cross(x, y) @ down < 0:
        x = -x
    normal_down = np.cross(x, y)
    return PlatePlacement(fdt_plate=plate, centre_mm=rect.centre + marker_height_mm * normal_down, x_axis=sign * x,
                          y_axis=sign * y, source="markers", markers=rect.markers, sides_mm=rect.sides,
                          fit_rms_mm=rect.fit_rms, size_mm=size_mm)


# ----- taps ---------------------------------------------------------------------------------------------------

@dataclass
class ForceTap:
    """A press on one plate: onset on the FDT clock, CoP (m, plate frame) and mean loads over its middle."""

    fdt_plate: int
    t: float
    end_t: float
    peak_n: float
    fz_n: float
    cop_m: tuple[float, float]
    shear_n: tuple[float, float]


@dataclass
class MarkerTap:
    """The rod tip at rest on a plate: contact time on the camera clock, where it rested (mm, lab)."""

    t: float
    end_t: float
    position_mm: Array
    rectangle: int
    coarse: bool
    rod_mm: Array | None = None  # tip minus the rod's top marker while at rest, when the rod has one


def detect_force_taps(recording: Recording, *, threshold_n: float = 8.0, min_peak_n: float = 30.0,
                      min_s: float = 0.08, max_s: float = 4.0) -> list[ForceTap]:
    """Presses on an otherwise empty plate. A press is found where the load rises threshold_n (or 6 noise sigma)
    above its base; its onset is where it last left the base's own noise (3 sigma of the 130 ms before, at least
    0.5 N), interpolated between samples. A press that builds up slowly is timed late by the part of its rise
    hidden in that noise; the FDT's 50 Hz low-pass, when on, adds well under 1 ms at that level (computed,
    docs/25 section 25.3)."""
    np = _numpy()
    taps: list[ForceTap] = []
    t = np.asarray(recording.t, dtype=float)
    rate = recording.rate_hz or _median_rate(recording.t)
    for plate, ch in sorted(recording.plates.items()):
        fz = np.asarray(ch["fz"], dtype=float)
        if fz.size < 10 or np.all(np.isnan(fz)):
            continue
        clean = np.nan_to_num(fz, nan=np.nanmedian(fz))
        sigma = 1.4826 * float(np.median(np.abs(np.diff(clean)))) / math.sqrt(2)
        low = clean[clean <= np.percentile(clean, 50)]
        base = float(np.median(low))
        step = max(threshold_n, 6 * sigma)
        above = clean > base + step
        edges = np.flatnonzero(np.diff(above.astype(int)))
        starts = [e + 1 for e in edges if not above[e]]
        if above[0]:
            starts = [0] + starts
        for s in starts:
            if s == 0:
                continue
            e = s + int(np.argmax(~above[s:])) if not above[s:].all() else len(above)
            duration = t[min(e, len(t) - 1)] - t[s]
            if not min_s <= duration <= max_s:
                continue
            before = clean[max(0, s - int(0.15 * rate)):max(1, s - int(0.02 * rate))]
            local = float(np.median(before)) if before.size else base
            peak = float(clean[s:e].max())
            if peak - local < max(min_peak_n, 3 * step):
                continue
            noise = float(np.std(before)) if before.size >= 5 else sigma
            level = local + max(3 * noise, 0.5)
            k = s
            while k > 1 and clean[k - 1] > level:
                k -= 1
            a, b = clean[k - 1], clean[k]
            onset = t[k - 1] + (level - a) / (b - a) * (t[k] - t[k - 1]) if b > a else t[k]
            middle = slice(s + (e - s) // 4, e - (e - s) // 4)
            loaded = clean[middle] - local > 20.0
            fx = np.asarray(ch["fx"], dtype=float)[middle][loaded]
            fy = np.asarray(ch["fy"], dtype=float)[middle][loaded]
            fzm = np.asarray(ch["fz"], dtype=float)[middle][loaded]
            mx = np.asarray(ch["mx"], dtype=float)[middle][loaded]
            my = np.asarray(ch["my"], dtype=float)[middle][loaded]
            if fzm.size == 0:
                continue
            d = MOMENT_REFERENCE_DEPTH_M
            cop_x = float(np.median((-my - d * fx) / fzm))
            cop_y = float(np.median((-mx + d * fy) / fzm))
            taps.append(ForceTap(plate, float(onset), float(t[min(e, len(t) - 1)]), peak - local, float(np.median(fzm)),
                                 (cop_x, cop_y), (float(np.median(fx)), float(np.median(fy)))))
    return sorted(taps, key=lambda tap: tap.t)


def detect_marker_taps(camera: CameraTake, marker: str, rectangles: Sequence[_Rectangle], down: Array, *,
                       rod_top: str | None = None, still_mm_s: float = 30.0, min_s: float = 0.08) -> list[MarkerTap]:
    """The rod tip coming to rest on a plate. Contact: where the last frames of the approach, extended as a straight
    line, reach the height the tip rests at (the rod stops on steel within a frame, so the approach is close to
    straight just before contact). Falls back to the first frame at rest (coarse) when fewer than two approach
    frames were seen."""
    np = _numpy()
    if not rectangles:
        return []
    tip = camera.points_mm[:, camera.index(marker)]
    top = camera.points_mm[:, camera.index(rod_top)] if rod_top else None
    times = camera.times()
    rate = camera.rate_hz
    up = -down
    half = max(1, int(round(0.025 * rate)))
    shifted_a = np.vstack([np.full((half, 3), np.nan), tip[:-half]]) if len(tip) > half else np.full_like(tip, np.nan)
    shifted_b = np.vstack([tip[half:], np.full((half, 3), np.nan)]) if len(tip) > half else np.full_like(tip, np.nan)
    speed = np.linalg.norm(shifted_b - shifted_a, axis=1) / (2 * half / rate)
    which = np.full(len(tip), -1)
    height = np.full(len(tip), np.nan)
    for r, rect in enumerate(rectangles):
        inside = rect.inside(np.nan_to_num(tip, nan=1e12)) & (which < 0)
        which[inside] = r
        height[inside] = (tip[inside] - rect.centre) @ up
    rest = (speed < still_mm_s) & (which >= 0) & (height > -60) & (height < 80)
    taps: list[MarkerTap] = []
    k = 0
    n = len(tip)
    while k < n:
        if not rest[k]:
            k += 1
            continue
        start = k
        while k < n and rest[k] and which[k] == which[start]:
            k += 1
        stop = k
        if (stop - start) / rate < min_s:
            continue
        h_rest = float(np.median(height[start:stop]))
        if not np.all(np.isfinite(height[start:stop])):
            continue
        # The approach: frames before the rest whose height lies 2 to 40 mm above it, contiguous back from the rest.
        approach: list[int] = []
        j = start - 1
        while j >= 0 and len(approach) < 3 and np.isfinite(height[j]) and height[j] <= h_rest + 40:
            if height[j] >= h_rest + 2:
                approach.append(j)
            elif approach:
                break
            j -= 1
        coarse = True
        contact = float(times[start])
        if len(approach) >= 2:
            ts = times[approach]
            hs = height[approach]
            slope, intercept = np.polyfit(ts, hs, 1)
            if slope < -20.0:  # mm/s, descending
                estimate = (h_rest - intercept) / slope
                if times[approach[0]] - 0.5 / rate <= estimate <= times[start] + 1.0 / rate:
                    contact, coarse = float(estimate), False
        position = np.median(tip[start:stop], axis=0)
        rod = None
        if top is not None:
            top_position = _median_position(top[start:stop], 0.5)
            if top_position is not None:
                rod = position - top_position
        taps.append(MarkerTap(contact, float(times[stop - 1]), position, int(which[start]), coarse, rod))
    return taps


# ----- time ---------------------------------------------------------------------------------------------------

@dataclass
class TimeFit:
    """camera time = t_fdt + offset_s + drift * (t_fdt - reference_s) (sync.Alignment with the camera as 'other')."""

    method: str
    alignment: Alignment
    residual_ms: float | None = None
    uncertainty_ms: float | None = None
    drift_fitted: bool = False
    drift_uncertainty_ppm: float | None = None
    trigger_latency_ms: float | None = None  # XINGYING's trigger after the camera's frame 0, by this alignment
    notes: list[str] = field(default_factory=list)
    checks: list[str] = field(default_factory=list)  # other methods and taps against this one

    def to_camera(self, t_fdt: Any) -> Any:
        a = self.alignment
        return t_fdt + a.offset_s + a.drift_ppm * 1e-6 * (t_fdt - a.reference_s)

    def to_fdt(self, t_camera: Any) -> Any:
        a = self.alignment
        return (t_camera - a.offset_s + a.drift_ppm * 1e-6 * a.reference_s) / (1 + a.drift_ppm * 1e-6)

    def to_dict(self) -> dict[str, Any]:
        a = self.alignment
        return {"method": self.method, "offset_s": round(a.offset_s, 7), "drift_ppm": round(a.drift_ppm, 2),
                "reference_s": round(a.reference_s, 6), "drift_fitted": self.drift_fitted,
                "drift_uncertainty_ppm": None if self.drift_uncertainty_ppm is None else round(self.drift_uncertainty_ppm, 1),
                "residual_ms": None if self.residual_ms is None else round(self.residual_ms, 3),
                "uncertainty_ms": None if self.uncertainty_ms is None else round(self.uncertainty_ms, 3),
                "pairs": a.pairs, "notes": list(self.notes), "cross_checks": list(self.checks),
                "trigger_latency_ms": None if self.trigger_latency_ms is None else round(self.trigger_latency_ms, 2)}


def _constant(method: str, offset: float, reference: float, notes: list[str], *, residual_ms: float | None = None,
              uncertainty_ms: float | None = None, pairs: int = 0) -> TimeFit:
    return TimeFit(method, Alignment(offset, 0.0, reference, (residual_ms or 0.0) / 1000, pairs, 0),
                   residual_ms=residual_ms, uncertainty_ms=uncertainty_ms, notes=notes)


def _fit_pairs(method: str, pairs: Sequence[tuple[float, float]], notes: list[str], *,
               min_pairs: int = DRIFT_MIN_PAIRS, min_span_s: float = DRIFT_MIN_SPAN_S) -> TimeFit:
    """A line through (t_fdt, t_camera - t_fdt) pairs; drift only with enough pairs over a long enough span.
    Uncertainties are 95 % intervals (2 standard errors) from the pairs' own scatter."""
    span = max(p[0] for p in pairs) - min(p[0] for p in pairs)
    points = [(t, c - t) for t, c in pairs]
    drift_error = None
    if len(pairs) >= min_pairs and span >= min_span_s:
        reference, offset, slope, residual = _line(points)
        fitted = True
        sxx = sum((t - reference) ** 2 for t, _ in points)
        dof = max(1, len(pairs) - 2)
        drift_error = 2 * residual * math.sqrt(len(pairs) / dof) / math.sqrt(sxx) * 1e6 if sxx > 0 else None
    else:
        reference = sum(t for t, _ in points) / len(points)
        offset = sum(d for _, d in points) / len(points)
        slope = 0.0
        residual = math.sqrt(sum((d - offset) ** 2 for _, d in points) / len(points))
        fitted = False
        notes.append(f"drift not fitted (needs {min_pairs} matches over {min_span_s:g} s)")
    dof = max(1, len(pairs) - (2 if fitted else 1))
    sigma = residual * math.sqrt(len(pairs) / dof)
    uncertainty = 2 * sigma / math.sqrt(len(pairs)) * 1000 if len(pairs) > 1 else None
    return TimeFit(method, Alignment(offset, slope * 1e6, reference, residual, len(pairs), 0), residual * 1000,
                   uncertainty, fitted, drift_error, notes)


def _fit_edges(fdt: FdtTake, camera: CameraTake, edge_event: str, edge_delay_s: float) -> TimeFit | None:
    np = _numpy()
    edges = sorted(e.t for e in fdt.recording.events if e.name == edge_event)
    if not edges:
        return None
    period = 1.0 / camera.rate_hz
    intervals = np.diff(edges)
    capture_frames = camera.first_frame + camera.frames
    notes: list[str] = []
    if len(edges) >= 10 and abs(float(np.median(intervals)) / period - 1) < 0.02:
        # One pulse per camera frame: the first edge is frame 0 of the capture; a missed edge skips its frame.
        index = np.round((np.asarray(edges) - edges[0]) / period).astype(int)
        if abs(int(index[-1]) + 1 - capture_frames) > 2:
            notes.append(f"the pulse train spans {int(index[-1]) + 1} frames, the capture {capture_frames}: if the "
                         "camera's sync output runs outside the recording, its first edge is not frame 0")
        pairs = [(t, k * period + edge_delay_s) for t, k in zip(edges, index)]
        fit = _fit_pairs("edges", pairs, notes, min_pairs=10, min_span_s=1.0)
        fit.notes.append(f"{len(edges)} {edge_event} edges, one per camera frame")
        return fit
    notes.append(f"the first {edge_event} edge is the camera's frame 0 (its sync output at capture start)")
    if edge_delay_s:
        notes.append(f"camera sync output delay {edge_delay_s * 1000:g} ms, as given")
    else:
        notes.append("the camera's sync output delay is taken as 0: not measured")
    if len(edges) > 1:
        notes.append(f"{len(edges) - 1} later {edge_event} edge(s) not used")
    return _constant("edges", edge_delay_s - edges[0], edges[0], notes, pairs=1)


def _fit_trigger(fdt: FdtTake, camera: CameraTake, latency_s: float | None, latency_note: str) -> TimeFit | None:
    if fdt.trigger_start_s is None:
        return None
    notes = ["XINGYING's CaptureStart, as nokov-record mapped its arrival onto the FDT clock, is the camera's frame 0"]
    if latency_s is None:
        notes.append("the trigger's network and start delay is not measured: take-level alignment only")
    else:
        notes.append(f"corrected by {latency_s * 1000:.1f} ms, {latency_note}; its take-to-take variation is not measured")
    offset = -fdt.trigger_start_s + (latency_s or 0.0)
    fit = _constant("trigger", offset, fdt.trigger_start_s, notes)
    if fdt.trigger_stop_s is not None and camera.first_frame == 0:
        span = fdt.trigger_stop_s - fdt.trigger_start_s
        fit.notes.append(f"stop check: the triggers span {span:.3f} s, the camera file {camera.frames / camera.rate_hz:.3f} s")
    return fit


def _match(force: Sequence[ForceTap], marks: Sequence[MarkerTap], to_camera: Any,
           tolerance: float) -> list[tuple[ForceTap, MarkerTap]]:
    """Nearest-in-time pairs within tolerance, each tap used once."""
    used: set[int] = set()
    pairs = []
    for tap in force:
        target = to_camera(tap.t)
        best, gap = None, tolerance
        for j, mark in enumerate(marks):
            if j not in used and abs(mark.t - target) <= gap:
                best, gap = j, abs(mark.t - target)
        if best is not None:
            used.add(best)
            pairs.append((tap, marks[best]))
    return pairs


def _distance_mismatch(pairs: Sequence[tuple[ForceTap, MarkerTap]]) -> float:
    """How far the taps' spacing on each plate disagrees between CoP and rod tip (mm rms). Distances do not depend
    on which way round a plate lies, so this ranks time offsets before the orientation is known."""
    np = _numpy()
    errors = []
    for i, (fa, ma) in enumerate(pairs):
        for fb, mb in pairs[i + 1:]:
            if fa.fdt_plate != fb.fdt_plate:
                continue
            cop = 1000 * math.dist(fa.cop_m, fb.cop_m)
            errors.append((cop - float(np.linalg.norm(ma.position_mm - mb.position_mm))) ** 2)
    return math.sqrt(sum(errors) / len(errors)) if errors else math.inf


def _fit_taps(force: Sequence[ForceTap], marks: Sequence[MarkerTap],
              prior: TimeFit | None) -> tuple[TimeFit, list[tuple[ForceTap, MarkerTap]]] | None:
    np = _numpy()
    if len(force) < TAP_MIN_PAIRS or len(marks) < TAP_MIN_PAIRS:
        return None
    candidates = sorted({m.t - f.t for f in force for m in marks})
    if prior is not None:
        guess = prior.alignment.offset_s
        candidates = [c for c in candidates if abs(c - guess) <= 1.0]
    best: tuple[int, float, float] | None = None
    chosen = 0.0
    for offset in candidates:
        pairs = _match(force, marks, lambda t, o=offset: t + o, TAP_SEARCH_TOLERANCE_S)
        if len(pairs) < TAP_MIN_PAIRS:
            continue
        spread = float(np.std([m.t - f.t for f, m in pairs]))
        key = (len(pairs), -_distance_mismatch(pairs), -spread)
        if best is None or key > best:
            best, chosen = key, offset
    if best is None:
        return None
    pairs = _match(force, marks, lambda t: t + chosen, TAP_SEARCH_TOLERANCE_S)
    fit = _fit_pairs("taps", [(f.t, m.t) for f, m in pairs], [])
    tolerance = max(0.010, 5 * (fit.residual_ms or 0) / 1000)
    pairs = _match(force, marks, fit.to_camera, tolerance)
    if len(pairs) < TAP_MIN_PAIRS:
        return None
    fit = _fit_pairs("taps", [(f.t, m.t) for f, m in pairs], [])
    fit.notes.append(f"{len(pairs)} taps seen by both: rod tip contact (camera) against load onset (FDT)")
    fit.notes.append("uncertainty: 95 % interval of the fit from this take's scatter; delays common to every tap "
                     "(the FDT's low-pass while on, camera exposure timing) are not in it")
    if any(m.coarse for _, m in pairs):
        fit.notes.append(f"{sum(m.coarse for _, m in pairs)} tap(s) timed by frame (approach not seen)")
    return fit, pairs


def _fit_offset(fdt: FdtTake, camera: CameraTake, fdt_start_ms: float) -> TimeFit:
    first = fdt.recording.t[0]
    offset = camera.first_frame / camera.rate_hz + fdt_start_ms / 1000 - first
    return _constant("offset", offset, first, [f"given by hand: the FDT's first sample at {fdt_start_ms:g} ms "
                                               "after the camera file's first frame"])


def _drift_allowance(fit: TimeFit, fdt: FdtTake) -> tuple[str, float] | None:
    if fit.drift_fitted:
        return None
    t = fdt.recording.t
    far = max(abs(t[0] - fit.alignment.reference_s), abs(t[-1] - fit.alignment.reference_s))
    off_ms = far * REFERENCE_DRIFT_PPM * 1e-3
    if far < 1.0:
        return None
    return (f"clocks not compared for drift: at {REFERENCE_DRIFT_PPM:g} ppm (the difference measured between an FDT "
            f"and a phone) this take's far end would be {off_ms:.1f} ms off"), off_ms


# ----- resampling and channels --------------------------------------------------------------------------------

def _uniform(recording: Recording, plates: Sequence[int]) -> tuple[float, float, Array]:
    """The recording on its own uniform grid: (t0, rate, values (plates, 6, n)) with NaN where no sample exists."""
    np = _numpy()
    t = np.asarray(recording.t, dtype=float)
    rate = float(recording.rate_hz or _median_rate(recording.t))
    index = np.round((t - t[0]) * rate).astype(int)
    values = np.full((len(plates), 6, int(index[-1]) + 1), np.nan)
    for p, plate in enumerate(plates):
        for c, name in enumerate(CHANNELS):
            values[p, c, index] = np.asarray(recording.plates[plate][name], dtype=float)
    return float(t[0]), rate, values


def _fill_runs(values: Array) -> list[tuple[int, int]]:
    """Linear fill of NaN runs inside a channel set (plates, 6, n), in place. Returns the filled runs [a, b)."""
    np = _numpy()
    missing = np.isnan(values).any(axis=(0, 1))
    runs = []
    k = 0
    n = missing.size
    while k < n:
        if not missing[k]:
            k += 1
            continue
        a = k
        while k < n and missing[k]:
            k += 1
        runs.append((a, k))
    good = np.flatnonzero(~missing)
    if good.size >= 2:
        for p in range(values.shape[0]):
            for c in range(6):
                values[p, c, missing] = np.interp(np.flatnonzero(missing), good, values[p, c, good])
    return [(a, b) for a, b in runs if a > 0 and b < n]


def _lanczos(values: Array, positions: Array, ratio: float, lobes: int = 6) -> tuple[Array, Array]:
    """Band-limited interpolation of uniform samples (rows of values) at fractional sample positions.

    A Lanczos window of 6 lobes: a sine up to 150 Hz sampled at 1,000 or 2,000 samples/s comes out within 0.25 % of
    its amplitude, 0.4 % at 200 Hz (computed for targets from 600 to 1,200 samples/s; 3 lobes gave 1.2 %). When the
    target rate is lower (ratio = target / source < 1) the kernel is widened by 1/ratio, a low pass at the target's
    Nyquist frequency, so nothing folds back. Weights are renormalised where the kernel runs off the data or over a
    NaN. Returns (rows at positions, coverage), coverage False outside the data."""
    np = _numpy()
    scale = min(1.0, ratio)
    reach = int(math.ceil(lobes / scale))
    n = values.shape[-1]
    base = np.floor(positions).astype(int)
    out = np.zeros(values.shape[:-1] + positions.shape)
    weight_sum = np.zeros(values.shape[:-1] + positions.shape)
    for k in range(-reach + 1, reach + 1):
        idx = base + k
        x = (positions - idx) * scale
        w = np.where(np.abs(x) < lobes, np.sinc(x) * np.sinc(x / lobes), 0.0)
        ok = (idx >= 0) & (idx < n)
        sample = values[..., np.clip(idx, 0, n - 1)]
        valid = ok & ~np.isnan(sample)
        w_full = np.where(valid, w, 0.0)
        out += w_full * np.nan_to_num(sample)
        weight_sum += w_full
    covered = (positions >= 0) & (positions <= n - 1)
    with np.errstate(invalid="ignore", divide="ignore"):
        result = np.where(np.abs(weight_sum) > 1e-6, out / weight_sum, np.nan)
    return result, covered


def _local_channels(vocab: Array, mm_per_unit: float) -> Array:
    """Vocabulary (6, n: N and N*m about the reference 30 mm down) to the reader's plate frame: wire axes (z down),
    ground reaction (the force the plate exerts on the subject), moments about the top surface in N*(file unit)."""
    np = _numpy()
    fx, fy, fz, mx, my, mz = vocab
    d = MOMENT_REFERENCE_DEPTH_M
    wire = (fx, -fy, fz, -mx, my, mz)
    k = 1000.0 / mm_per_unit
    return np.array([-wire[0], -wire[1], -wire[2], -(wire[3] - d * wire[1]) * k, -(wire[4] + d * wire[0]) * k,
                     -wire[5] * k])


# ----- report -------------------------------------------------------------------------------------------------

@dataclass
class MergeReport:
    """What merge_c3d did and found. verdict: PASS, PASS_WITH_WARNINGS or REJECTED (errors say why)."""

    verdict: str = "REJECTED"
    output: dict[str, Any] = field(default_factory=dict)
    camera: dict[str, Any] = field(default_factory=dict)
    fdt: dict[str, Any] = field(default_factory=dict)
    time: dict[str, Any] = field(default_factory=dict)
    plates: list[dict[str, Any]] = field(default_factory=list)
    taps: list[dict[str, Any]] = field(default_factory=list)
    checks: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    repairs: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def decide(self) -> str:
        self.verdict = "REJECTED" if self.errors else "PASS_WITH_WARNINGS" if self.warnings or self.repairs else "PASS"
        return self.verdict

    def to_dict(self) -> dict[str, Any]:
        from . import __version__

        return {"format": REPORT_FORMAT, "sdk_version": __version__, "verdict": self.verdict, "output": self.output,
                "camera": self.camera, "fdt": self.fdt, "time": self.time, "plates": self.plates, "taps": self.taps,
                "checks": self.checks, "warnings": self.warnings, "errors": self.errors, "repairs": self.repairs,
                "notes": self.notes}

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, ensure_ascii=False, default=_json_default)

    def text(self) -> str:
        """A short account for a terminal."""
        lines = [f"Verdict  {self.verdict}" + (f" -> {self.output['file']}" if self.output.get("file") else "")]
        cam = self.camera
        if cam:
            analog = (f"{cam.get('analog_channels')} analog channels at {cam.get('analog_rate_hz'):g} Hz"
                      if cam.get("analog_channels") else "no analog channels")
            lines.append(f"Camera   {cam.get('frames')} frames at {cam.get('rate_hz'):g} Hz, {cam.get('markers')} markers, "
                         f"{analog}, {cam.get('force_plates')} plate(s) already in the file")
        if self.fdt:
            written = (f", written at {self.output['analog_rate_hz']:g} Hz ({self.output.get('samples_per_frame')} per "
                       f"camera frame)" if self.output.get("analog_rate_hz") else "")
            lines.append(f"FDT      plates {self.fdt.get('plates')} at {self.fdt.get('rate_hz'):g} Hz, "
                         f"{self.fdt.get('duration_s')} s ({self.fdt.get('source')}){written}")
        if self.time:
            tm = self.time
            line = f"Time     {tm['method']}: offset {tm['offset_s']:.4f} s, drift {tm['drift_ppm']:g} ppm"
            line += f" +/-{tm['drift_uncertainty_ppm']:g}" if tm.get("drift_uncertainty_ppm") is not None else ""
            line += "" if tm["drift_fitted"] else " (not fitted)"
            if tm.get("residual_ms") is not None and tm.get("pairs", 0) > 1:
                line += f", residual {tm['residual_ms']:.2f} ms rms over {tm['pairs']}"
            if tm.get("uncertainty_ms") is not None:
                line += f", +/-{tm['uncertainty_ms']:.2f} ms (95 %, statistical)"
            lines.append(line)
            for check in tm.get("cross_checks", []):
                lines.append(f"         check: {check}")
        for plate in self.plates:
            target = f" -> C3D plate {plate['c3d_plate']}" if plate.get("c3d_plate") else ""
            line = f"Plate {plate['fdt_plate']}{target}: placed from {plate['source']}"
            if plate.get("markers"):
                line += f" ({' '.join(plate['markers'])})"
            line += f", orientation from {plate['orientation']}"
            if plate.get("cop_tip_rms_mm") is not None:
                line += (f"; CoP vs rod tip {plate['cop_tip_rms_mm']:.1f} mm rms, max {plate['cop_tip_max_mm']:.1f} mm "
                         f"over {plate['taps']} tap(s)")
            lines.append(line)
            if plate.get("shear_check"):
                lines.append(f"         shear: {plate['shear_check']['summary']}")
        if self.checks:
            lines.append("Checks   " + "; ".join(f"{k} {v}" for k, v in self.checks.items() if not isinstance(v, dict)))
        lines += [f"Repair   {r}" for r in self.repairs]
        lines += [f"Warning  {w}" for w in self.warnings]
        lines += [f"Error    {e}" for e in self.errors]
        lines += [f"Note     {n}" for n in self.notes]
        return "\n".join(lines)


def _json_default(value: Any) -> Any:
    np = _numpy()
    if isinstance(value, _numpy().ndarray):
        return value.tolist()
    if isinstance(value, (np.floating, np.integer)):
        return value.item()
    raise TypeError(f"not JSON serialisable: {type(value).__name__}")


# ----- setup files --------------------------------------------------------------------------------------------

def load_setup(path: str | Path) -> dict[str, Any]:
    setup = json.loads(Path(path).read_text(encoding="utf-8"))
    if setup.get("format") != SETUP_FORMAT:
        raise MergeError(f"{Path(path).name} is not a plate setup ({SETUP_FORMAT})")
    return setup


def _setup_placements(setup: Mapping[str, Any]) -> dict[int, PlatePlacement]:
    """The plates of a setup file, refused unless each has a centre and two unit axes at right angles."""
    np = _numpy()
    out = {}
    try:
        for item in setup.get("plates", []):
            plate = int(item["fdt_plate"])
            centre, x_axis, y_axis = (np.asarray(item[key], dtype=float) for key in ("centre_mm", "x_axis", "y_axis"))
            vectors_ok = all(v.shape == (3,) and np.all(np.isfinite(v)) for v in (centre, x_axis, y_axis))
            if not vectors_ok or abs(np.linalg.norm(x_axis) - 1) > 0.01 or abs(np.linalg.norm(y_axis) - 1) > 0.01 \
                    or abs(float(x_axis @ y_axis)) > 0.02:
                raise MergeError(f"the setup's plate {plate} has no valid frame: its x and y axes must be unit "
                                 "vectors at right angles (a setup saved by merge-c3d has them)")
            out[plate] = PlatePlacement(
                fdt_plate=plate, centre_mm=centre, x_axis=x_axis, y_axis=y_axis, source="setup", orientation="setup",
                markers=tuple(item.get("markers", ())),
                size_mm=tuple(setup.get("plate_size_mm", PLATE_SIZE_MM)))  # type: ignore[arg-type]
    except (KeyError, TypeError, ValueError) as error:
        if isinstance(error, MergeError):
            raise
        raise MergeError("the plate setup is not one saved by merge-c3d: each plate needs fdt_plate, centre_mm, "
                         "x_axis and y_axis") from None
    return out


def _make_setup(placements: Sequence[PlatePlacement], report: MergeReport, marker_height_mm: float,
                latency_ms: float | None) -> dict[str, Any]:
    from . import __version__

    by_plate = {p["fdt_plate"]: p for p in report.plates}
    return {
        "format": SETUP_FORMAT,
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sdk_version": __version__,
        "point_units": "mm",
        "marker_height_mm": marker_height_mm,
        "plate_size_mm": list(placements[0].size_mm) if placements else list(PLATE_SIZE_MM),
        "plates": [{
            "fdt_plate": p.fdt_plate, "centre_mm": p.centre_mm.tolist(), "x_axis": p.x_axis.tolist(),
            "y_axis": p.y_axis.tolist(), "markers": list(p.markers), "orientation_from": p.orientation,
            "cop_tip_rms_mm": by_plate.get(p.fdt_plate, {}).get("cop_tip_rms_mm"),
            "taps": by_plate.get(p.fdt_plate, {}).get("taps", 0),
        } for p in placements],
        "trigger_latency_ms": latency_ms,
        "evidence": {"camera_sha256": report.camera.get("sha256"), "fdt_sha256": report.fdt.get("sha256"),
                     "time_method": report.time.get("method"), "verdict": report.verdict},
    }


# ----- writing ------------------------------------------------------------------------------------------------

def _ascii(text: str) -> str:
    text = text.replace("µ", "u").replace("μ", "u").replace("°", "deg")
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")


_C3D_DIMENSION: Final = 255  # a C3D dimension is one byte: longer lists continue in LABELS2, UNITS2, ...


def _full(group: Mapping[str, Any], key: str) -> list[Any]:
    """KEY, KEY2, KEY3 ... as one list."""
    np = _numpy()
    values: list[Any] = []
    for name in [key] + [f"{key}{n}" for n in range(2, 100)]:
        if name not in group:
            break
        values += list(np.asarray(group[name]["value"]).ravel()) if not isinstance(group[name]["value"], list) \
            else list(group[name]["value"])
    return values


def _put(c3d: Any, group_name: str, key: str, values: Sequence[Any], kind: str) -> None:
    """Write a list back as KEY, KEY2 ... of at most 255 entries each (kind: 'str', 'float' or 'int')."""
    np = _numpy()
    group = c3d["parameters"][group_name]
    chunks = [list(values[i:i + _C3D_DIMENSION]) for i in range(0, len(values), _C3D_DIMENSION)] or [[]]
    for n, chunk in enumerate(chunks):
        name = key if n == 0 else f"{key}{n + 1}"
        if kind == "str":
            value: Any = [str(v) for v in chunk]
        elif kind == "float":
            value = np.asarray(chunk, dtype=float)
        else:
            value = np.asarray(chunk, dtype=int)
        if name in group:
            group[name]["value"] = value
        elif kind == "int":
            _int_parameter(c3d, group_name, name, [int(v) for v in chunk])
        else:
            c3d.add_parameter(group_name, name, value if kind == "str" else value.astype(float))


def _clean_strings(values: Sequence[Any], length: int | None, name: str, repairs: list[str]) -> list[str]:
    """Strings ezc3d can write back: undecodable bytes read as Latin-1 then folded to ASCII, and exactly
    `length` entries when they must match a count."""
    fixed = []
    changed = False
    for value in values:
        text = value if isinstance(value, str) else str(value)
        if any(0xDC80 <= ord(ch) <= 0xDCFF for ch in text):
            text = text.encode("utf-8", "surrogateescape").decode("latin-1")
        clean = _ascii(text)
        changed |= clean != value
        fixed.append(clean)
    if changed:
        repairs.append(f"{name}: characters outside ASCII written as ASCII ('\u00b5' as 'u', '\u00b2' as '2')")
    if length is not None and len(fixed) != length:
        repairs.append(f"{name} had {len(fixed)} entries for {length}: " + ("cut to fit" if len(fixed) > length else "padded"))
        fixed = (fixed + [""] * length)[:length]
    return fixed


def _numbers(values: Sequence[Any], length: int, fill: float) -> list[float]:
    values = [float(v) for v in values][:length]
    return values + [values[-1] if values else fill] * (length - len(values))


def _write_merged(camera: CameraTake, out: Path, placements: Sequence[PlatePlacement], local: Array,
                  merge_params: Callable[[], Mapping[str, Any]], analog_rate: float,
                  repairs: list[str]) -> tuple[int, list[int]]:
    """Append our channels and plates to the camera's own C3D object and write it. merge_params is called last, so
    the verdict it writes counts the repairs made here. Returns (first channel, 1-based; C3D plate numbers)."""
    np = _numpy()
    c3d = camera.c3d
    parameters = c3d["parameters"]
    analog = parameters["ANALOG"]
    point = parameters["POINT"]
    count_points = int(np.asarray(c3d["data"]["points"]).shape[1])
    for key in ("LABELS", "DESCRIPTIONS"):
        if key in point:
            _put(c3d, "POINT", key, _clean_strings(_full(point, key), count_points, f"POINT:{key}", repairs), "str")
    if "UNITS" in point:
        _put(c3d, "POINT", "UNITS", _clean_strings(_full(point, "UNITS"), None, "POINT:UNITS", repairs), "str")
    analogs = np.asarray(c3d["data"]["analogs"], dtype=float)
    existing = int(analogs.shape[1])
    if existing == 0:
        analog["RATE"]["value"] = [float(analog_rate)]
    plates = len(placements)
    platform = parameters.get("FORCE_PLATFORM", {})
    used = camera.force_plates
    channel = np.asarray(platform.get("CHANNEL", {}).get("value", np.zeros((6, 0))), dtype=int)
    channel = channel.reshape(-1, used) if used else np.zeros((6, 0), dtype=int)
    # A file whose plates point past its last channel (seen in a Vicon Workstation file) would read our channels
    # as its own: empty channels fill the gap first.
    pad = max(0, int(channel.max()) - existing) if channel.size else 0
    if pad:
        repairs.append(f"FORCE_PLATFORM:CHANNEL points at channel {existing + pad} of {existing}: {pad} empty channel(s) "
                       "added first, so that none of the file's own plates reads the FDT plates' channels")
    units_unit = "Nmm" if camera.mm_per_unit == 1.0 else "Nm" if camera.mm_per_unit == 1000.0 else "N*unit"
    new_labels = [f"Movetrics.empty{k + 1}" for k in range(pad)]
    new_units = [""] * pad
    new_descriptions = ["empty: the file's FORCE_PLATFORM:CHANNEL points here"] * pad
    for placement in placements:
        n = placement.fdt_plate
        for name in ("Fx", "Fy", "Fz", "Mx", "My", "Mz"):
            new_labels.append(f"Movetrics.{name}{n}")
            new_units.append("N" if name[0] == "F" else units_unit)
            new_descriptions.append(f"Movetrics plate {n} {name} ground reaction, plate frame (z down)")
    added = len(new_labels)
    for key, add in (("LABELS", new_labels), ("UNITS", new_units), ("DESCRIPTIONS", new_descriptions)):
        own = _clean_strings(_full(analog, key), existing, f"ANALOG:{key}", repairs) if key in analog else [""] * existing
        _put(c3d, "ANALOG", key, own + add, "str")
    if "SCALE" in analog or existing == 0:
        _put(c3d, "ANALOG", "SCALE", _numbers(_full(analog, "SCALE"), existing, 1.0) + [1.0] * added, "float")
    for key in ("OFFSET", "GAIN"):
        if key in analog:
            own = [int(v) for v in _numbers(_full(analog, key), existing, 0.0)]
            _put(c3d, "ANALOG", key, own + [0] * added, "int")
    new = np.concatenate([np.zeros((pad, local.shape[-1])), local.reshape(6 * plates, -1)])[None]
    c3d["data"]["analogs"] = np.concatenate([analogs, new], axis=1) if existing else new
    # FORCE_PLATFORM: our plates after the file's own; every per-plate parameter grows by our count.
    types = np.asarray(platform.get("TYPE", {}).get("value", []), dtype=int).ravel().tolist()[:used]
    rows = max(6, channel.shape[0])
    channels = np.zeros((rows, used + plates), dtype=int)
    channels[:channel.shape[0], :used] = channel
    corners = np.zeros((3, 4, used + plates))
    origin = np.zeros((3, used + plates))
    if used:
        corners[:, :, :used] = np.asarray(platform["CORNERS"]["value"], dtype=float).reshape(3, 4, used)
        origin[:, :used] = np.asarray(platform["ORIGIN"]["value"], dtype=float).reshape(3, used)
    for k, placement in enumerate(placements):
        channels[:6, used + k] = np.arange(existing + pad + 6 * k + 1, existing + pad + 6 * k + 7)
        corners[:, :, used + k] = (placement.corners_mm() / camera.mm_per_unit).T
    _int_parameter(c3d, "FORCE_PLATFORM", "USED", [used + plates])
    _int_parameter(c3d, "FORCE_PLATFORM", "TYPE", types + [2] * plates)
    _int_parameter(c3d, "FORCE_PLATFORM", "CHANNEL", channels.reshape(-1, order="F").tolist(), [rows, used + plates])
    if "ZERO" not in platform:
        _int_parameter(c3d, "FORCE_PLATFORM", "ZERO", [0, 0])
    c3d.add_parameter("FORCE_PLATFORM", "CORNERS", corners)
    c3d.add_parameter("FORCE_PLATFORM", "ORIGIN", origin)
    calibration = platform.get("CAL_MATRIX", {}).get("value")
    if calibration is not None:
        matrix = np.asarray(calibration, dtype=float)
        if matrix.ndim == 3 and matrix.shape[:2] == (6, 6) and matrix.shape[2] == used and used:
            identity = np.repeat(np.eye(6)[:, :, None], plates, axis=2)
            c3d.add_parameter("FORCE_PLATFORM", "CAL_MATRIX", np.concatenate([matrix, identity], axis=2))
    for key in list(platform):
        if key in ("USED", "TYPE", "CHANNEL", "ZERO", "CORNERS", "ORIGIN", "CAL_MATRIX", "__METADATA__"):
            continue
        value = platform[key].get("value")
        if isinstance(value, list) and len(value) == used and used:
            platform[key]["value"] = [_ascii(str(v)) for v in value] + [f"Movetrics {p.fdt_plate}" for p in placements]
            repairs.append(f"FORCE_PLATFORM:{key} extended with the FDT plates")
        elif isinstance(value, _numpy().ndarray) and value.ndim >= 1 and value.shape[-1] == used and used:
            extra = np.zeros(value.shape[:-1] + (plates,))
            if key == "ROTATION" and value.shape[:-1] == (3, 3):  # an old per-plate rotation: ours need none
                extra[:] = np.eye(3)[:, :, None]
            c3d.add_parameter("FORCE_PLATFORM", key, np.concatenate([value.astype(float), extra], axis=-1))
            repairs.append(f"FORCE_PLATFORM:{key} extended for the FDT plates ("
                           + ("identity" if key == "ROTATION" else "zeros") + ")")
    for name, value in merge_params().items():
        if isinstance(value, (list, tuple)) and value and all(isinstance(v, int) and not isinstance(v, bool) for v in value):
            _int_parameter(c3d, "MOVETRICS_MERGE", name, list(value))
        elif isinstance(value, (list, tuple)):
            c3d.add_parameter("MOVETRICS_MERGE", name, list(value))
        else:
            c3d.add_parameter("MOVETRICS_MERGE", name, [value])
    c3d.write(str(out))
    return existing + pad + 1, [used + k + 1 for k in range(plates)]


def _verify(camera: CameraTake, out: Path, placements: Sequence[PlatePlacement], local: Array,
            force: Array, cop: Array, loaded: Array, analog_before: Array,
            vendor_before: list[Array] | None, first_channel: int) -> tuple[dict[str, Any], list[str]]:
    """Read the written file back with ezc3d and compare everything it must keep and everything we added."""
    np = _numpy()
    import ezc3d

    problems: list[str] = []
    checks: dict[str, Any] = {}
    back = ezc3d.c3d(str(out), extract_forceplat_data=True)
    points = np.transpose(np.asarray(back["data"]["points"], dtype=float)[:3], (2, 1, 0)) * camera.mm_per_unit
    same_nan = np.array_equal(np.isnan(points), np.isnan(camera.points_mm))
    diff = float(np.nanmax(np.abs(points - camera.points_mm))) if points.size and same_nan else 0.0
    if not same_nan or diff > 1e-3 or points.shape != camera.points_mm.shape:
        problems.append(f"markers changed in the written file (largest difference {diff:.3g} mm)")
    checks["markers_unchanged"] = "yes" if not problems else "NO"
    analogs = np.asarray(back["data"]["analogs"][0], dtype=float)
    existing = analog_before.shape[0]
    if existing:
        delta = float(np.max(np.abs(analogs[:existing] - analog_before))) if analog_before.size else 0.0
        scale = float(np.max(np.abs(analog_before))) if analog_before.size else 0.0
        if delta > 1e-6 * max(1.0, scale):
            problems.append(f"the file's own analog channels changed (largest difference {delta:.3g})")
        checks["camera_analog_unchanged"] = "yes" if delta <= 1e-6 * max(1.0, scale) else "NO"
    first = first_channel - 1
    ours = analogs[first:first + local.shape[0] * 6].reshape(local.shape)
    channel_error = float(np.max(np.abs(ours - local))) if local.size else 0.0
    if channel_error > 1e-3 * max(1.0, float(np.max(np.abs(local)))):
        problems.append(f"the FDT plates' channels did not read back (largest difference {channel_error:.3g})")
    platforms = back["data"].get("platform", [])
    if vendor_before is not None and camera.force_plates:
        worst = 0.0
        for k, before in enumerate(vendor_before):
            after = np.asarray(platforms[k]["force"], dtype=float)
            if before.shape == after.shape and before.size:
                worst = max(worst, float(np.nanmax(np.abs(after - before))))
        if worst > 1e-3:
            problems.append(f"the file's own force platforms changed (largest force difference {worst:.3g} N)")
        checks["camera_plates_unchanged"] = "yes" if worst <= 1e-3 else "NO"
    force_error = cop_error = 0.0
    for k, placement in enumerate(placements):
        entry = platforms[camera.force_plates + k] if len(platforms) > camera.force_plates + k else None
        if entry is None:
            problems.append(f"ezc3d found no force platform for plate {placement.fdt_plate} in the written file")
            continue
        got_force = np.asarray(entry["force"], dtype=float)
        got_cop = np.asarray(entry["center_of_pressure"], dtype=float) * camera.mm_per_unit
        force_error = max(force_error, float(np.max(np.abs(got_force - force[k])))) if got_force.size else force_error
        mask = loaded[k]
        if mask.any():
            cop_error = max(cop_error, float(np.max(np.abs(got_cop[:, mask] - cop[k][:, mask]))))
    checks["readback_force_max_n"] = round(force_error, 4)
    checks["readback_cop_max_mm"] = round(cop_error, 4)
    if force_error > 0.1:
        problems.append(f"ezc3d reads the FDT plates' forces {force_error:.3g} N away from what was written")
    if cop_error > 0.1:
        problems.append(f"ezc3d puts the FDT plates' CoP {cop_error:.3g} mm away from the FDT's")
    return checks, problems


# ----- the merge ----------------------------------------------------------------------------------------------

def merge_c3d(camera: str | Path | CameraTake, fdt: str | Path | Recording | FdtTake, out: str | Path | None = None, *,
              setup: str | Path | Mapping[str, Any] | None = None,
              corners: Mapping[int, Sequence[str]] | None = None,
              marker_height_mm: float = 0.0,
              lab_up: str = "auto",
              align: str = "auto",
              fdt_start_ms: float | None = None,
              edge_event: str = "sync_in_rise",
              edge_delay_ms: float = 0.0,
              tap_marker: str | None = None,
              rod_top_marker: str | None = None,
              analog_rate_hz: float | None = None,
              plate_size_mm: tuple[float, float] = PLATE_SIZE_MM,
              fill_gaps: bool = False,
              save_setup: str | Path | None = None,
              report_path: str | Path | None = None,
              force: bool = False) -> MergeReport:
    """Add the FDT's plates to a camera C3D (module docstring). With out=None nothing is written: the report says
    what the merge would do. Raises MergeError (with .report) when the verdict is REJECTED,
    unless force=True, which writes anyway and keeps the errors in the report and the file.

    corners: {fdt_plate: [four marker names]} (any order); without it, still markers that form a plate-sized
    rectangle are used. marker_height_mm: how far the corner markers' centres sit above the top surface.
    align: auto (edges, then taps, then trigger; an fdt_start_ms always wins), edges, taps, trigger or offset.
    fdt_start_ms: the FDT's first sample in ms after the camera file's first frame (lines up by hand).
    setup: a file from save_setup (or its dict): plate positions and which way round they lie, from a take with taps.
    """
    report = MergeReport()
    out_path = Path(out) if out is not None else None
    try:
        result = _merge(report, camera, fdt, out_path, setup, corners, marker_height_mm, lab_up, align, fdt_start_ms,
                        edge_event, edge_delay_ms / 1000, tap_marker, rod_top_marker, analog_rate_hz, plate_size_mm,
                        fill_gaps, save_setup, force)
    except MergeError as error:
        if error.report is None:
            error.report = report
        if str(error) not in report.errors:
            report.errors.append(str(error))
        report.decide()
        if report_path:
            Path(report_path).write_text(report.to_json(), encoding="utf-8")
        raise
    if report_path:
        Path(report_path).write_text(result.to_json(), encoding="utf-8")
    return result


def _merge(report: MergeReport, camera_in: Any, fdt_in: Any, out: Path | None, setup_in: Any,
           corners: Mapping[int, Sequence[str]] | None, marker_height_mm: float, lab_up: str, align: str,
           fdt_start_ms: float | None, edge_event: str, edge_delay_s: float, tap_marker: str | None,
           rod_top_marker: str | None, analog_rate_hz: float | None, size_mm: tuple[float, float], fill_gaps: bool,
           save_setup: Any, force: bool) -> MergeReport:
    np = _numpy()
    if align not in TIME_METHODS:
        raise MergeError(f"align must be one of {', '.join(TIME_METHODS)}, got {align!r}")
    camera = camera_in if isinstance(camera_in, CameraTake) else read_camera_c3d(camera_in)
    report.camera = camera.describe()
    report.notes += camera.notes
    fdt = read_fdt_recording(fdt_in)
    report.fdt = fdt.describe()
    report.notes += fdt.notes
    rec = fdt.recording
    if camera.frames == 0 or camera.rate_hz <= 0 or not camera.labels:
        raise MergeError("the camera file has no marker frames: there is nothing to add the plates to")
    if not rec.t or not rec.plates:
        raise MergeError("the FDT recording has no samples")
    plates = sorted(p for p, ch in rec.plates.items() if not np.all(np.isnan(np.asarray(ch["fz"], dtype=float))))
    if not plates:
        raise MergeError("no plate in the FDT recording has data")
    setup = load_setup(setup_in) if isinstance(setup_in, (str, Path)) else setup_in
    saved = _setup_placements(setup) if setup else {}

    # 2. Rectangles from corner markers.
    if corners:
        rectangles = {plate: _rectangle_from_names(camera, names) for plate, names in corners.items()}
        found = list(rectangles.values())
    else:
        found = find_plate_rectangles(camera, size_mm=size_mm)
        rectangles = {}
    down = _lab_down(camera, found, lab_up, report.notes)
    for rect in found:
        s, g = rect.sides
        if abs(s - size_mm[0]) > 10 or abs(g - size_mm[1]) > 10:
            report.warnings.append(f"markers {' '.join(rect.markers)} span {s:.0f} x {g:.0f} mm, not the plate's "
                                   f"{size_mm[0]:.0f} x {size_mm[1]:.0f}: the plate is centred on them, so markers "
                                   "set in unevenly from the corners move it")

    # 3a. Taps (they need the rectangles for the tip's height, not the orientation).
    marker = tap_marker or _guess_tap_marker(camera, {m for r in found for m in r.markers})
    rod_top = rod_top_marker or (_guess_rod_top(camera, marker) if marker else None)
    force_taps = detect_force_taps(rec) if marker else []
    marker_taps = detect_marker_taps(camera, marker, found, down, rod_top=rod_top) if marker and found else []
    if marker:
        report.notes.append(f"rod tip marker: {marker}" + (f", rod top: {rod_top}" if rod_top else ""))

    # 3b. Time.
    fit, tap_pairs = _choose_time(report, camera, fdt, align, fdt_start_ms, edge_event, edge_delay_s, setup,
                                  force_taps, marker_taps)

    # 2b. Which rectangle is which plate, and which way round.
    placements = _assign(report, plates, found, rectangles, saved, down, marker_height_mm, size_mm, tap_pairs)
    _tap_report(report, placements, tap_pairs, fit)
    allowance = _drift_allowance(fit, fdt)
    if allowance:
        (report.warnings if allowance[1] > 1.0 else report.notes).append(allowance[0])
    report.notes.append("if the FDT streamed with its low-pass on (50 Hz by default), slow force changes lag the "
                        "markers by about 4.5 to 5.4 ms (computed, docs/23); record with set_rate(rate, 0) for timing work")

    # 4. The analog clock.
    if camera.analog_channels and analog_rate_hz and abs(analog_rate_hz - camera.analog_rate_hz) > 1e-6:
        raise MergeError(f"the camera file's analog rate is {camera.analog_rate_hz:g} Hz; C3D has one analog rate, "
                         "so the FDT channels must use it too")
    rate = camera.analog_rate_hz if camera.analog_channels else (
        analog_rate_hz or camera.rate_hz * math.ceil(rec.rate_hz / camera.rate_hz - 1e-9))
    per_frame = rate / camera.rate_hz
    if abs(per_frame - round(per_frame)) > 1e-6 or round(per_frame) < 1:
        raise MergeError(f"analog rate {rate:g} Hz is not a whole multiple of the camera's {camera.rate_hz:g} Hz")
    per_frame = int(round(per_frame))
    count = camera.frames * per_frame
    t_camera = camera.first_frame / camera.rate_hz + np.arange(count) / rate
    t_fdt = fit.to_fdt(t_camera)
    t0, fdt_rate, values = _uniform(rec, [p.fdt_plate for p in placements])
    positions = (t_fdt - t0) * fdt_rate
    inside = (positions >= 0) & (positions <= values.shape[-1] - 1)
    margin = int(math.ceil(6 / min(1.0, rate / fdt_rate))) + 2
    if inside.any():
        lo = max(0, int(np.floor(positions[inside].min())) - margin)
        hi = min(values.shape[-1], int(np.ceil(positions[inside].max())) + margin + 1)
        window = values[..., lo:hi].copy()
        holes = np.isnan(window).any(axis=(0, 1))
        if holes.any():
            filled = _fill_runs(window) if fill_gaps else []
            if not fill_gaps:
                raise MergeError("the FDT recording has holes inside the camera take; pass fill_gaps=True to bridge "
                                 "them by straight lines (each one is listed in the report)")
            report.warnings.append(f"{len(filled)} hole(s) in the FDT recording bridged by straight lines: "
                                   + ", ".join(f"{(t0 + (lo + a) / fdt_rate):.4f}-{(t0 + (lo + b) / fdt_rate):.4f} s"
                                               for a, b in filled))
        vocab, covered = _lanczos(window, positions - lo, rate / fdt_rate)
        covered &= inside
    else:
        raise MergeError("the FDT recording and the camera take do not overlap with this time alignment")
    vocab = np.where(covered, np.nan_to_num(vocab), 0.0)
    coverage = float(covered.mean())
    report.time["coverage"] = round(coverage, 4)
    if coverage < 0.999:
        first, last = np.flatnonzero(covered)[[0, -1]] // per_frame
        report.warnings.append(f"the FDT recording covers camera frames {int(first)} to {int(last)} of 0 to "
                               f"{camera.frames - 1}: the FDT plates read 0 N outside")
    for k, placement in enumerate(placements):
        if placement.fdt_plate in rec.no_twist:  # mz is no measurement there: write the one that means no twist at the CoP
            fx, fy, fz, mx, my, _ = vocab[k]
            under = np.where(fz >= 20.0, fz, np.inf)
            vocab[k][5] = -((-my - MOMENT_REFERENCE_DEPTH_M * fx) * fy + (-mx + MOMENT_REFERENCE_DEPTH_M * fy) * fx) / under
            report.notes.append(f"plate {placement.fdt_plate} measures no twist about the vertical: its Mz is written as no twist")
    local = np.array([_local_channels(vocab[k], camera.mm_per_unit) for k in range(len(placements))])

    # Expected values for the read-back check, from the vocabulary directly.
    expected_force, expected_cop, loaded = [], [], []
    d = MOMENT_REFERENCE_DEPTH_M
    for k, placement in enumerate(placements):
        fx, fy, fz, mx, my, _ = vocab[k]
        # Ground reaction in the lab: minus the load on the plate, which is fx along x_axis, fy along -y_axis and
        # fz along down (module docstring).
        expected_force.append(-(np.outer(placement.x_axis, fx) - np.outer(placement.y_axis, fy)
                                + np.outer(placement.down, fz)))
        with np.errstate(invalid="ignore", divide="ignore"):
            cop_x = np.where(fz > 50, (-my - d * fx) / fz, 0.0)
            cop_y = np.where(fz > 50, (-mx + d * fy) / fz, 0.0)
        expected_cop.append(placement.to_lab(cop_x, cop_y).T)
        loaded.append(fz > 50)
        if camera.zero != (0, 0) and camera.zero[1] >= camera.zero[0] >= 1:
            a, b = (camera.zero[0] - 1) * per_frame, camera.zero[1] * per_frame
            load = float(np.mean(fz[a:b])) if b > a else 0.0
            if abs(load) > 10.0:
                report.warnings.append(f"FORCE_PLATFORM:ZERO is frames {camera.zero[0]}-{camera.zero[1]}: readers that "
                                       f"zero every plate there, as the C3D format intends, take {load:.0f} N off plate "
                                       f"{placement.fdt_plate}; start the camera take with the plates empty")
    report.output = {"analog_rate_hz": rate, "samples_per_frame": per_frame, "file": out.name if out else None}
    report.decide()
    if report.verdict == "REJECTED" and not force:
        raise MergeError("; ".join(report.errors), report)
    if out is None:
        return report

    # 5. Write and read back.
    analog_before = np.asarray(camera.c3d["data"]["analogs"][0], dtype=float).copy()
    vendor_before = None
    if camera.force_plates and camera.c3d["data"].get("platform"):
        vendor_before = [np.asarray(p["force"], dtype=float).copy() for p in camera.c3d["data"]["platform"]]
    first_channel, numbers = _write_merged(camera, out, placements, local,
                                           lambda: _merge_parameters(report, placements, fdt, camera), rate, report.repairs)
    for plate, number in zip(report.plates, numbers):
        plate["c3d_plate"] = number
    report.output.update({"first_channel": first_channel, "c3d_plates": numbers})
    checks, problems = _verify(camera, out, placements, local, np.array(expected_force), np.array(expected_cop),
                               np.array(loaded), analog_before, vendor_before, first_channel)
    report.checks = checks
    if problems:
        report.errors += problems
        report.decide()
        if not force:
            out.unlink(missing_ok=True)
            raise MergeError("; ".join(problems), report)
    report.decide()
    if save_setup is not None and report.verdict != "REJECTED":
        unresolved = [p.fdt_plate for p in placements if p.orientation not in ("taps", "setup")]
        if unresolved:
            report.warnings.append(f"setup not saved: plate(s) {unresolved} have no tap evidence")
        else:
            latency = report.time.get("trigger_latency_ms") if fit.method in ("taps", "edges") else None
            Path(save_setup).write_text(json.dumps(_make_setup(placements, report, marker_height_mm, latency), indent=2),
                                        encoding="utf-8")
            report.output["setup"] = Path(save_setup).name
    report.decide()
    return report


def _guess_tap_marker(camera: CameraTake, corners: set[str]) -> str | None:
    np = _numpy()
    names = [label for label in camera.labels if _TAP_MARKER.search(label.split(":")[-1]) and label not in corners
             and label not in camera.virtual and not _ROD_TOP.search(label.split(":")[-1])]
    if not names:
        return None
    # Prefer the one that goes lowest (the tip, not a marker further up the rod).
    def lowest(label: str) -> float:
        np = _numpy()
        track = camera.points_mm[:, camera.index(label)]
        return float(np.nanmin(track[:, 2])) if np.isfinite(track).any() else math.inf

    return min(names, key=lowest)


def _guess_rod_top(camera: CameraTake, tip: str) -> str | None:
    names = [label for label in camera.labels if label != tip and _TAP_MARKER.search(label.split(":")[-1])
             and _ROD_TOP.search(label.split(":")[-1])]
    return names[0] if names else None


def _choose_time(report: MergeReport, camera: CameraTake, fdt: FdtTake, align: str, fdt_start_ms: float | None,
                 edge_event: str, edge_delay_s: float, setup: Mapping[str, Any] | None,
                 force_taps: Sequence[ForceTap], marker_taps: Sequence[MarkerTap]
                 ) -> tuple[TimeFit, list[tuple[ForceTap, MarkerTap]]]:
    np = _numpy()
    latency = setup.get("trigger_latency_ms") if setup else None
    latency_s = None if latency is None else float(latency) / 1000
    trigger = _fit_trigger(fdt, camera, latency_s, "measured by taps in the plate setup")
    edges = _fit_edges(fdt, camera, edge_event, edge_delay_s)
    taps = _fit_taps(force_taps, marker_taps, trigger)
    order = {"auto": ["offset", "edges", "taps", "trigger"], "offset": ["offset"], "edges": ["edges"],
             "taps": ["taps"], "trigger": ["trigger"]}[align]
    fit: TimeFit | None = None
    for method in order:
        if method == "offset" and fdt_start_ms is not None:
            fit = _fit_offset(fdt, camera, fdt_start_ms)
        elif method == "edges":
            fit = edges
        elif method == "taps" and taps is not None:
            fit = taps[0]
        elif method == "trigger":
            fit = trigger
        if fit is not None:
            break
    if fit is None:
        available = []
        if not any(e.name == edge_event for e in fdt.recording.events):
            available.append(f"no {edge_event} edges in the FDT recording")
        if fdt.trigger_start_s is None:
            available.append("no XINGYING trigger time (record with nokov-record)")
        if taps is None:
            available.append(f"fewer than {TAP_MIN_PAIRS} rod taps seen by both systems"
                             + ("" if marker_taps or force_taps else " (no rod marker or no taps)"))
        raise MergeError("no way to line up the clocks: " + "; ".join(available)
                         + ". Give the offset by hand (fdt_start_ms) or use a method above")
    if fit.method == "trigger":
        report.warnings.append("aligned by XINGYING's trigger: take-level, " + (
            "its network and start delay not measured" if latency_s is None else
            "corrected by the delay the setup measured, whose variation between takes is not measured"))
    if fit.method == "offset" and not (force_taps and marker_taps):
        report.warnings.append("offset given by hand and not checked by taps")
    if fit.method == "edges" and fit.alignment.pairs == 1:
        report.warnings.append("one SYNC IN edge: offset only, the camera's sync output delay is not measured")
    pairs: list[tuple[ForceTap, MarkerTap]] = []
    checks: list[str] = []
    if fit.method == "taps" and taps is not None:
        pairs = taps[1]
    elif force_taps and marker_taps:
        tolerance = 0.06 if fit.method in ("trigger", "offset") else 0.03
        pairs = _match(force_taps, marker_taps, fit.to_camera, tolerance)
        if pairs:
            lag = np.array([m.t - fit.to_camera(f.t) for f, m in pairs]) * 1000
            checks.append(f"{len(pairs)} rod taps against the {fit.method} time base: mean {lag.mean():+.2f} ms, "
                          f"rms {math.sqrt(float(np.mean(lag ** 2))):.2f} ms")
    raw_trigger = _fit_trigger(fdt, camera, None, "")
    latency_ms = None
    if fit.method != "trigger" and raw_trigger is not None:
        latency_ms = (fit.alignment.offset_s - raw_trigger.alignment.offset_s) * 1000
        checks.append(f"XINGYING's trigger reached the recorder {latency_ms:+.1f} ms after the camera's first frame, "
                      "by this alignment")
    if fit.method != "edges" and edges is not None:
        checks.append(f"SYNC IN edges differ from this alignment by "
                      f"{(edges.alignment.offset_s - fit.alignment.offset_s) * 1000:+.2f} ms")
    fit.checks = checks
    fit.trigger_latency_ms = latency_ms
    return fit, pairs


def _assign(report: MergeReport, plates: Sequence[int], found: Sequence[_Rectangle],
            named: Mapping[int, _Rectangle], saved: Mapping[int, PlatePlacement], down: Array,
            marker_height_mm: float, size_mm: tuple[float, float],
            pairs: Sequence[tuple[ForceTap, MarkerTap]]) -> list[PlatePlacement]:
    """One placement per FDT plate: which rectangle (named, tapped, or nearest the setup), which way round (taps,
    else the setup), and how well the taps agree."""
    np = _numpy()
    for plate, reference in saved.items():
        if float(np.cross(reference.x_axis, reference.y_axis) @ down) < SETUP_AXIS_COS:
            raise MergeError(f"the setup's plate {plate} does not lie flat in this lab with x cross y pointing down into "
                             "it: the setup belongs to another lab frame, or was not saved by merge-c3d")
    index = {id(r): k for k, r in enumerate(found)}
    taken: set[int] = set()
    chosen: dict[int, int | None] = {}
    for plate in plates:
        if plate in named:
            chosen[plate] = index[id(named[plate])]
            continue
        votes = [m.rectangle for f, m in pairs if f.fdt_plate == plate]
        if votes:
            best = max(set(votes), key=votes.count)
            chosen[plate] = best
            continue
        chosen[plate] = None
    for plate in plates:
        if chosen[plate] is None and plate in saved:
            distances = [(float(np.linalg.norm(r.centre + marker_height_mm * down - saved[plate].centre_mm)), k)
                         for k, r in enumerate(found) if k not in chosen.values()]
            if distances and min(distances)[0] <= MOVED_LIMIT_MM:
                chosen[plate] = min(distances)[1]
    free = [k for k in range(len(found)) if k not in chosen.values()]
    unplaced = [p for p in plates if chosen[p] is None and p not in saved]
    if len(unplaced) == 1 and len(free) == 1:
        chosen[unplaced[0]] = free[0]
    duplicates = {k for k in chosen.values() if k is not None and list(chosen.values()).count(k) > 1}
    if duplicates:
        raise MergeError("two FDT plates were tapped inside the same marker rectangle: check the plate numbering "
                         "against the markers")
    placements = []
    for plate in plates:
        k = chosen[plate]
        if k is None:
            if plate in saved:
                placement = replace(saved[plate])
                others = [float(np.linalg.norm(r.centre + marker_height_mm * down - placement.centre_mm))
                          for j, r in enumerate(found) if j not in chosen.values()]
                if others:
                    # A plate-sized rectangle that is not where the setup has the plate: the plate may have moved.
                    report.warnings.append(f"plate {plate} placed from the setup, although a plate-sized rectangle of "
                                           f"markers lies {min(others):.0f} mm from it: if the plate moved, tap it "
                                           "and save a new setup")
                else:
                    report.notes.append(f"plate {plate} placed from the setup: no corner markers for it in this take; "
                                        "if the cameras were recalibrated or the plate moved since, record a new setup "
                                        "take")
                report.plates.append({**placement.to_dict(), "taps": 0, "c3d_plate": None})
                placements.append(placement)
                continue
            free = [j for j in range(len(found)) if j not in chosen.values()]
            if len(free) > 1:
                # Several plate-sized rectangles and nothing that ties this FDT plate to one of them.
                raise MergeError(f"plate {plate}: {len(free)} plate-sized rectangles of markers and nothing says which "
                                 "one is this plate. Tap each plate with the rod, name its corner markers, or give a "
                                 "setup file")
            raise MergeError(f"plate {plate} has load data but no corner markers were found for it"
                             + (" (no plate-sized rectangle of still markers)" if not found else ""))
        rect = found[k]
        placement = _placement(rect, plate, down, marker_height_mm, 1.0, size_mm)
        tapped = [(f, m) for f, m in pairs if f.fdt_plate == plate]
        evidence = _orientation_from_taps(placement, tapped)
        if evidence is not None:
            placement = placement if evidence["sign"] > 0 else placement.turned()
            placement.orientation = "taps" if evidence["resolved"] else "unresolved"
        if plate in saved:
            reference = saved[plate]
            moved = float(np.linalg.norm(placement.centre_mm - reference.centre_mm))
            along = float(placement.x_axis @ reference.x_axis)
            turned = along < 0
            if abs(along) < SETUP_AXIS_COS:
                # The setup's long side runs across this take's rectangle: the plate was turned, or the setup is
                # another lab's. Only taps can say which way round it lies now.
                angle = math.degrees(math.acos(min(1.0, abs(along))))
                if placement.orientation != "taps":
                    report.errors.append(f"plate {plate} lies turned by {angle:.0f} deg against the setup: tap it with "
                                         "the rod and save a new setup")
                    placement.orientation = "setup-turned"
                else:
                    report.warnings.append(f"plate {plate} lies turned by {angle:.0f} deg against the setup (taps "
                                           "decide)")
            elif placement.orientation != "taps":
                if turned:
                    placement = placement.turned()
                placement.orientation = "setup"
            elif turned:
                report.warnings.append(f"plate {plate} lies the other way round than in the setup (taps decide)")
            if moved > MOVED_WARN_MM:
                report.warnings.append(f"plate {plate} is {moved:.0f} mm from where the setup has it: placed from "
                                       "this take's markers")
        report.plates.append({**placement.to_dict(), "taps": len(tapped), "c3d_plate": None})
        if evidence is not None:
            report.plates[-1].update({k: v for k, v in evidence.items() if k not in ("sign", "resolved")})
        if placement.orientation == "unresolved":
            message = (f"plate {plate}: the corner markers do not show which way round it lies. Tap it a few times "
                       "near different corners with the rod (docs/25), or give a setup file that has that")
            if evidence is not None:
                message = (f"plate {plate}: the taps do not tell which way round it lies (CoP against rod tip "
                           f"{evidence['cop_tip_rms_mm']:.0f} mm one way, {evidence['other_way_rms_mm']:.0f} mm the other)")
            report.errors.append(message)
        placements.append(placement)
    return placements


def _orientation_from_taps(placement: PlatePlacement,
                           pairs: Sequence[tuple[ForceTap, MarkerTap]]) -> dict[str, Any] | None:
    np = _numpy()
    if not pairs:
        return None
    results = {}
    for sign in (1.0, -1.0):
        candidate = placement if sign > 0 else placement.turned()
        distances = []
        for tap, mark in pairs:
            cop = candidate.to_lab(*tap.cop_m)
            delta = mark.position_mm - cop
            delta -= (delta @ candidate.down) * candidate.down
            distances.append(float(np.linalg.norm(delta)))
        results[sign] = distances
    rms = {s: math.sqrt(sum(d * d for d in v) / len(v)) for s, v in results.items()}
    sign = 1.0 if rms[1.0] <= rms[-1.0] else -1.0
    best, other = rms[sign], rms[-sign]
    resolved = len(pairs) >= 2 and best <= COP_TIP_REJECT_MM and other >= 2 * best and other - best >= 20.0
    return {"sign": sign, "resolved": resolved, "cop_tip_rms_mm": round(best, 2),
            "cop_tip_max_mm": round(max(results[sign]), 2), "other_way_rms_mm": round(other, 2)}


def _tap_report(report: MergeReport, placements: Sequence[PlatePlacement], pairs: Sequence[tuple[ForceTap, MarkerTap]],
                fit: TimeFit) -> None:
    np = _numpy()
    by_plate = {p.fdt_plate: p for p in placements}
    report.time = fit.to_dict()
    for tap, mark in pairs:
        placement = by_plate.get(tap.fdt_plate)
        if placement is None:
            continue
        cop = placement.to_lab(*tap.cop_m)
        delta = mark.position_mm - cop
        delta -= (delta @ placement.down) * placement.down
        report.taps.append({"fdt_plate": tap.fdt_plate, "t_fdt_s": round(tap.t, 5), "t_camera_s": round(mark.t, 5),
                            "residual_ms": round((mark.t - fit.to_camera(tap.t)) * 1000, 3), "peak_n": round(tap.peak_n, 1),
                            "cop_lab_mm": _round(cop), "tip_lab_mm": _round(mark.position_mm),
                            "distance_mm": round(float(np.linalg.norm(delta)), 2), "timed_by_frame": mark.coarse})
    for entry in report.plates:
        rms = entry.get("cop_tip_rms_mm")
        if rms is None or entry["orientation"] == "unresolved":
            continue
        if rms > COP_TIP_REJECT_MM:
            report.errors.append(f"plate {entry['fdt_plate']}: CoP and rod tip {rms:.0f} mm apart (rms): the placement "
                                 "or the plate numbering is wrong")
        elif rms > COP_TIP_WARN_MM:
            report.warnings.append(f"plate {entry['fdt_plate']}: CoP and rod tip {rms:.0f} mm apart (rms)")
        shear = _shear_check(by_plate[entry["fdt_plate"]], [(f, m) for f, m in pairs if f.fdt_plate == entry["fdt_plate"]])
        if shear:
            entry["shear_check"] = shear
            if shear.get("reversed"):
                report.errors.append(f"plate {entry['fdt_plate']}: the horizontal force points against the rod "
                                     f"({shear['summary']}): the horizontal force signs look reversed")
            elif shear.get("disagrees"):
                report.warnings.append(f"plate {entry['fdt_plate']}: the horizontal force and the rod disagree "
                                       f"({shear['summary']})")


def _shear_check(placement: PlatePlacement, pairs: Sequence[tuple[ForceTap, MarkerTap]]) -> dict[str, Any] | None:
    """Slanted pushes with a two-marker rod: the rod pushes along itself, so the horizontal load on the plate must
    point the way the rod leans (tip minus top), along each axis separately."""
    np = _numpy()
    rows = []
    for tap, mark in pairs:
        if mark.rod_mm is None:
            continue
        fx, fy = tap.shear_n
        horizontal = fx * placement.x_axis - fy * placement.y_axis  # the load on the plate, lab
        if math.hypot(fx, fy) < max(10.0, 0.15 * tap.fz_n):
            continue
        rod = mark.rod_mm / np.linalg.norm(mark.rod_mm)
        rows.append((float(horizontal @ placement.x_axis), float(rod @ placement.x_axis),
                     float(horizontal @ placement.y_axis), float(rod @ placement.y_axis),
                     float(np.degrees(np.arccos(np.clip(
                         (horizontal / np.linalg.norm(horizontal)) @ _flat(rod, placement.down), -1, 1))))))
    if not rows:
        return None
    angles = [r[4] for r in rows]
    x_agree = sum(math.copysign(1, a) == math.copysign(1, b) for a, b, *_ in rows if abs(b) > 0.05)
    y_agree = sum(math.copysign(1, c) == math.copysign(1, e) for _, _, c, e, _ in rows if abs(e) > 0.05)
    median = float(np.median(angles))
    return {"pushes": len(rows), "median_angle_deg": round(median, 1), "x_agrees": x_agree, "y_agrees": y_agree,
            "reversed": len(rows) >= 2 and median > 120.0, "disagrees": median > 45.0,
            "summary": f"{len(rows)} slanted push(es), force against rod {median:.0f} deg (median); "
                       f"x agrees in {x_agree}, y in {y_agree}"}


def _flat(vector: Array, down: Array) -> Array:
    np = _numpy()
    flat = vector - (vector @ down) * down
    norm = float(np.linalg.norm(flat))
    return flat / norm if norm > 0 else flat


def _merge_parameters(report: MergeReport, placements: Sequence[PlatePlacement], fdt: FdtTake,
                      camera: CameraTake) -> dict[str, Any]:
    from . import __version__

    report.decide()
    tm = report.time
    rms = [p.get("cop_tip_rms_mm") for p in report.plates]
    return {
        "FORMAT": MERGE_FORMAT,
        "SDK_VERSION": __version__,
        "VERDICT": report.verdict,
        "FDT_PLATES": [int(p.fdt_plate) for p in placements],
        "TIME_METHOD": tm["method"],
        "OFFSET_S": float(tm["offset_s"]),
        "DRIFT_PPM": float(tm["drift_ppm"]),
        "DRIFT_FITTED": [1 if tm["drift_fitted"] else 0],
        "TIME_RESIDUAL_MS": float(-1 if tm.get("residual_ms") is None else tm["residual_ms"]),
        "TIME_UNCERTAINTY_MS": float(-1 if tm.get("uncertainty_ms") is None else tm["uncertainty_ms"]),
        "COP_TIP_RMS_MM": [float(-1 if v is None else v) for v in rms],
        "TAPS": [int(p.get("taps", 0)) for p in report.plates],
        "ORIENTATION": [p.orientation for p in placements],
        "PLACEMENT": [p.source for p in placements],
        "CAMERA_SHA256": camera.sha256,
        "FDT_SHA256": fdt.sha256 or "",
        "NOTE": "Ground reaction, plate frame z down, N and N*mm about the top surface centre; report: <file>.merge.json",
    }
