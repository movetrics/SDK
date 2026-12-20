"""merge_c3d on synthetic takes with known answers (tests/mocap_synth.py): where the plates lie, which way round,
how the clocks line up, and that the written file reads back as written. Needs ezc3d and numpy."""

from __future__ import annotations

import io
import json
import math
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

try:
    import ezc3d
    import numpy as np

    from movetrics_fdt import mocap
    from movetrics_fdt.writers import write_c3d, write_csv

    from .mocap_synth import Tap, TruePlate, tap_take
except ImportError:  # pragma: no cover - the c3d extra is not installed
    ezc3d = None

VENDOR_SAMPLES = Path(os.environ.get("MOVETRICS_VENDOR_C3D", "/nonexistent"))


def _mapping_error_ms(report: mocap.MergeReport, take, t_true: float) -> float:
    """How far the report's clock mapping puts the camera time of an FDT instant, against the truth (ms)."""
    tm = report.time
    t_fdt = float(take.fdt_time(t_true))
    camera = t_fdt + tm["offset_s"] + tm["drift_ppm"] * 1e-6 * (t_fdt - tm["reference_s"])
    return (camera - t_true) * 1000


@unittest.skipIf(ezc3d is None, "ezc3d and numpy not installed (pip install 'movetrics-fdt[c3d]')")
class MergeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.dir = Path(self._dir.name)

    def tearDown(self) -> None:
        self._dir.cleanup()

    def merge(self, take, recording=None, name="take", camera_kwargs=None, **kwargs) -> mocap.MergeReport:
        camera = take.write_camera(self.dir / f"{name}.c3d", **(camera_kwargs or {}))
        return mocap.merge_c3d(camera, recording if recording is not None else take.recording(),
                               self.dir / f"{name}-out.c3d", **kwargs)

    def assert_plate(self, report: mocap.MergeReport, take, number: int, orientation: str = "taps") -> dict:
        entry = next(p for p in report.plates if p["fdt_plate"] == number)
        truth = take.plate(number)
        self.assertEqual(entry["orientation"], orientation)
        self.assertGreater(float(np.dot(entry["x_axis"], truth.x_axis)), 0.9999)
        self.assertGreater(float(np.dot(entry["y_axis"], truth.y_axis)), 0.9999)
        self.assertLess(float(np.linalg.norm(np.asarray(entry["centre_mm"]) - truth.centre)), 0.5)
        return entry

    def test_taps_place_turn_and_time_a_plate_at_any_turn_and_camera_rate(self) -> None:
        for turn in (0.0, 90.0, 180.0, 270.0, 30.0):
            for camera_rate, fdt_rate in ((100.0, 1000.0), (120.0, 2000.0), (250.0, 2000.0)):
                with self.subTest(turn=turn, camera=camera_rate, fdt=fdt_rate):
                    take = tap_take(plates=[TruePlate(1, (400.0, 250.0), turn)], camera_rate=camera_rate,
                                    fdt_rate=fdt_rate)
                    report = self.merge(take)
                    self.assertEqual(report.verdict, "PASS", report.text())
                    self.assertEqual(report.time["method"], "taps")
                    self.assertLess(abs(_mapping_error_ms(report, take, 3.0)), 0.5)
                    entry = self.assert_plate(report, take, 1)
                    self.assertLess(entry["cop_tip_rms_mm"], 1.0)
                    self.assertGreater(entry["other_way_rms_mm"], 100.0)
                    rate = report.output["analog_rate_hz"]
                    self.assertEqual(rate % camera_rate, 0)
                    self.assertGreaterEqual(rate, fdt_rate)

    def test_written_plate_reads_back_with_the_cop_under_the_rod_tip(self) -> None:
        take = tap_take()
        report = self.merge(take)
        self.assertEqual(report.checks["markers_unchanged"], "yes")
        self.assertLess(report.checks["readback_cop_max_mm"], 0.01)
        c3d = ezc3d.c3d(str(self.dir / "take-out.c3d"), extract_forceplat_data=True)
        platform = c3d["data"]["platform"][0]
        rate = c3d["parameters"]["ANALOG"]["RATE"]["value"][0]
        first = c3d["header"]["points"]["first_frame"] / c3d["parameters"]["POINT"]["RATE"]["value"][0]
        for tap in take.taps:
            k = int(round((tap.t + tap.hold_s / 2 - first) * rate))
            cop = platform["center_of_pressure"][:, k]
            force = platform["force"][:, k]
            point = take.plate(1).lab(tap.x_m, tap.y_m)
            self.assertLess(float(np.linalg.norm(cop[:2] - point[:2])), 1.0)
            self.assertAlmostEqual(float(cop[2]), 0.0, places=2)
            # Ground reaction: up, the size of the press.
            self.assertGreater(force[2], 0.95 * tap.peak_n)
        merge = c3d["parameters"]["MOVETRICS_MERGE"]
        self.assertEqual(merge["FORMAT"]["value"][0], mocap.MERGE_FORMAT)
        self.assertEqual(merge["TIME_METHOD"]["value"][0], "taps")
        self.assertLess(float(merge["COP_TIP_RMS_MM"]["value"][0]), 1.0)

    def test_drift_is_fitted_from_taps_spread_over_a_long_take(self) -> None:
        taps = [Tap(1.0 + 3.1 * k + 0.4 * (k % 3), 1, (0.12, -0.13, -0.10, 0.14)[k % 4], (0.22, 0.20, -0.24, -0.21)[k % 4])
                for k in range(12)]
        take = tap_take(taps=taps, duration_s=40.0, fdt_ppm=80.0)
        report = self.merge(take)
        tm = report.time
        self.assertTrue(tm["drift_fitted"])
        self.assertLess(abs(tm["drift_ppm"] + 80.0), max(15.0, tm["drift_uncertainty_ppm"]))
        for t in (1.0, 20.0, 38.0):
            self.assertLess(abs(_mapping_error_ms(report, take, t)), 1.0)

    def test_sync_in_start_edge_and_frame_train(self) -> None:
        take = tap_take(fdt_ppm=50.0)
        start = self.merge(take, take.recording(edges="start"), name="start")
        self.assertEqual(start.time["method"], "edges")
        self.assertLess(abs(_mapping_error_ms(start, take, 0.0)), 0.01)
        self.assertEqual(start.verdict, "PASS_WITH_WARNINGS")  # one edge: the sync output's delay is unknown
        self.assertTrue(any("rod taps against the edges" in c for c in start.time["cross_checks"]))
        frames = self.merge(take, take.recording(edges="frames"), name="frames")
        self.assertEqual(frames.verdict, "PASS", frames.text())
        self.assertAlmostEqual(frames.time["drift_ppm"], -50.0, delta=0.5)
        for t in (0.0, 5.9):
            self.assertLess(abs(_mapping_error_ms(frames, take, t)), 0.01)

    def test_setup_from_a_tap_take_places_later_takes_and_corrects_the_trigger(self) -> None:
        setup = self.dir / "lab.json"
        calibration = tap_take()
        report = self.merge(calibration, calibration.recording(trigger_latency_s=0.012), name="calib",
                            save_setup=setup)
        self.assertEqual(report.output["setup"], "lab.json")
        saved = json.loads(setup.read_text())
        self.assertEqual(saved["format"], mocap.SETUP_FORMAT)
        self.assertAlmostEqual(saved["trigger_latency_ms"], 12.0, delta=1.0)
        # A later take: no rod, plates still marked; the trigger is the only clock link.
        walk = tap_take(taps=[], top_name=None, tip_name="LHEE")
        with self.assertRaises(mocap.MergeError) as refused:
            self.merge(walk, walk.recording(trigger_latency_s=0.012), name="walk-alone")
        self.assertIn("which way round", " ".join(refused.exception.report.errors))
        later = self.merge(walk, walk.recording(trigger_latency_s=0.012), name="walk", setup=setup)
        self.assertEqual(later.verdict, "PASS_WITH_WARNINGS")
        self.assertEqual(later.time["method"], "trigger")
        self.assertLess(abs(_mapping_error_ms(later, walk, 2.0)), 1.0)
        self.assert_plate(later, walk, 1, orientation="setup")

    def test_setup_alone_places_plates_without_corner_markers(self) -> None:
        setup = self.dir / "lab.json"
        calibration = tap_take()
        self.merge(calibration, name="calib", save_setup=setup)
        bare = tap_take(taps=[], top_name=None, tip_name="LHEE", plates=calibration.plates)
        bare.corner_names = {1: ["x1", "x2", "x3", "x4"]}
        camera = bare.write_camera(self.dir / "bare.c3d")
        # Drop the corner markers from the file: keep HEAD, C7 and the heel only.
        c3d = ezc3d.c3d(str(camera))
        keep = [k for k, label in enumerate(c3d["parameters"]["POINT"]["LABELS"]["value"]) if not label.startswith("x")]
        c3d["parameters"]["POINT"]["LABELS"]["value"] = [c3d["parameters"]["POINT"]["LABELS"]["value"][k] for k in keep]
        c3d["data"]["points"] = c3d["data"]["points"][:, keep]
        del c3d["data"]["meta_points"]
        c3d.write(str(camera))
        report = mocap.merge_c3d(camera, bare.recording(), self.dir / "bare-out.c3d", setup=setup, fdt_start_ms=-500.0)
        self.assertEqual(report.plates[0]["source"], "setup")
        self.assertLess(abs(_mapping_error_ms(report, bare, 1.0)), 0.01)
        self.assertEqual(report.verdict, "PASS_WITH_WARNINGS")  # the offset by hand is not checked

    def test_a_plate_moved_since_its_setup_is_not_placed_silently(self) -> None:
        setup = self.dir / "lab.json"
        calibration = tap_take()
        self.merge(calibration, name="calib", save_setup=setup)
        plate = calibration.plates[0]
        moved = tap_take(taps=[], top_name=None, tip_name="LHEE",
                         plates=[TruePlate(plate.number, (plate.centre_mm[0] + 200.0, plate.centre_mm[1]), plate.turn_deg)])
        camera = moved.write_camera(self.dir / "moved.c3d")
        report = mocap.merge_c3d(camera, moved.recording(), self.dir / "moved-out.c3d", setup=setup, fdt_start_ms=-500.0)
        self.assertEqual(report.plates[0]["source"], "setup")
        self.assertTrue(any("200 mm from it" in w for w in report.warnings), report.warnings)
        self.assertEqual(report.verdict, "PASS_WITH_WARNINGS")

    def test_two_plates_without_taps_names_or_setup_say_what_is_missing(self) -> None:
        take = tap_take(taps=[Tap(1.0, 1, 0.1, 0.2), Tap(2.0, 2, -0.1, 0.2)], tip_name="LHEE", top_name=None,
                        plates=[TruePlate(1, (400.0, 250.0), 0.0), TruePlate(2, (900.0, 250.0), 0.0)])
        camera = take.write_camera(self.dir / "two.c3d")
        with self.assertRaises(mocap.MergeError) as refused:
            mocap.merge_c3d(camera, take.recording(), None, fdt_start_ms=-500.0)
        self.assertIn("nothing says which one is this plate", str(refused.exception))

    def test_a_setup_that_does_not_fit_the_take_is_refused(self) -> None:
        take = tap_take(taps=[], tip_name="LHEE", top_name=None)
        camera = take.write_camera(self.dir / "bare.c3d")
        plate = take.plates[0]
        good = {"format": mocap.SETUP_FORMAT, "plates": [{"fdt_plate": 1, "centre_mm": [*plate.centre_mm, 0.0],
                                                          "x_axis": plate.x_axis.tolist(), "y_axis": plate.y_axis.tolist()}]}
        report = mocap.merge_c3d(camera, take.recording(), None, setup=good, fdt_start_ms=-500.0)
        self.assertEqual(report.plates[0]["orientation"], "setup")
        # Turned by 90 deg against the markers: only taps could say which way round it lies now.
        across = json.loads(json.dumps(good))
        across["plates"][0].update(x_axis=(-plate.y_axis).tolist(), y_axis=plate.x_axis.tolist())
        with self.assertRaises(mocap.MergeError) as turned:
            mocap.merge_c3d(camera, take.recording(), None, setup=across, fdt_start_ms=-500.0)
        self.assertIn("turned by 90 deg against the setup", str(turned.exception))
        # x cross y pointing up is not a plate frame in this lab.
        upward = json.loads(json.dumps(good))
        upward["plates"][0]["y_axis"] = (-plate.y_axis).tolist()
        with self.assertRaises(mocap.MergeError) as flipped:
            mocap.merge_c3d(camera, take.recording(), None, setup=upward, fdt_start_ms=-500.0)
        self.assertIn("x cross y pointing down", str(flipped.exception))
        # Axes that are not unit vectors at right angles, and a setup missing its axes.
        for broken in ({"x_axis": [1.0, 0.0, 0.0], "y_axis": [1.0, 0.0, 0.0]}, {"x_axis": [2.0, 0.0, 0.0]}):
            bad = json.loads(json.dumps(good))
            bad["plates"][0].update(broken)
            with self.assertRaises(mocap.MergeError) as invalid:
                mocap.merge_c3d(camera, take.recording(), None, setup=bad, fdt_start_ms=-500.0)
            self.assertIn("no valid frame", str(invalid.exception))
        missing = {"format": mocap.SETUP_FORMAT, "plates": [{"fdt_plate": 1, "centre_mm": [0.0, 0.0, 0.0]}]}
        with self.assertRaises(mocap.MergeError) as incomplete:
            mocap.merge_c3d(camera, take.recording(), None, setup=missing, fdt_start_ms=-500.0)
        self.assertIn("not one saved by merge-c3d", str(incomplete.exception))

    def test_plates_are_told_apart_and_turned_by_their_taps(self) -> None:
        taps = [Tap(1.0, 1, 0.12, 0.22), Tap(1.8, 2, -0.1, 0.2), Tap(2.7, 1, -0.12, -0.2), Tap(3.5, 2, 0.13, -0.21),
                Tap(4.4, 1, 0.1, -0.25), Tap(5.2, 2, -0.12, -0.22)]
        for left, right in (((1, 0.0), (2, 0.0)), ((1, 180.0), (2, 0.0)), ((2, 0.0), (1, 180.0))):
            with self.subTest(left=left, right=right):
                take = tap_take(plates=[TruePlate(left[0], (0.0, 0.0), left[1]), TruePlate(right[0], (352.0, 0.0), right[1])],
                                taps=taps)
                report = self.merge(take)
                self.assertEqual(report.verdict, "PASS", report.text())
                for number in (1, 2):
                    self.assert_plate(report, take, number)

    def test_named_corners_and_a_camera_file_with_its_own_analog_and_plate(self) -> None:
        take = tap_take()
        take.corner_names = {1: ["Q1", "Q2", "Q3", "Q4"]}
        report = self.merge(take, corners={1: ["Q3", "Q1", "Q4", "Q2"]},
                            camera_kwargs={"analog_rate": 1000.0, "emg": True, "vendor_plate": True})
        self.assertEqual(report.checks["camera_analog_unchanged"], "yes")
        self.assertEqual(report.checks["camera_plates_unchanged"], "yes")
        self.assertEqual(report.output["c3d_plates"], [2])
        self.assertEqual(report.output["analog_rate_hz"], 1000.0)
        self.assertEqual(report.output["first_channel"], 8)
        c3d = ezc3d.c3d(str(self.dir / "take-out.c3d"), extract_forceplat_data=True)
        self.assertEqual(len(c3d["data"]["platform"]), 2)
        self.assertEqual(c3d["parameters"]["ANALOG"]["LABELS"]["value"][7], "Movetrics.Fx1")
        self.assertAlmostEqual(abs(float(c3d["data"]["platform"][0]["force"][2, 50])), 500.0, places=3)

    def test_a_camera_file_in_xingyings_conventions(self) -> None:
        # As NOKOV XINGYING writes its plates (one 4.7 take read field by field, docs/24): two type-2 plates of six
        # channels, the force on the plate stored with ANALOG:SCALE -1 on every channel (so a reader gets the ground
        # reaction), moments in Nmm about the top surface centre, ORIGIN 0, ZERO 1 1 and an empty CAL_MATRIX.
        from movetrics_fdt.writers import _int_parameter

        take = tap_take()
        camera = take.write_camera(self.dir / "xingying.c3d")
        c3d = ezc3d.c3d(str(camera))
        samples = c3d["data"]["points"].shape[2] * 5  # 1000 Hz analog, 200 Hz camera
        on_plate = np.zeros((12, samples))
        on_plate[2] = 500.0  # plate A: 500 N at its centre
        on_plate[8], on_plate[10] = 300.0, -30000.0  # plate B: 300 N, 100 mm along its +x: My = -x Fz (Nmm)
        analog = c3d["parameters"]["ANALOG"]
        analog["RATE"]["value"] = [1000.0]
        analog["LABELS"]["value"] = [f"{name}{plate}" for plate in (1, 2) for name in ("Fx", "Fy", "Fz", "Mx", "My", "Mz")]
        analog["UNITS"]["value"] = ["N", "N", "N", "Nmm", "Nmm", "Nmm"] * 2
        c3d["data"]["analogs"] = on_plate[None]
        del c3d["data"]["meta_points"]
        c3d.write(str(camera))  # now ANALOG:SCALE has a value per channel
        c3d = ezc3d.c3d(str(camera))
        c3d["parameters"]["ANALOG"]["SCALE"]["value"] = [-1.0] * 12
        c3d["data"]["analogs"] = (-on_plate)[None]  # ezc3d holds scaled values: it stores these divided by -1
        del c3d["data"]["meta_points"]
        _int_parameter(c3d, "FORCE_PLATFORM", "USED", [2])
        _int_parameter(c3d, "FORCE_PLATFORM", "TYPE", [2, 2])
        _int_parameter(c3d, "FORCE_PLATFORM", "ZERO", [1, 1])
        _int_parameter(c3d, "FORCE_PLATFORM", "CHANNEL", list(range(1, 13)), [6, 2])

        def corners(x: float, y: float) -> np.ndarray:  # plate x along the lab's x, plate y against the lab's y
            return np.array([[x + 230, y - 255, 0], [x - 230, y - 255, 0], [x - 230, y + 255, 0], [x + 230, y + 255, 0]],
                            dtype=float).T

        c3d.add_parameter("FORCE_PLATFORM", "CORNERS", np.stack([corners(2000, 0), corners(2000, -700)], axis=2))
        c3d.add_parameter("FORCE_PLATFORM", "ORIGIN", np.zeros((3, 2)))
        c3d.add_parameter("FORCE_PLATFORM", "CAL_MATRIX", np.zeros((6, 6, 0)))
        c3d.write(str(camera))
        report = mocap.merge_c3d(camera, take.recording(), self.dir / "xingying-out.c3d")
        self.assertEqual(report.verdict, "PASS", report.text())
        for check in ("markers_unchanged", "camera_analog_unchanged", "camera_plates_unchanged"):
            self.assertEqual(report.checks[check], "yes", check)
        back = ezc3d.c3d(str(self.dir / "xingying-out.c3d"), extract_forceplat_data=True)
        analog, platform = back["parameters"]["ANALOG"], back["parameters"]["FORCE_PLATFORM"]
        self.assertEqual(list(analog["SCALE"]["value"]), [-1.0] * 12 + [1.0] * 6)
        self.assertEqual(list(analog["UNITS"]["value"]), ["N", "N", "N", "Nmm", "Nmm", "Nmm"] * 3)
        self.assertEqual((list(platform["TYPE"]["value"]), list(platform["ZERO"]["value"])), ([2, 2, 2], [1, 1]))
        self.assertEqual(np.asarray(platform["CAL_MATRIX"]["value"]).size, 0)  # left as XINGYING wrote it
        theirs_a, theirs_b, ours = back["data"]["platform"]
        # Every plate gives the ground reaction, up in the lab: theirs as XINGYING meant it, ours the same way.
        np.testing.assert_allclose(theirs_a["force"][2], 500.0)
        np.testing.assert_allclose(theirs_b["force"][2], 300.0)
        np.testing.assert_allclose(theirs_b["center_of_pressure"][:, 100], [2100.0, -700.0, 0.0], atol=1e-6)
        self.assertGreater(float(ours["force"][2].max()), 145.0)  # the 150 N taps
        self.assertGreater(float(ours["force"][2].max()), -float(ours["force"][2].min()) * 10)
        self.assertLess(report.checks["readback_cop_max_mm"], 0.01)

    def test_a_camera_file_with_more_than_255_analog_channels(self) -> None:
        # C3D dimensions are one byte: past 255 channels the lists continue in LABELS2, UNITS2, SCALE2 ...
        take = tap_take()
        camera = take.write_camera(self.dir / "take.c3d")
        c3d = ezc3d.c3d(str(camera))
        frames = c3d["data"]["points"].shape[2]
        c3d["parameters"]["ANALOG"]["RATE"]["value"] = [1000.0]
        c3d["parameters"]["ANALOG"]["LABELS"]["value"] = [f"EMG{k}" for k in range(300)]
        c3d["data"]["analogs"] = np.random.default_rng(3).normal(size=(1, 300, frames * 5))
        del c3d["data"]["meta_points"]
        c3d.write(str(camera))
        before = ezc3d.c3d(str(camera))["data"]["analogs"][0]
        report = mocap.merge_c3d(camera, take.recording(), self.dir / "big-out.c3d")
        self.assertEqual(report.checks["camera_analog_unchanged"], "yes")
        back = ezc3d.c3d(str(self.dir / "big-out.c3d"), extract_forceplat_data=True)
        analog = back["parameters"]["ANALOG"]
        self.assertEqual(back["data"]["analogs"].shape[1], 306)
        self.assertEqual(list(analog["LABELS2"]["value"])[-6:], [f"Movetrics.{n}1" for n in ("Fx", "Fy", "Fz", "Mx", "My", "Mz")])
        self.assertEqual(len(analog["UNITS2"]["value"]), 51)
        np.testing.assert_array_equal(back["data"]["analogs"][0][:300], before)
        self.assertLess(report.checks["readback_cop_max_mm"], 0.01)

    def test_a_file_whose_plates_point_past_its_channels_does_not_read_ours(self) -> None:
        take = tap_take()
        camera = take.write_camera(self.dir / "take.c3d", analog_rate=1000.0, vendor_plate=True)
        c3d = ezc3d.c3d(str(camera))
        from movetrics_fdt.writers import _int_parameter

        _int_parameter(c3d, "FORCE_PLATFORM", "CHANNEL", [3, 4, 5, 6, 7, 8], [6, 1])  # 6 channels, plate reads 3-8
        c3d.write(str(camera))
        report = mocap.merge_c3d(camera, take.recording(), self.dir / "out.c3d")
        self.assertEqual(report.output["first_channel"], 9)
        self.assertIn("empty channel", " ".join(report.repairs))
        self.assertEqual(report.verdict, "PASS_WITH_WARNINGS")

    def test_metres_and_a_cropped_camera_file(self) -> None:
        take = tap_take(camera_first_frame=40)
        report = self.merge(take, camera_kwargs={"units": "m"})
        self.assertEqual(report.verdict, "PASS", report.text())
        self.assertLess(abs(_mapping_error_ms(report, take, 2.0)), 0.5)
        self.assert_plate(report, take, 1)
        c3d = ezc3d.c3d(str(self.dir / "take-out.c3d"), extract_forceplat_data=True)
        self.assertEqual(c3d["parameters"]["ANALOG"]["UNITS"]["value"][3], "Nm")
        self.assertLess(report.checks["readback_cop_max_mm"], 0.01)

    def test_fdt_files_written_by_the_sdk_carry_their_edges_and_trigger(self) -> None:
        take = tap_take()
        recording = take.recording(edges="start", trigger_latency_s=0.01)
        write_c3d(recording, self.dir / "fdt.c3d")
        write_csv(recording, self.dir / "fdt.csv")
        (self.dir / "fdt.nokov.json").write_text(json.dumps(recording.metadata["nokov"]))
        for source in ("fdt.c3d", "fdt.csv"):
            with self.subTest(source=source):
                fdt = mocap.read_fdt_recording(self.dir / source)
                self.assertAlmostEqual(fdt.trigger_start_s, recording.metadata["nokov"]["start_fdt_s"], places=6)
                self.assertEqual(len([e for e in fdt.recording.events if e.name == "sync_in_rise"]), 1)
                for name in ("fx", "fy", "fz", "mx", "my", "mz"):
                    np.testing.assert_allclose(fdt.recording.plates[1][name], recording.plates[1][name], atol=1e-3)
                report = self.merge(take, str(self.dir / source), name=source.replace(".", "-"))
                self.assertEqual(report.time["method"], "edges")
                self.assertAlmostEqual(report.time["trigger_latency_ms"], 10.0, delta=0.5)

    def test_refusals_say_why(self) -> None:
        walk = tap_take(taps=[], top_name=None, tip_name="LHEE")
        cases = {
            "no clock link": (walk.recording(), {}, "no way to line up the clocks"),
            "no orientation": (walk.recording(edges="start"), {}, "which way round"),
            "hole": (tap_take().recording(gap=(2.5, 2.52)), {}, "holes"),
            "no overlap": (walk.recording(), {"fdt_start_ms": 60_000.0}, "do not overlap"),
            "bad align": (walk.recording(), {"align": "psychic"}, "align must be"),
        }
        for name, (recording, kwargs, words) in cases.items():
            with self.subTest(name):
                take = tap_take() if name == "hole" else walk
                with self.assertRaises(mocap.MergeError) as refused:
                    self.merge(take, recording, name=name.replace(" ", "-"), **kwargs)
                self.assertIn(words, " ".join(refused.exception.report.errors))
                self.assertEqual(refused.exception.report.verdict, "REJECTED")
                self.assertFalse((self.dir / f"{name.replace(' ', '-')}-out.c3d").exists())

    def test_holes_can_be_bridged_and_are_listed(self) -> None:
        take = tap_take()
        report = self.merge(take, take.recording(gap=(2.5, 2.52)), fill_gaps=True)
        self.assertEqual(report.verdict, "PASS_WITH_WARNINGS")
        self.assertIn("bridged by straight lines", " ".join(report.warnings))

    def test_slanted_pushes_check_the_horizontal_force_signs(self) -> None:
        taps = [Tap(1.0, 1, 0.12, 0.22, lean_deg=20, lean_towards_deg=0), Tap(2.1, 1, -0.13, 0.2, lean_deg=20, lean_towards_deg=90),
                Tap(3.2, 1, -0.1, -0.24, lean_deg=20, lean_towards_deg=200), Tap(4.4, 1, 0.14, -0.21, lean_deg=15, lean_towards_deg=300)]
        take = tap_take(taps=taps)
        good = self.merge(take, name="good")
        shear = good.plates[0]["shear_check"]
        self.assertEqual(shear["pushes"], 4)
        self.assertLess(shear["median_angle_deg"], 5.0)
        self.assertFalse(shear["reversed"])
        with self.assertRaises(mocap.MergeError) as refused:
            self.merge(take, take.recording(swap_shear=True), name="swapped")
        self.assertIn("horizontal force signs look reversed", " ".join(refused.exception.report.errors))

    def test_check_mode_writes_nothing(self) -> None:
        take = tap_take()
        camera = take.write_camera(self.dir / "take.c3d")
        report = mocap.merge_c3d(camera, take.recording(), None)
        self.assertEqual(report.verdict, "PASS")
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["take.c3d"])

    def test_lanczos_resampling_keeps_a_band_limited_signal(self) -> None:
        source_rate, target_rate = 1000.0, 1080.0
        t = np.arange(2000) / source_rate
        values = np.sin(2 * math.pi * 23.0 * t)[None]
        query = np.arange(100, 2000) / target_rate
        out, covered = mocap._lanczos(values, query * source_rate, target_rate / source_rate)
        inside = covered & (query * source_rate > 5) & (query * source_rate < 1990)
        error = np.max(np.abs(out[0][inside] - np.sin(2 * math.pi * 23.0 * query[inside])))
        self.assertLess(error, 1.5e-3)
        # Down to 500 Hz: a 400 Hz tone above the new Nyquist frequency is suppressed, not folded to 100 Hz.
        tone = np.sin(2 * math.pi * 400.0 * t)[None]
        low, _ = mocap._lanczos(tone, np.arange(50, 950) / 500.0 * source_rate, 0.5)
        self.assertLess(float(np.std(low)), 0.1)

    def test_command_line(self) -> None:
        from movetrics_fdt.__main__ import main

        take = tap_take()
        camera = take.write_camera(self.dir / "take.c3d")
        write_csv(take.recording(), self.dir / "fdt.csv")
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["merge-c3d", str(camera), str(self.dir / "fdt.csv"), "--save-setup", str(self.dir / "lab.json")])
        self.assertEqual(code, 0, out.getvalue())
        self.assertIn("Verdict  PASS", out.getvalue())
        self.assertTrue((self.dir / "take-movetrics.c3d").exists())
        self.assertTrue((self.dir / "take-movetrics.c3d.merge.json").exists())
        walk = tap_take(taps=[], top_name=None, tip_name="LHEE")
        camera = walk.write_camera(self.dir / "walk.c3d")
        write_csv(walk.recording(), self.dir / "walk.csv")
        with redirect_stdout(io.StringIO()) as printed:
            code = main(["merge-c3d", str(camera), str(self.dir / "walk.csv"), "--check", "--json"])
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(printed.getvalue())["verdict"], "REJECTED")
        with redirect_stdout(io.StringIO()):
            code = main(["merge-c3d", str(camera), str(self.dir / "walk.csv"), "--setup", str(self.dir / "lab.json"),
                         "--fdt-start-ms", "-500"])
        self.assertEqual(code, 0)


@unittest.skipIf(ezc3d is None or not VENDOR_SAMPLES.is_dir(),
                 "set MOVETRICS_VENDOR_C3D to a folder of camera systems' C3D files to run this")
class VendorFileTests(unittest.TestCase):
    """Our plate written into real camera files: their markers, analogs and plates kept, ours read back. The
    files are not in the repository (licences and personal data); point MOVETRICS_VENDOR_C3D at a local copy."""

    def test_every_readable_vendor_file_takes_our_plate(self) -> None:
        setup = {"format": mocap.SETUP_FORMAT, "plates": [{"fdt_plate": 1, "centre_mm": [5000.0, 5000.0, 0.0],
                                                           "x_axis": [1.0, 0.0, 0.0], "y_axis": [0.0, -1.0, 0.0]}]}
        files = sorted(p for p in VENDOR_SAMPLES.rglob("*") if p.suffix.lower() == ".c3d")
        self.assertTrue(files)
        tried = 0
        with tempfile.TemporaryDirectory() as folder:
            for path in files:
                try:
                    camera = mocap.read_camera_c3d(path)
                except mocap.MergeError:
                    continue
                if camera.frames < 10 or not camera.labels or camera.rate_hz <= 0:
                    continue
                tried += 1
                with self.subTest(file=path.name):
                    take = tap_take(taps=[Tap(0.05, 1, 0.1, 0.1, hold_s=0.02)], duration_s=camera.frames / camera.rate_hz,
                                    fdt_rate=max(camera.analog_rate_hz or 1000.0, 100.0))
                    report = mocap.merge_c3d(camera, take.recording(), Path(folder) / "out.c3d", setup=setup,
                                             fdt_start_ms=-500.0, lab_up="z")
                    self.assertNotEqual(report.verdict, "REJECTED", report.text())
                    self.assertEqual(report.checks["markers_unchanged"], "yes")
                    if camera.analog_channels:
                        self.assertEqual(report.checks["camera_analog_unchanged"], "yes")
        self.assertGreater(tried, 10)


if __name__ == "__main__":
    unittest.main()


@unittest.skipIf(ezc3d is None, "ezc3d and numpy not installed (pip install 'movetrics-fdt[c3d]')")
class StudioC3dPortTests(unittest.TestCase):
    """Studio names C3D analog channels like its CSV columns, by FDT port: an S pair on ports 3 and 4 is p3_/p4_."""

    def test_studio_c3d_with_plates_on_ports_3_and_4_is_read_as_plates_3_and_4(self) -> None:
        names = ["ForceX", "ForceY", "ForceZ", "MomentX", "MomentY", "MomentZ"]
        labels = [f"p{port}_{name}" for port in (3, 4) for name in names]
        c3d = ezc3d.c3d()
        c3d["parameters"]["POINT"]["RATE"]["value"] = [100.0]
        c3d["parameters"]["ANALOG"]["RATE"]["value"] = [1000.0]
        c3d["parameters"]["ANALOG"]["LABELS"]["value"] = labels
        c3d["parameters"]["ANALOG"]["UNITS"]["value"] = ["N"] * 3 + ["Nm"] * 3 + ["N"] * 3 + ["Nm"] * 3
        data = np.zeros((1, len(labels), 100))
        data[0, 2, :] = 400.0
        data[0, 8, :] = 300.0
        c3d["data"]["analogs"] = data
        c3d["data"]["points"] = np.zeros((4, 0, 10))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "studio.c3d"
            c3d.write(str(path))
            take = mocap._read_c3d_fdt(path)
        self.assertEqual(sorted(take.recording.plates), [3, 4])
        self.assertEqual(take.recording.plates[4]["fz"][0], 300.0)
        self.assertEqual(take.source, "studio-c3d")
