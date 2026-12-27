"""Readers for the files Movetrics Studio exports: <stem>-channels.csv, <stem>-details.csv,
<stem>-configuration.csv and <stem>.c3d.

Standard library only, except read_studio_c3d, which needs ezc3d (pip install ezc3d). The format, its units and
axes are specified in docs/18-export-formats.md. Facts this module relies on, checked on Studio exports of
10 Oct 2026 (500 rows/s) and 14 Oct 2026 (1,000 rows/s, 10,560 rows):

- Timestamp counts FDT ticks of 100 us from the start of the stream. Rows are not on a fixed grid: the 14 Oct
  file has one 41 ms hole (a step of 410 ticks among steps of 10). read_studio_csv reports such gaps instead of
  hiding them; the C3D of the same exam is written on a uniform 1,000 Hz grid and does not show the hole.
- Forces in N and moments in N*m, per plate and combined (comb). Fz is vertical, positive under load. The pN_
  prefix is the FDT port the plate is on, so an F1-3D S pair on ports 3 and 4 writes p3_ and p4_ columns (Studio's
  export format of December 2026). Where each plate stands is in <stem>-configuration.csv, not in the number.
- CoP columns, when present, are in m: per plate from the plate centre, combined from the centroid of the plate
  centres. A plate's CoP follows from its own columns as x = (-My - d*Fx) / Fz and y = (-Mx + d*Fy) / Fz with
  d = 0.030 m, the depth of the moment reference below the top (0.28 mm rms against the recorded columns, which
  are rounded to 1 mm; the C3D FORCE_PLATFORM ORIGIN states the same 30 mm).
"""

from __future__ import annotations

import csv
import re
import statistics
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

TICKS_PER_SECOND: Final = 10_000
MOMENT_REFERENCE_DEPTH_M: Final = 0.030
# Plate centres in the combined frame of the CSV for two F1-3D plates (35 cm x 60 cm) side by side along x on ports
# 1 and 2. Other layouts: StudioRecording.plate_centres_m() reads them from the configuration file.
PLATE_CENTRE_X_M: Final = {"p1": -0.175, "p2": 0.175}
# Published plate sizes in m along the plate's own x and y: Studio's "double" = F1-3D, "single" = F1-3D S, "combi" = two
# plates of the S size in one platform, on ports n and n+1 with one configuration row for n.
PLATE_SIZE_M: Final = {"double": (0.35, 0.60), "single": (0.40, 0.28), "combi": (0.40, 0.28)}
# Where a plate's own x and y point in the configuration's layout (x to the right, y to the back). N and E follow from real
# exams: the pN_ columns stay in the plate's own axes, whatever its orientation, and the marked corner is at own -x, -y.
# S and W are assumed to follow the same rule; no real exam has them.
OWN_AXES: Final = {"N": ((1, 0), (0, 1)), "E": ((0, 1), (-1, 0)), "S": ((-1, 0), (0, -1)), "W": ((0, -1), (1, 0))}
# Studio leaves CoP empty below its CopForceThreshold (50 N in the Studio config.ini).
COP_MIN_FZ_N: Final = 50.0

_COLUMN = re.compile(r"^(p\d{1,2}|comb)_(ForceX|ForceY|ForceZ|MomentX|MomentY|MomentZ|COPx|COPy)$")


@dataclass(frozen=True)
class Gap:
    """A step between two rows longer than 1.5 times the usual step."""

    row: int  # index of the row after the gap
    start_s: float
    length_s: float


@dataclass
class StudioRecording:
    """One Studio exam. columns maps a Studio column name (p1_ForceZ, comb_COPx, ...) to its values; an empty
    cell is None. time_s starts at 0 at the first row."""

    path: Path
    time_s: list[float]
    columns: dict[str, list[float | None]]
    ticks: list[int]
    details: dict[str, str] = field(default_factory=dict)
    configuration: dict[str, dict[str, object]] = field(default_factory=dict)

    @property
    def plates(self) -> list[str]:
        """The plates in the file by FDT port, in port order: ["p1", "p2"], or ["p3", "p4"] for a pair on ports 3+4."""
        found = {name.split("_", 1)[0] for name in self.columns if name.endswith("_ForceZ") and name[0] == "p"}
        return sorted(found, key=lambda plate: int(plate[1:]))

    def plate_centres_m(self) -> dict[str, tuple[float, float]]:
        """Each plate's centre (x, y) in m in the frame of the comb_ columns (the centroid of the plate centres).

        From <stem>-configuration.csv (studio_plate_poses). Measured on real exports: an F1-3D S pair 31 cm apart gives
        -0.155/+0.155 m, an F1-3D pair -0.175/+0.175 m and the two halves of a Combi -0.140/+0.140 m along y, all within
        0.4 mm of a fit of Studio's own comb_ columns. Without a configuration file, two plates on ports 1 and 2 are
        taken as the F1-3D pair (PLATE_CENTRE_X_M). {} when the configuration does not place every plate (a plate
        without a row, a model this version does not know)."""
        plates = self.plates
        if self.configuration:
            return {plate: pose.centre_m for plate, pose in studio_plate_poses(plates, self.configuration).items()}
        if plates == ["p1", "p2"]:
            return {plate: (PLATE_CENTRE_X_M[plate], 0.0) for plate in plates}
        return {}

    @property
    def recorded_length_s(self) -> float | None:
        """First to last Timestamp as -details.csv states it: "Recorded data length (seconds)" from Studio 0.28.4,
        "Recording duration (seconds)" before. None when the details file is absent or has neither field."""
        for name in ("Recorded data length (seconds)", "Recording duration (seconds)"):
            value = self.details.get(name, "").strip()
            if value:
                try:
                    return float(value)
                except ValueError:
                    return None
        return None

    @property
    def sample_rate_hz(self) -> float:
        """Rows per second from the median step; the file itself has no fixed rate (see gaps)."""
        steps = [b - a for a, b in zip(self.ticks, self.ticks[1:])]
        return TICKS_PER_SECOND / statistics.median(steps) if steps else 0.0

    @property
    def gaps(self) -> list[Gap]:
        steps = [b - a for a, b in zip(self.ticks, self.ticks[1:])]
        if not steps:
            return []
        usual = statistics.median(steps)
        return [Gap(row=index + 1, start_s=self.time_s[index], length_s=step / TICKS_PER_SECOND)
                for index, step in enumerate(steps) if step > 1.5 * usual]

    def plate_cop(self, plate: str, min_fz_n: float = COP_MIN_FZ_N) -> tuple[list[float | None], list[float | None]]:
        """CoP x and y of one plate in m from the plate centre, from its force and moment columns (formula above).
        None where Fz is below min_fz_n. Works on files without CoP columns (Studio before October 2026)."""
        fx, fy, fz = (self.columns[f"{plate}_Force{axis}"] for axis in "XYZ")
        mx, my = self.columns[f"{plate}_MomentX"], self.columns[f"{plate}_MomentY"]
        xs: list[float | None] = []
        ys: list[float | None] = []
        d = MOMENT_REFERENCE_DEPTH_M
        for i, load in enumerate(fz):
            if load is None or load < min_fz_n or None in (fx[i], fy[i], mx[i], my[i]):
                xs.append(None)
                ys.append(None)
                continue
            xs.append((-my[i] - d * fx[i]) / load)  # type: ignore[operator]
            ys.append((-mx[i] + d * fy[i]) / load)  # type: ignore[operator]
        return xs, ys


def read_studio_details(path: str | Path) -> dict[str, str]:
    """The Field,Value table of <stem>-details.csv (Exam Type, Exam Date, Duration (seconds), Configuration Name,
    subject fields ...). It holds personal data: keep it apart from anything you share."""
    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.reader(handle))
    if not rows or [cell.strip() for cell in rows[0][:2]] != ["Field", "Value"]:
        raise ValueError(f"{path} is not a Studio details file (first row must be Field,Value)")
    return {row[0]: row[1] if len(row) > 1 else "" for row in rows[1:] if row}


def read_studio_configuration(path: str | Path) -> dict[str, dict[str, object]]:
    """The [Platforms] rows of <stem>-configuration.csv by plate label ("p3"): x_cm and y_cm (the position Studio
    stores for the plate's marked corner, which depends on the orientation), orientation N/E/S/W, model ("double"
    = F1-3D, "single" = F1-3D S) and thickness_mm. {} when the file has no [Platforms] section."""
    platforms: dict[str, dict[str, object]] = {}
    section, header = "", []
    for raw in Path(path).read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if line.startswith("[") and line.endswith("]"):
            section, header = line[1:-1].strip().casefold(), []
            continue
        if section != "platforms" or not line:
            continue
        cells = [cell.strip() for cell in line.split(",")]
        if not header:
            header = [cell.casefold() for cell in cells]
            continue
        row = dict(zip(header, cells))
        try:
            platforms[f"p{int(row['platform_id'])}"] = {
                "x_cm": float(row["x_position"]), "y_cm": float(row["y_position"]),
                "orientation": row["orientation"].upper(), "model": row["model"].casefold(),
                "thickness_mm": float(row["thickness"]),
            }
        except (KeyError, ValueError):
            continue
    return platforms


def plates_without_twist(plates: list[str], configuration: Mapping[str, Mapping[str, object]]) -> frozenset[int]:
    """The ports of the plates that measure no twist about the vertical, by the models in the configuration: F1-3D S and both
    halves of a Combi. A row that is missing or not understood says nothing about the others."""
    rows = {int(plate[1:]): configuration.get(plate) or configuration.get(f"p{int(plate[1:]) - 1}", {}) for plate in plates}
    return frozenset(port for port, row in rows.items() if row.get("model") == "combi"
                     or (row.get("model") == "single" and f"p{port}" in configuration))


@dataclass(frozen=True)
class PlatePose:
    """Where the exam's configuration puts one plate: its middle about the centroid of all plates (m, x to the right, y to
    the back), its size along its own x and y, and where these point (OWN_AXES)."""

    model: str
    centre_m: tuple[float, float]
    size_m: tuple[float, float]
    own_x: tuple[int, int]
    own_y: tuple[int, int]


def studio_plate_poses(plates: list[str], configuration: Mapping[str, Mapping[str, object]]) -> dict[str, PlatePose]:
    """Each plate's pose from read_studio_configuration(); {} unless the configuration places every one of them."""
    found: dict[str, tuple[str, float, float, str]] = {}
    for plate in plates:
        row, half = configuration.get(plate), 0
        if row is None:  # the second plate of a Combi has no row of its own
            row, half = configuration.get(f"p{int(plate[1:]) - 1}"), 1
            if row is None or row["model"] != "combi":
                return {}
        model, orientation = str(row["model"]), str(row["orientation"])
        if model not in PLATE_SIZE_M or orientation not in OWN_AXES:
            return {}
        (size_x, size_y), (own_x, own_y) = PLATE_SIZE_M[model], OWN_AXES[orientation]
        x, y = size_x / 2, size_y * (half + 0.5)  # from the marked corner to the middle, along the plate's own axes
        found[plate] = (model, float(row["x_cm"]) / 100 + x * own_x[0] + y * own_y[0],  # type: ignore[arg-type]
                        float(row["y_cm"]) / 100 + x * own_x[1] + y * own_y[1], orientation)  # type: ignore[arg-type]
    if not found:
        return {}
    mean_x = sum(x for _, x, _, _ in found.values()) / len(found)
    mean_y = sum(y for _, _, y, _ in found.values()) / len(found)
    return {plate: PlatePose(model, (round(x - mean_x, 6) + 0.0, round(y - mean_y, 6) + 0.0), PLATE_SIZE_M[model], *OWN_AXES[orientation])
            for plate, (model, x, y, orientation) in found.items()}


def studio_plate_size_m(model: str, orientation: str) -> tuple[float, float] | None:
    """The room a plate takes up along the layout's x and y, in m, for a configuration model and orientation; None for an
    unknown model. Its own axes are PLATE_SIZE_M, in which the pN_ columns count whatever the orientation."""
    size = PLATE_SIZE_M.get(model.casefold())
    if size is None:
        return None
    return (size[1], size[0]) if orientation.upper() in ("E", "W") else size


def read_studio_csv(path: str | Path, *, details: bool = True) -> StudioRecording:
    """Read <stem>-channels.csv. With details=True the partner <stem>-details.csv and <stem>-configuration.csv are
    read when they exist."""
    path = Path(path)
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.reader(handle)
        header = [cell.strip() for cell in next(reader, [])]
        if not header or header[0] != "Timestamp":
            raise ValueError(f"{path} is not a Studio channels file (first column must be Timestamp)")
        unknown = [name for name in header[1:] if not _COLUMN.match(name)]
        if unknown:
            raise ValueError(f"{path}: unexpected Studio columns {unknown}")
        ticks: list[int] = []
        columns: dict[str, list[float | None]] = {name: [] for name in header[1:]}
        for row in reader:
            if not row:
                continue
            ticks.append(int(float(row[0])))
            for name, cell in zip(header[1:], row[1:] + [""] * (len(header) - len(row))):
                cell = cell.strip()
                columns[name].append(float(cell) if cell else None)
    first = ticks[0] if ticks else 0
    recording = StudioRecording(path=path, time_s=[(tick - first) / TICKS_PER_SECOND for tick in ticks], columns=columns, ticks=ticks)
    if details:
        partner = path.with_name(re.sub(r"-channels\.csv$", "-details.csv", path.name))
        if partner != path and partner.exists():
            recording.details = read_studio_details(partner)
        attach_studio_configuration(recording)
    return recording


def attach_studio_configuration(recording: StudioRecording) -> None:
    """Read <stem>-configuration.csv beside the recording's file into recording.configuration, when it exists. It says where
    the plates lay and which model they are, and nothing about the person."""
    layout = recording.path.with_name(re.sub(r"-channels\.csv$", "-configuration.csv", recording.path.name))
    if layout != recording.path and layout.exists():
        recording.configuration = read_studio_configuration(layout)


def read_studio_c3d(path: str | Path) -> dict[str, object]:
    """Read a Studio .c3d with ezc3d: {"rate_hz", "time_s", "columns", "units", "force_platform"}.

    columns uses the same names as the CSV (p1_ForceX ... comb_MomentZ, or p3_/p4_ for plates on ports 3 and 4;
    N and N*m). The file is on a uniform grid
    (1,000 Hz in the 14 Oct 2026 export), so a hole in the stream is not visible here: use the CSV to find gaps.
    force_platform holds CORNERS and ORIGIN in mm (for the F1-3D pair of 14 Oct 2026: plate 1 from x 0 to 350,
    plate 2 from 350 to 700, y 0 to 600, origin 30 mm below the top). It has no CoP columns; use StudioRecording.plate_cop on the CSV or compute it.
    """
    try:
        import ezc3d  # type: ignore[import-not-found]
    except ImportError as error:  # pragma: no cover - depends on the environment
        raise ImportError("read_studio_c3d needs ezc3d: pip install ezc3d") from error
    c3d = ezc3d.c3d(str(path))
    analog = c3d["parameters"]["ANALOG"]
    rate = float(analog["RATE"]["value"][0])
    labels = [label.strip() for label in analog["LABELS"]["value"]]
    data = c3d["data"]["analogs"][0]
    platform = c3d["parameters"].get("FORCE_PLATFORM", {})
    return {
        "rate_hz": rate,
        "time_s": [index / rate for index in range(data.shape[1])],
        "columns": {label: [float(value) for value in data[i]] for i, label in enumerate(labels)},
        "units": dict(zip(labels, (unit.strip() for unit in analog["UNITS"]["value"]))),
        "force_platform": {key: platform[key]["value"].tolist() for key in ("CORNERS", "ORIGIN", "CHANNEL") if key in platform},
    }
