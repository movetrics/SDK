"""Writers: CSV + JSON companion, C3D read back with ezc3d (the reader OpenSim 4 uses), OpenSim .mot.

The fixtures are excerpts of a real Studio export (14 Oct 2026); its CoP columns are Studio's own, so the C3D test
checks the written file against Studio's numbers, not against our formula alone."""

import csv
import json
import math
import tempfile
import unittest
from pathlib import Path

from movetrics_fdt.files import read_studio_csv
from movetrics_fdt.mocap import read_fdt_recording
from movetrics_fdt.vocabulary import CHANNELS, Event, Sample, combine
from movetrics_fdt.writers import STUDIO_CORNERS_MM, GapError, Recording, write_c3d, write_csv, write_mot

FIXTURES = Path(__file__).parent / "fixtures"
NO_GAP = FIXTURES / "studio-2026-10-14-start-channels.csv"
WITH_GAP = FIXTURES / "studio-2026-10-14-excerpt-channels.csv"  # one 41 ms hole after row 99

try:
    import ezc3d  # noqa: F401
    import numpy as np
except ImportError:  # pragma: no cover
    ezc3d = None


def plate_from_foot(x, y, right, back, down, twist=0.0):
    """What the FDT measures, in the signs of the vocabulary, when a foot at own (x, y) pushes on the plate. x and right
    count along the plate's own x, y and back along its own y. From mechanics (r x F about the point 30 mm below the top),
    not from the formulas under test."""
    return dict(zip(CHANNELS, (right, -back, down, -(y * down + 0.03 * back), -0.03 * right - x * down, x * back - y * right + twist)))


def steady(rows, rate=1000.0, **more):
    """A recording in which every plate keeps one set of numbers; rows = {plate: channels}, n = how many rows."""
    n = more.pop("n", 5)
    return Recording(rate, [i / rate for i in range(n)], {p: {k: [v] * n for k, v in ch.items()} for p, ch in rows.items()}, **more)


# Plate 1 as usual. Plate 2 lies turned by 180 degrees in the same place, and plate 3 turned by 90 (own x to the back).
TURNED = {1: STUDIO_CORNERS_MM[1], 2: STUDIO_CORNERS_MM[2][2:] + STUDIO_CORNERS_MM[2][:2],
          3: ((700.0, 0.0, 0.0), (700.0, 350.0, 0.0), (1300.0, 350.0, 0.0), (1300.0, 0.0, 0.0))}


class CsvTests(unittest.TestCase):
    def test_comb_is_one_plate_under_all_feet_wherever_the_plates_lie(self):
        # Three feet, each given in the room as (right, back) from the middle of the three plates, and what one large plate
        # there would send. Then the same feet as the three plates see them in their own axes.
        from movetrics_fdt.writers import _pose

        poses = {plate: _pose(plate, corners) for plate, corners in TURNED.items()}
        middle = [sum(p.centre[i] for p in poses.values()) / 3 for i in (0, 1)]
        feet = {1: (0.02, -0.11, 25.0, -40.0, 400.0, 3.0), 2: (-0.05, 0.2, -30.0, 60.0, 500.0, -2.0), 3: (0.1, 0.04, 12.0, 8.0, 300.0, 1.0)}
        rows, total = {}, dict.fromkeys(CHANNELS, 0.0)
        for plate, (x, y, right, back, down, twist) in feet.items():
            pose = poses[plate]
            ax, ay, bx, by = pose.x[0], -pose.x[1], pose.y[0], -pose.y[1]  # own axes in (right, back)
            rows[plate] = plate_from_foot(x * ax + y * ay, x * bx + y * by, right * ax + back * ay, right * bx + back * by, down, twist)
            whole = plate_from_foot(pose.centre[0] - middle[0] + x, middle[1] - pose.centre[1] + y, right, back, down, twist)
            total = {k: total[k] + whole[k] for k in CHANNELS}
        with tempfile.TemporaryDirectory() as tmp:
            text = write_csv(steady(rows, layout=TURNED), Path(tmp) / "x.csv").read_text(encoding="utf-8")
        row = next(csv.DictReader(text.splitlines()))
        for name in CHANNELS:
            self.assertAlmostEqual(float(row[f"comb_{name}"]), total[name], places=9, msg=name)

    @unittest.skipIf(ezc3d is None, "ezc3d not installed (pip install ezc3d)")
    def test_what_is_known_of_the_plates_comes_back_from_both_files(self):
        rows = {p: plate_from_foot(0.03, -0.05, 150.0, 60.0, 700.0) for p in (1, 2, 3)}
        recording = steady(rows, layout=TURNED, no_twist=frozenset({2, 3}))
        with tempfile.TemporaryDirectory() as tmp:
            for path in (write_csv(recording, Path(tmp) / "x.csv"), *write_c3d(recording, Path(tmp) / "x.c3d")):
                back = read_fdt_recording(path).recording
                self.assertEqual(back.no_twist, {2, 3}, path.name)
                np.testing.assert_allclose([back.layout[p] for p in (1, 2, 3)], [TURNED[p] for p in (1, 2, 3)], atol=1e-3)
            # A companion file from before 24 Dec 2026 has the corners in the mirrored room and says nothing of the twist.
            path = Path(tmp) / "x.csv.json"
            old = json.loads(path.read_text())
            del old["no_twist_measured"]
            old["layout_mm"] = {p: [[x, -y, z] for x, y, z in corners] for p, corners in old["layout_mm"].items()}
            path.write_text(json.dumps(old))
            back = read_fdt_recording(Path(tmp) / "x.csv").recording
            np.testing.assert_allclose([back.layout[p] for p in (1, 2, 3)], [TURNED[p] for p in (1, 2, 3)], atol=1e-3)
            path.unlink()
            self.assertTrue(any("twist" in note for note in read_fdt_recording(Path(tmp) / "x.csv").notes))

    def test_an_s_plate_leaves_the_twist_of_the_pair_empty(self):
        rows = {p: plate_from_foot(0.0, 0.0, 50.0, 0.0, 400.0) for p in (1, 2)}
        with tempfile.TemporaryDirectory() as tmp:
            path = write_csv(steady(rows, no_twist=frozenset({2})), Path(tmp) / "x.csv")
            row = next(csv.DictReader(path.read_text().splitlines()))
            meta = json.loads(Path(str(path) + ".json").read_text())
        self.assertEqual((row["comb_mz"], row["comb_fx"]), ("", "100.0"))
        self.assertEqual(meta["no_twist_measured"], [2])

    def test_four_plates_get_their_own_columns_and_no_comb(self):
        # Four-platform firmware (draft 1.2.8.24 to 1.2.8.27): comb_ is Studio's pair of plates 1 and 2 only.
        def channels(fz):
            return {"fx": [1.0], "fy": [2.0], "fz": [fz], "mx": [0.0], "my": [0.0], "mz": [0.0]}

        for plates, comb in (((1, 2, 3, 4), False), ((3, 4), False), ((1, 2), True)):
            with self.subTest(plates=plates):
                recording = Recording(rate_hz=1000.0, t=[0.0], plates={p: channels(400.0) for p in plates})
                with tempfile.TemporaryDirectory() as tmp:
                    header = next(csv.reader((write_csv(recording, Path(tmp) / "x.csv")).open()))
                self.assertEqual([f"p{p}_fz" in header for p in plates], [True] * len(plates))
                self.assertEqual("comb_fz" in header, comb)

    def test_combine_refuses_a_plate_outside_the_pair(self):
        sample = {p: Sample(0.0, p, 1.0, 2.0, 400.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0, (0,) * 6) for p in (1, 3)}
        with self.assertRaises(ValueError):
            combine(sample)

    def test_wide_table_and_companion(self):
        source = read_studio_csv(WITH_GAP, details=False)
        with tempfile.TemporaryDirectory() as tmp:
            path = write_csv(Recording.from_studio(source), Path(tmp) / "x.csv")
            rows = list(csv.DictReader(path.open()))
            meta = json.loads(Path(str(path) + ".json").read_text())
        self.assertEqual(len(rows), 200)
        self.assertEqual(float(rows[0]["p1_fz"]), source.columns["p1_ForceZ"][0])
        self.assertAlmostEqual(float(rows[100]["t"]) - float(rows[99]["t"]), 0.041)  # the hole stays a hole
        self.assertEqual(len(meta["gaps"]), 2)  # one per plate
        self.assertEqual(meta["units"]["mx"], "N*m")
        for i, row in enumerate(rows):  # comb_ equals Studio's combined columns within its rounding
            if row["comb_cop_x"] and source.columns["comb_COPx"][i] is not None:
                self.assertAlmostEqual(float(row["comb_cop_x"]), source.columns["comb_COPx"][i], delta=0.003)
            self.assertAlmostEqual(float(row["comb_fz"]), source.columns["comb_ForceZ"][i], delta=1e-9)

    def test_comb_moments_against_studio_and_the_line_that_corrects_a_file(self):
        # Studio writes comb_ moments with two decimals. mx and my equal ours. Its comb_MomentZ adds the lever of fy where
        # it has to be taken off, as our files did up to vocabulary 1.0.0-draft; docs/19 section 3 gives the line that
        # turns such a column into the right one.
        for name in (NO_GAP, WITH_GAP):
            source = read_studio_csv(name, details=False)
            studio = source.columns
            with tempfile.TemporaryDirectory() as tmp:
                text = write_csv(Recording.from_studio(source), Path(tmp) / "x.csv").read_text(encoding="utf-8")
            rows = list(csv.DictReader(text.splitlines()))
            for i, row in enumerate(rows):
                self.assertAlmostEqual(float(row["comb_mx"]), studio["comb_MomentX"][i], delta=0.011)
                self.assertAlmostEqual(float(row["comb_my"]), studio["comb_MomentY"][i], delta=0.011)
                corrected = studio["comb_MomentZ"][i] + 0.35 * (studio["p1_ForceY"][i] - studio["p2_ForceY"][i])
                self.assertAlmostEqual(float(row["comb_mz"]), corrected, delta=0.011)
            self.assertGreater(max(abs(float(row["comb_mz"]) - studio["comb_MomentZ"][i]) for i, row in enumerate(rows)), 0.5)


@unittest.skipIf(ezc3d is None, "ezc3d not installed (pip install ezc3d)")
class C3dTests(unittest.TestCase):
    def test_ezc3d_reads_studio_cop_back_within_1_mm(self):
        source = read_studio_csv(NO_GAP, details=False)
        with tempfile.TemporaryDirectory() as tmp:
            [path] = write_c3d(Recording.from_studio(source), Path(tmp) / "x.c3d")
            c3d = ezc3d.c3d(str(path), extract_forceplat_data=True)
        self.assertEqual(c3d["parameters"]["ANALOG"]["UNITS"]["value"][3], "Nmm")
        for index, platform in enumerate(c3d["data"]["platform"]):
            plate = index + 1
            centre = platform["corners"].mean(axis=1) / 1000
            cop = platform["center_of_pressure"] / 1000
            checked = 0
            for i in range(len(source.time_s)):
                x, y = source.columns[f"p{plate}_COPx"][i], source.columns[f"p{plate}_COPy"][i]
                if x is None:
                    continue
                self.assertAlmostEqual(cop[0][i] - centre[0], x, delta=0.001)
                self.assertAlmostEqual(centre[1] - cop[1][i], y, delta=0.001)  # Studio's y points back, the room's Y front
                checked += 1
            self.assertGreater(checked, 150)
            self.assertTrue(np.allclose(platform["force"][2], source.columns[f"p{plate}_ForceZ"]))

    def test_a_reader_gets_the_floors_force_on_the_person(self):
        # A foot given in the plate's axes must come back from ezc3d as the opposite force, at the same place in the room.
        foot = (0.06, -0.2, 45.0, -70.0, 650.0, 4.0)  # right half of the plate, towards the front; pushes right and front
        x, y, right, back, down, twist = foot
        with tempfile.TemporaryDirectory() as tmp:
            [path] = write_c3d(steady({p: plate_from_foot(*foot) for p in TURNED}, layout=TURNED), Path(tmp) / "x.c3d")
            platforms = ezc3d.c3d(str(path), extract_forceplat_data=True)["data"]["platform"]
        # Own (x, y back) to the room (X right, Y front) for the plate as it lies, turned by 180, and own x to the back.
        turns = [lambda a, b: (a, -b), lambda a, b: (-a, b), lambda a, b: (-b, -a)]
        for turn, platform, plate in zip(turns, platforms, TURNED, strict=True):
            centre = np.mean(TURNED[plate], axis=0)
            want = (*(-v for v in turn(right, back)), down)
            np.testing.assert_allclose(platform["force"][:, 0], want, atol=1e-3)
            np.testing.assert_allclose(platform["center_of_pressure"][:2, 0], centre[:2] + 1000 * np.array(turn(x, y)), atol=1e-2)
            np.testing.assert_allclose(platform["Tz"][2, 0] / 1000, twist, atol=1e-3)  # up is counter-clockwise: the plate turns the foot back

    def test_an_s_plate_is_written_without_a_twist(self):
        row = plate_from_foot(0.05, 0.03, 60.0, -20.0, 600.0)
        row["mz"] = 0.02 * 60.0  # what the FDT sends instead of a measurement
        with tempfile.TemporaryDirectory() as tmp:
            [path] = write_c3d(steady({1: row}, no_twist=frozenset({1})), Path(tmp) / "x.c3d")
            platform = ezc3d.c3d(str(path), extract_forceplat_data=True)["data"]["platform"][0]
            self.assertEqual(read_fdt_recording(path).recording.no_twist, {1})
        np.testing.assert_allclose(platform["Tz"][:, 0], 0.0, atol=1e-2)

    def test_the_sdk_reads_its_new_files_and_the_old_ones(self):
        rows = {1: plate_from_foot(0.06, -0.2, 45.0, -70.0, 650.0, 4.0)}
        with tempfile.TemporaryDirectory() as tmp:
            [path] = write_c3d(steady(rows), Path(tmp) / "new.c3d")
            old = ezc3d.c3d(str(path))
            old["data"]["analogs"] = -old["data"]["analogs"]
            del old["parameters"]["MOVETRICS"]["ACTS_ON"]
            old.write(str(Path(tmp) / "old.c3d"))
            for name in ("new.c3d", "old.c3d"):
                back = read_fdt_recording(Path(tmp) / name).recording.plates[1]
                for channel in CHANNELS:
                    self.assertAlmostEqual(back[channel][0], rows[1][channel], places=3, msg=f"{name} {channel}")

    def test_more_samples_than_a_file_can_count_frames(self):
        recording = steady({1: plate_from_foot(0.0, 0.0, 0.0, 0.0, 500.0)}, rate=2000.0, n=65_535 * 2 + 9)
        with tempfile.TemporaryDirectory() as tmp:
            [path] = write_c3d(recording, Path(tmp) / "x.c3d")
            c3d = ezc3d.c3d(str(path))
        self.assertEqual(c3d["data"]["analogs"].shape[2], 65_535 * 2 + 6)  # four per frame, the last three make no frame
        self.assertEqual(c3d["parameters"]["ANALOG"]["RATE"]["value"][0], 2000.0)
        self.assertAlmostEqual(c3d["parameters"]["POINT"]["RATE"]["value"][0], 500.0)
        self.assertEqual(c3d["parameters"]["MOVETRICS"]["LEFT_OUT"]["value"][0], 3)

    def test_a_sample_missing_on_one_plate_never_becomes_zero(self):
        recording = steady({1: plate_from_foot(0.0, 0.0, 0.0, 0.0, 400.0), 2: plate_from_foot(0.0, 0.0, 0.0, 0.0, 300.0)}, n=60)
        for channel in recording.plates[2].values():
            channel[20] = channel[21] = channel[59] = math.nan  # a hole of two samples and one at the end
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(GapError):
                write_c3d(recording, Path(tmp) / "x.c3d")
            self.assertEqual(len(write_c3d(recording, Path(tmp) / "x.c3d", gaps="split")), 2)
            [path] = write_c3d(recording, Path(tmp) / "y.c3d", gaps="fill")
            c3d = ezc3d.c3d(str(path))
            lines = write_mot(recording, Path(tmp) / "x.mot", resample=True).read_text().splitlines()
            for channel in recording.plates[2].values():
                channel[20:45] = [math.nan] * 25
            with self.assertRaises(GapError):  # 25 ms is more than may be filled
                write_c3d(recording, Path(tmp) / "z.c3d", gaps="fill")
        np.testing.assert_allclose(c3d["data"]["analogs"][0][8], -300.0)
        self.assertEqual((c3d["data"]["analogs"].shape[2], c3d["parameters"]["MOVETRICS"]["FILLED"]["value"][0]), (59, 2))
        self.assertEqual([float(line.split("\t")[11]) for line in lines[lines.index("endheader") + 2:]], [300.0] * 59)

    def test_a_measured_row_is_never_marked_as_filled_and_a_ragged_end_is_counted(self):
        for start in range(1, 200, 7):  # where the hole and the clock lie decides how a sum of floats is rounded
            t = [12.3 + start / 10 + i / 1000 for i in range(200)]
            gone = set(range(90, 100))
            keep = [i for i in range(200) if i not in gone]
            rec = Recording(1000.0, [t[i] for i in keep], {1: {k: [float(i) for i in keep] for k in CHANNELS}},
                            layout=dict(STUDIO_CORNERS_MM))
            with tempfile.TemporaryDirectory() as tmp:
                [path] = write_c3d(rec, Path(tmp) / "x.c3d", gaps="fill")
                self.assertEqual(ezc3d.c3d(str(path))["parameters"]["MOVETRICS"]["FILLED"]["value"][0], 10, start)
        ragged = steady({1: dict.fromkeys(CHANNELS, 1.0), 2: dict.fromkeys(CHANNELS, 2.0)}, n=50)
        for name in CHANNELS:
            ragged.plates[2][name][:3] = [math.nan] * 3
        with tempfile.TemporaryDirectory() as tmp:
            [path] = write_c3d(ragged, Path(tmp) / "x.c3d")
            self.assertEqual(ezc3d.c3d(str(path))["parameters"]["MOVETRICS"]["TRIMMED"]["value"][0], 3)

    def test_more_events_than_one_list_can_hold(self):
        rec = steady({1: dict.fromkeys(CHANNELS, 1.0)}, n=700)
        rec.events = [Event(t=i / 1000, type=1, name=f"sync_in_{i}") for i in range(600)]
        with tempfile.TemporaryDirectory() as tmp:
            [path] = write_c3d(rec, Path(tmp) / "x.c3d")
            event = ezc3d.c3d(str(path))["parameters"]["EVENT"]
            back = read_fdt_recording(path).recording.events
        self.assertEqual([len(event[key]["value"]) for key in ("LABELS", "LABELS2", "LABELS3")], [255, 255, 90])
        self.assertEqual([e.name for e in back], [e.name for e in rec.events])
        np.testing.assert_allclose([e.t for e in back], [e.t for e in rec.events], atol=1e-6)

    def test_repeated_rows_are_left_out_and_contradicting_ones_refused(self):
        recording = steady({1: plate_from_foot(0.0, 0.0, 0.0, 0.0, 400.0)}, n=20)
        recording.t[10:] = [round(t - 0.001, 6) for t in recording.t[10:]]
        with tempfile.TemporaryDirectory() as tmp:
            [path] = write_c3d(recording, Path(tmp) / "x.c3d")
            self.assertEqual(ezc3d.c3d(str(path))["data"]["analogs"].shape[2], 19)
            recording.plates[1]["fz"][10] = 500.0
            with self.assertRaises(ValueError):
                write_c3d(recording, Path(tmp) / "x.c3d")

    def test_a_layout_that_mirrors_the_room_is_refused(self):
        old = {1: ((350.0, 600.0, 0.0), (0.0, 600.0, 0.0), (0.0, 0.0, 0.0), (350.0, 0.0, 0.0))}  # the SDK's until 24 Dec 2026
        recording = steady({1: plate_from_foot(0.0, 0.0, 0.0, 0.0, 400.0)}, layout=old)
        with tempfile.TemporaryDirectory() as tmp:
            for write in (write_c3d, write_mot):
                with self.assertRaisesRegex(ValueError, "mirror"):
                    write(recording, Path(tmp) / "x")

    def test_gaps_are_refused_or_split_never_hidden(self):
        recording = Recording.from_studio(read_studio_csv(WITH_GAP, details=False))
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(GapError):
                write_c3d(recording, Path(tmp) / "x.c3d")
            parts = write_c3d(recording, Path(tmp) / "x.c3d", gaps="split")
            self.assertEqual([p.name for p in parts], ["x-part1.c3d", "x-part2.c3d"])
            first = ezc3d.c3d(str(parts[1]))["parameters"]["MOVETRICS"]["FIRST_T"]["value"][0]
        self.assertAlmostEqual(first, recording.t[100])  # part 2 keeps its true start time


class MotTests(unittest.TestCase):
    def test_columns_frame_and_external_loads(self):
        recording = Recording.from_studio(read_studio_csv(NO_GAP, details=False))
        with tempfile.TemporaryDirectory() as tmp:
            path = write_mot(recording, Path(tmp) / "trial.mot", external_loads={1: "calcn_l", 2: "calcn_r"})
            lines = path.read_text().splitlines()
            xml = (Path(tmp) / "trial_ExternalLoads.xml").read_text()
        header = lines[lines.index("endheader") + 1].split("\t")
        self.assertEqual(header[:4], ["time", "1_ground_force_vx", "1_ground_force_vy", "1_ground_force_vz"])
        row = dict(zip(header, map(float, lines[lines.index("endheader") + 2].split("\t"))))
        self.assertEqual(row["1_ground_force_vy"], recording.plates[1]["fz"][0])  # OpenSim Y is up
        x, y = recording.cop(1)
        self.assertAlmostEqual(row["1_ground_force_px"], 0.175 + x[0], places=6)
        self.assertAlmostEqual(row["1_ground_force_pz"], -(0.300 - y[0]), places=6)  # OpenSim's z points back, like y
        self.assertIn("<applied_to_body>calcn_r</applied_to_body>", xml)

    def test_torque_is_the_twist_of_the_foot_and_nothing_else(self):
        # From the foot, not from the formula under test. A foot stands x to the right of and y behind the middle of its
        # plate, pushes to the right, to the back and down, and twists clockwise seen from above. In these directions the
        # FDT's own numbers are r x F about the point 30 mm below the top; fy and mx are turned
        # for the vocabulary. A push beside the middle is no twist: up to 23 Dec 2026 its part along y came out doubled.
        feet = [(0.0, 0.0, 0.0, 0.0, 700.0, 0.0), (0.10, 0.0, 0.0, 100.0, 700.0, 0.0), (0.0, -0.20, 100.0, 0.0, 700.0, 0.0),
                (-0.05, 0.15, -80.0, 120.0, 650.0, 0.0), (-0.05, 0.15, -80.0, 120.0, 650.0, 6.5), (0.12, 0.2, 30.0, -90.0, 300.0, -3.0)]
        channels = {name: [] for name in ("fx", "fy", "fz", "mx", "my", "mz")}
        for x, y, right, back, down, twist in feet:
            values = (right, -back, down, -(y * down + 0.03 * back), -0.03 * right - x * down, x * back - y * right + twist)
            for name, value in zip(channels, values):
                channels[name].append(value)
        times = [i / 1000 for i in range(len(feet))]
        with tempfile.TemporaryDirectory() as tmp:
            lines = write_mot(Recording(1000.0, times, {1: channels}), Path(tmp) / "t.mot").read_text().splitlines()
        head = lines.index("endheader") + 1
        header = lines[head].split("\t")
        for line, (x, y, right, back, down, twist) in zip(lines[head + 1:], feet, strict=True):
            row = dict(zip(header, map(float, line.split("\t"))))
            # The floor pushes back: OpenSim's x points right, y up, z to the back.
            self.assertEqual([row[f"1_ground_force_v{a}"] for a in "xyz"], [-right, down, -back])
            self.assertAlmostEqual(row["1_ground_torque_y"], twist, places=6)
            self.assertAlmostEqual(row["1_ground_force_px"], 0.175 + x, places=6)
            self.assertAlmostEqual(row["1_ground_force_pz"], y - 0.300, places=6)

    def test_a_turned_plate_pushes_the_same_way_in_the_room(self):
        foot = {1: (0.1, 0.05, 40.0, -30.0), 2: (-0.1, -0.05, -40.0, 30.0)}  # the same foot, as both plates see it
        rows = {p: plate_from_foot(x, y, right, back, 500.0, 2.0) for p, (x, y, right, back) in foot.items()}
        with tempfile.TemporaryDirectory() as tmp:
            lines = write_mot(steady(rows, layout=TURNED), Path(tmp) / "t.mot").read_text().splitlines()
        head = lines.index("endheader") + 1
        row = dict(zip(lines[head].split("\t"), map(float, lines[head + 1].split("\t"))))
        for name, want in (("force_vx", -40.0), ("force_vy", 500.0), ("force_vz", 30.0), ("force_pz", -0.25), ("torque_y", 2.0)):
            self.assertAlmostEqual(row[f"1_ground_{name}"], want, places=6)
            self.assertAlmostEqual(row[f"2_ground_{name}"], want, places=6)
        self.assertAlmostEqual(row["2_ground_force_px"] - row["1_ground_force_px"], 0.35, places=6)

    def test_gap_needs_resample_and_is_flagged(self):
        recording = Recording.from_studio(read_studio_csv(WITH_GAP, details=False))
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(GapError):
                write_mot(recording, Path(tmp) / "t.mot")
            lines = write_mot(recording, Path(tmp) / "t.mot", resample=True).read_text().splitlines()
        header = lines[lines.index("endheader") + 1].split("\t")
        flags = [int(line.split("\t")[-1]) for line in lines[lines.index("endheader") + 2:]]
        self.assertEqual(header[-1], "filled")
        self.assertEqual(sum(flags), 40)  # 41 ms hole at 1,000 rows/s: 40 rows filled
        self.assertEqual(len(flags), 240)


if __name__ == "__main__":
    unittest.main()


@unittest.skipIf(ezc3d is None, "ezc3d not installed (pip install ezc3d)")
class K5FixtureTests(unittest.TestCase):
    """The shared C3D fixture (contract K5): the Cloud writer runs the same file through its own tests."""

    def test_written_c3d_matches_the_k5_fixture(self):
        fixture = json.loads((FIXTURES / "k5_c3d_cop.json").read_text())
        source = read_studio_csv(NO_GAP, details=False)
        with tempfile.TemporaryDirectory() as tmp:
            [path] = write_c3d(Recording.from_studio(source), Path(tmp) / "x.c3d")
            c3d = ezc3d.c3d(str(path), extract_forceplat_data=True)
        self.assertEqual(list(c3d["parameters"]["FORCE_PLATFORM"]["ORIGIN"]["value"][:, 0]),
                         fixture["convention"]["FORCE_PLATFORM:ORIGIN_mm"])
        for index, platform in enumerate(c3d["data"]["platform"]):
            centre = platform["corners"].mean(axis=1) / 1000
            cop = platform["center_of_pressure"] / 1000
            by_time = {round(t, 4): i for i, t in enumerate(source.time_s)}
            for t, studio_x, studio_y, room_x, room_y in fixture["plates"][str(index + 1)]:
                i = by_time[t]
                self.assertAlmostEqual(cop[0][i] - centre[0], studio_x, delta=fixture["tolerance_m"])
                self.assertAlmostEqual(centre[1] - cop[1][i], studio_y, delta=fixture["tolerance_m"])
                self.assertAlmostEqual(cop[0][i] - centre[0], room_x, delta=1e-4)
                self.assertAlmostEqual(cop[1][i] - centre[1], room_y, delta=1e-4)
