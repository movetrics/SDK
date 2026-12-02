"""Synthetic camera + FDT takes for the motion-capture merge tests: one true clock, one true lab, known answers.

A take has plates lying in the lab (centre, turn about the vertical, which way round), corner markers on them, a few
body markers above, and a rod whose tip marker taps the plates. The same true events give the camera's markers
(camera clock: frame i at (first_frame + i) / rate) and the FDT's loads (FDT clock: t_fdt = start + t * (1 + ppm)),
written the way the SDK writes FDT recordings. Nothing here reads a file from outside the repository.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from movetrics_fdt.vocabulary import CHANNELS, MOMENT_REFERENCE_DEPTH_M, Event
from movetrics_fdt.writers import Recording

UP = np.array([0.0, 0.0, 1.0])
DOWN = -UP


@dataclass
class TruePlate:
    number: int
    centre_mm: tuple[float, float]
    turn_deg: float = 0.0  # of the plate's x axis from the lab's x, about the vertical
    height_mm: float = 0.0

    @property
    def x_axis(self) -> np.ndarray:
        a = math.radians(self.turn_deg)
        return np.array([math.cos(a), math.sin(a), 0.0])

    @property
    def y_axis(self) -> np.ndarray:
        # x cross y must point down (the FDT's z-down wire frame): y = down cross x.
        return np.cross(DOWN, self.x_axis)

    @property
    def centre(self) -> np.ndarray:
        return np.array([self.centre_mm[0], self.centre_mm[1], self.height_mm])

    def lab(self, x_m: float, y_m: float) -> np.ndarray:
        return self.centre + 1000 * (x_m * self.x_axis + y_m * self.y_axis)

    def corners(self) -> list[np.ndarray]:
        a, b = 175.0, 300.0
        return [self.centre + s * a * self.x_axis + t * b * self.y_axis for s, t in ((1, 1), (-1, 1), (-1, -1), (1, -1))]


@dataclass
class Tap:
    t: float  # true contact time, s
    plate: int
    x_m: float
    y_m: float
    hold_s: float = 0.4
    peak_n: float = 150.0
    lean_deg: float = 0.0  # rod leaning from the vertical; the push follows the rod
    lean_towards_deg: float = 0.0  # lab direction the rod's top leans away from (the push points this way)


@dataclass
class Take:
    plates: list[TruePlate]
    taps: list[Tap]
    duration_s: float = 6.0
    camera_rate: float = 200.0
    camera_first_frame: int = 0
    fdt_rate: float = 1000.0
    fdt_start_s: float = 1234.5678  # FDT clock at true time 0
    fdt_ppm: float = 0.0  # FDT clock runs this fast against the camera's
    fdt_lead_s: float = 0.5  # the FDT starts recording this long before true time 0
    fdt_tail_s: float = 0.5
    marker_height_mm: float = 0.0
    tip_radius_mm: float = 7.0
    rod_length_mm: float = 1000.0
    approach_mm_s: float = 400.0
    marker_noise_mm: float = 0.1
    force_noise_n: float = 0.3
    rise_s: float = 0.005  # a brisk tap: the load builds up over 5 ms (a slow press is timed later, docs/25)
    corner_names: dict[int, list[str]] = field(default_factory=dict)
    tip_name: str = "Rod_Tip"
    top_name: str | None = "Rod_Top"
    seed: int = 1

    def fdt_time(self, t: np.ndarray | float) -> np.ndarray | float:
        return self.fdt_start_s + np.asarray(t) * (1 + self.fdt_ppm * 1e-6)

    def true_time(self, t_fdt: np.ndarray) -> np.ndarray:
        return (np.asarray(t_fdt) - self.fdt_start_s) / (1 + self.fdt_ppm * 1e-6)

    def plate(self, number: int) -> TruePlate:
        return next(p for p in self.plates if p.number == number)

    # ----- camera ---------------------------------------------------------------------------------------------

    def _tip(self, t: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Rod tip and top positions at true times t: hovering 200 mm up between taps, straight down onto each
        tap point at approach_mm_s, resting at tip_radius_mm, straight back up."""
        tip = np.zeros((t.size, 3))
        top = np.zeros((t.size, 3))
        hover = 200.0
        travel = hover / self.approach_mm_s
        if not self.taps:
            tip[:] = np.array([0.0, -800.0, hover])
            top[:] = tip + self.rod_length_mm * UP
            return tip, top
        points = [self.plate(tap.plate).lab(tap.x_m, tap.y_m) for tap in self.taps]
        for i, ti in enumerate(t):
            k = int(np.searchsorted([tap.t for tap in self.taps], ti))
            near = [j for j in (k - 1, k) if 0 <= j < len(self.taps)]
            j = min(near, key=lambda j: abs(self.taps[j].t + self.taps[j].hold_s / 2 - ti))
            tap = self.taps[j]
            rest = points[j] + self.tip_radius_mm * UP
            if ti < tap.t - travel:
                height = hover
            elif ti < tap.t:
                height = self.tip_radius_mm + (tap.t - ti) * self.approach_mm_s
            elif ti <= tap.t + tap.hold_s:
                height = self.tip_radius_mm
            elif ti < tap.t + tap.hold_s + travel:
                height = self.tip_radius_mm + (ti - tap.t - tap.hold_s) * self.approach_mm_s
            else:
                height = hover
            tip[i] = np.array([rest[0], rest[1], self.plate(tap.plate).height_mm + min(height, hover)])
            lean = math.radians(tap.lean_deg)
            towards = math.radians(tap.lean_towards_deg)
            away = np.array([-math.cos(towards), -math.sin(towards), 0.0])
            top[i] = tip[i] + self.rod_length_mm * (math.cos(lean) * UP + math.sin(lean) * away)
        return tip, top

    def camera_markers(self) -> tuple[list[str], np.ndarray]:
        """(labels, points (frames, markers, 3) mm) on the camera clock."""
        rng = np.random.default_rng(self.seed)
        frames = int(round(self.duration_s * self.camera_rate))
        t = (self.camera_first_frame + np.arange(frames)) / self.camera_rate
        labels: list[str] = []
        tracks: list[np.ndarray] = []
        for plate in self.plates:
            names = self.corner_names.get(plate.number) or [f"FP{plate.number}_{c}" for c in "ABCD"]
            for name, corner in zip(names, plate.corners()):
                labels.append(name)
                tracks.append(np.repeat((corner + self.marker_height_mm * UP)[None], frames, axis=0))
        tip, top = self._tip(t)
        labels.append(self.tip_name)
        tracks.append(tip)
        if self.top_name:
            labels.append(self.top_name)
            tracks.append(top)
        for name, base in (("HEAD", np.array([0.0, -900.0, 1700.0])), ("C7", np.array([0.0, -950.0, 1450.0]))):
            sway = 20 * np.stack([np.sin(t), np.cos(1.3 * t), 0 * t], axis=1)
            labels.append(name)
            tracks.append(base + sway)
        points = np.stack(tracks, axis=1) + rng.normal(0, self.marker_noise_mm, (frames, len(labels), 3))
        return labels, points

    def write_camera(self, path: Path, *, analog_rate: float = 0.0, emg: bool = False,
                     vendor_plate: bool = False, units: str = "mm") -> Path:
        import ezc3d

        from movetrics_fdt.writers import _int_parameter

        labels, points = self.camera_markers()
        scale = {"mm": 1.0, "m": 0.001}[units]
        c3d = ezc3d.c3d()
        c3d["parameters"]["POINT"]["RATE"]["value"] = [self.camera_rate]
        c3d["parameters"]["POINT"]["UNITS"]["value"] = [units]
        c3d["parameters"]["POINT"]["LABELS"]["value"] = labels
        data = np.ones((4, len(labels), points.shape[0]))
        data[:3] = np.transpose(points, (2, 1, 0)) * scale
        c3d["data"]["points"] = data
        if analog_rate:
            per = int(round(analog_rate / self.camera_rate))
            n = points.shape[0] * per
            rows, names, units_list = [], [], []
            if emg:
                rows.append(np.sin(np.arange(n) / analog_rate * 2 * math.pi * 37.0))
                names.append("EMG1")
                units_list.append("V")
            if vendor_plate:
                # A vendor plate with a constant 500 N at its centre, 2 m away from ours.
                rows += [np.zeros(n), np.zeros(n), np.full(n, -500.0), np.zeros(n), np.zeros(n), np.zeros(n)]
                names += ["Fx1", "Fy1", "Fz1", "Mx1", "My1", "Mz1"]
                units_list += ["N", "N", "N", "Nmm", "Nmm", "Nmm"]
            c3d["parameters"]["ANALOG"]["RATE"]["value"] = [analog_rate]
            c3d["parameters"]["ANALOG"]["LABELS"]["value"] = names
            c3d["parameters"]["ANALOG"]["UNITS"]["value"] = units_list
            c3d["data"]["analogs"] = np.asarray(rows)[None]
            if vendor_plate:
                first = names.index("Fx1") + 1
                _int_parameter(c3d, "FORCE_PLATFORM", "USED", [1])
                _int_parameter(c3d, "FORCE_PLATFORM", "TYPE", [2])
                _int_parameter(c3d, "FORCE_PLATFORM", "ZERO", [1, 10])
                _int_parameter(c3d, "FORCE_PLATFORM", "CHANNEL", list(range(first, first + 6)), [6, 1])
                corners = np.array([[2200, 300, 0], [1800, 300, 0], [1800, -300, 0], [2200, -300, 0]], dtype=float).T
                c3d.add_parameter("FORCE_PLATFORM", "CORNERS", corners[:, :, None] * scale)
                c3d.add_parameter("FORCE_PLATFORM", "ORIGIN", np.zeros((3, 1)))
        c3d.write(str(path))
        if self.camera_first_frame:
            # ezc3d writes the header's first frame from this field when it is set before writing.
            c3d2 = ezc3d.c3d(str(path))
            c3d2["header"]["points"]["first_frame"] = self.camera_first_frame
            c3d2.write(str(path))
        return path

    # ----- FDT ------------------------------------------------------------------------------------------------

    def loads(self, t_true: np.ndarray, plate: int) -> np.ndarray:
        """Vocabulary channels (6, n) of one plate at true times."""
        out = np.zeros((6, t_true.size))
        d = MOMENT_REFERENCE_DEPTH_M
        p = self.plate(plate)
        for tap in self.taps:
            if tap.plate != plate:
                continue
            rise = self.rise_s
            s = np.clip((t_true - tap.t) / rise, 0, 1)
            e = np.clip((tap.t + tap.hold_s - t_true) / rise, 0, 1)
            shape = np.minimum(0.5 - 0.5 * np.cos(math.pi * s), 0.5 - 0.5 * np.cos(math.pi * e))
            shape[(t_true < tap.t) | (t_true > tap.t + tap.hold_s)] = 0.0
            lean = math.radians(tap.lean_deg)
            towards = math.radians(tap.lean_towards_deg)
            # The load on the plate points along the rod, from its top to its tip: down and towards lean_towards.
            push = math.cos(lean) * DOWN + math.sin(lean) * np.array([math.cos(towards), math.sin(towards), 0.0])
            vertical = tap.peak_n * shape
            load = np.outer(push / math.cos(lean), vertical)  # (3, n) lab, vertical part = peak * shape
            fx = p.x_axis @ load
            fy = -(p.y_axis @ load)
            fz = DOWN @ load
            with np.errstate(invalid="ignore"):
                my = -tap.x_m * fz - d * fx
                mx = -tap.y_m * fz + d * fy
            out += np.array([fx, fy, fz, mx, my, np.zeros_like(fz)])
        return out

    def recording(self, *, edges: str | None = None, trigger_latency_s: float | None = None,
                  gap: tuple[float, float] | None = None, swap_shear: bool = False) -> Recording:
        """The FDT recording on the FDT clock. edges: None, 'start' (one SYNC IN edge at the camera's frame 0) or
        'frames' (one per camera frame). trigger_latency_s: add nokov metadata with CaptureStart that late."""
        rng = np.random.default_rng(self.seed + 1)
        first = self.fdt_time(-self.fdt_lead_s)
        count = int(round((self.duration_s + self.fdt_lead_s + self.fdt_tail_s) * self.fdt_rate))
        t_fdt = round(first * 10_000) / 10_000 + np.arange(count) / self.fdt_rate
        t_true = self.true_time(t_fdt)
        keep = np.ones(count, dtype=bool)
        if gap:
            keep &= ~((t_true > gap[0]) & (t_true < gap[1]))
        plates = {}
        for plate in self.plates:
            values = self.loads(t_true, plate.number)
            values += rng.normal(0, self.force_noise_n, values.shape) * np.array([[1], [1], [1], [0.01], [0.01], [0.01]])
            if swap_shear:
                values[0] *= -1
                values[1] *= -1
            plates[plate.number] = {name: values[k][keep].tolist() for k, name in enumerate(CHANNELS)}
        events = []
        if edges == "start":
            events.append(Event(t=float(self.fdt_time(self.camera_first_frame * 0)), type=1, name="sync_in_rise"))
        elif edges == "frames":
            frames = int(round(self.duration_s * self.camera_rate)) + self.camera_first_frame
            for k in range(frames):
                events.append(Event(t=float(self.fdt_time(k / self.camera_rate)), type=1, name="sync_in_rise"))
        metadata: dict = {"source": "synthetic", "rate_hz": self.fdt_rate}
        if trigger_latency_s is not None:
            metadata["nokov"] = {"start_fdt_s": float(self.fdt_time(trigger_latency_s)),
                                 "stop_fdt_s": float(self.fdt_time(self.duration_s + trigger_latency_s))}
        return Recording(self.fdt_rate, t_fdt[keep].tolist(), plates, events, [], metadata)


def tap_take(**overrides) -> Take:
    """One plate turned 30 degrees, five taps near different corners at uneven intervals."""
    plates = overrides.pop("plates", [TruePlate(1, (400.0, 250.0), 30.0)])
    taps = overrides.pop("taps", [
        Tap(1.0, 1, 0.12, 0.22), Tap(1.9, 1, -0.13, 0.20), Tap(3.1, 1, -0.10, -0.24), Tap(3.8, 1, 0.14, -0.21),
        Tap(4.9, 1, 0.02, 0.05)])
    return Take(plates=plates, taps=taps, **overrides)
