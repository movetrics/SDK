"""Studio export readers against an excerpt of a real Studio export (14 Oct 2026, double platform, 1,000 rows/s).

Fixtures: rows 5,182 to 5,381 of the channels file, cut around the stream's one 41 ms hole (take-off, little load
on plate 1); its first 200 rows (quiet standing on both plates); and the details file without its name, date of
birth, height, weight and exam id.
"""

from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path

from movetrics_fdt.files import read_studio_configuration, read_studio_csv, read_studio_details
from movetrics_fdt.writers import STUDIO_CORNERS_MM, Recording, studio_layout_mm

FIXTURES = Path(__file__).resolve().parent / "fixtures"
CHANNELS = FIXTURES / "studio-2026-10-14-excerpt-channels.csv"
STANDING = FIXTURES / "studio-2026-10-14-start-channels.csv"


class StudioCsvTests(unittest.TestCase):
    def setUp(self) -> None:
        self.recording = read_studio_csv(CHANNELS)

    def test_columns_units_and_plates(self) -> None:
        self.assertEqual(self.recording.plates, ["p1", "p2"])
        self.assertEqual(len(self.recording.time_s), 200)
        self.assertEqual(self.recording.time_s[0], 0.0)
        self.assertEqual(self.recording.columns["comb_ForceZ"][0], 1418.0)
        self.assertEqual(self.recording.columns["p1_COPx"][0], -0.043)

    def test_rate_is_the_median_step_and_the_hole_is_reported(self) -> None:
        self.assertEqual(self.recording.sample_rate_hz, 1000.0)
        gaps = self.recording.gaps
        self.assertEqual(len(gaps), 1)
        self.assertAlmostEqual(gaps[0].length_s, 0.041)

    def test_plate_cop_from_moments_matches_the_recorded_columns_to_the_rounding(self) -> None:
        standing = read_studio_csv(STANDING)
        self.assertEqual(standing.gaps, [])
        self.assertEqual(standing.details, {})  # no partner file for this excerpt
        for plate in ("p1", "p2"):
            xs, ys = standing.plate_cop(plate)
            pairs = [(x, standing.columns[f"{plate}_COPx"][i], y, standing.columns[f"{plate}_COPy"][i])
                     for i, (x, y) in enumerate(zip(xs, ys)) if x is not None and standing.columns[f"{plate}_COPx"][i] is not None]
            self.assertGreater(len(pairs), 100)
            for x, rx, y, ry in pairs:
                # Studio rounds CoP to 1 mm; 1.5 mm leaves room for rounding of the force and moment columns.
                self.assertLess(abs(x - rx), 0.0015)
                self.assertLess(abs(y - ry), 0.0015)

    def test_details_partner_is_read(self) -> None:
        self.assertEqual(self.recording.details["Exam Type"], "CMJ Analysis")
        self.assertEqual(self.recording.details["Configuration Name"], "Double Platform")

    def test_wrong_files_are_refused(self) -> None:
        with self.assertRaises(ValueError):
            read_studio_csv(FIXTURES / "studio-2026-10-14-excerpt-details.csv")
        with self.assertRaises(ValueError):
            read_studio_details(CHANNELS)


class CombinedCopTests(unittest.TestCase):
    def test_combined_cop_is_the_fz_weighted_plate_cop_about_the_middle(self) -> None:
        recording = read_studio_csv(STANDING)
        c = recording.columns
        checked = 0
        for i in range(len(recording.time_s)):
            if None in (c["p1_COPx"][i], c["p2_COPx"][i], c["comb_COPx"][i]):
                continue
            fz1, fz2 = c["p1_ForceZ"][i], c["p2_ForceZ"][i]
            x = (fz1 * (c["p1_COPx"][i] - 0.175) + fz2 * (c["p2_COPx"][i] + 0.175)) / (fz1 + fz2)  # type: ignore[operator]
            self.assertTrue(math.isclose(x, c["comb_COPx"][i], abs_tol=0.002))  # type: ignore[arg-type]
            checked += 1
        self.assertGreater(checked, 100)


# Studio's export format of December 2026: the pN_ prefix is the FDT port, so an F1-3D S pair on ports 3 and 4 writes
# p3_ and p4_ columns, and <stem>-configuration.csv says where each plate stands. The files below are synthetic, in
# the layout of that format (CRLF, [Platforms] section); the plate positions are the ones of the two real exports the
# centres were measured on (S pair at E, 28 and 59 cm; F1-3D pair at N, 0 and 35 cm).
S_PAIR_CONFIGURATION = (
    "[Configuration]\r\nname,S pair\r\n\r\n[Platforms]\r\n"
    "platform_id,x_position,y_position,orientation,model,thickness,is_real_address\r\n"
    "3,28,0,E,single,30,1\r\n4,59,0,E,single,30,1\r\n"
)
F1_PAIR_CONFIGURATION = (
    "[Platforms]\r\nplatform_id,x_position,y_position,orientation,model,thickness,is_real_address\r\n"
    "1,0,0,N,double,30,1\r\n2,35,0,N,double,30,1\r\n"
)


def _write_exam(folder: Path, ports: tuple[int, int], configuration: str | None) -> Path:
    names = ["ForceX", "ForceY", "ForceZ", "MomentX", "MomentY", "MomentZ"]
    header = ["Timestamp"] + [f"p{port}_{name}" for port in ports for name in names] + [f"comb_{name}" for name in names]
    rows = []
    for i in range(20):
        a = [1.0, -2.0, 400.0 + i, 3.0, -4.0, 0.5]
        b = [-1.0, 2.0, 300.0, -3.0, 4.0, 0.25]
        comb = [x + y for x, y in zip(a, b)]
        rows.append([str(10 * i)] + [f"{v:.2f}" for v in a + b + comb])
    channels = folder / "2026-12-14_10_00_00_000_-_Exam-channels.csv"
    channels.write_text("\r\n".join(",".join(r) for r in [header] + rows) + "\r\n", encoding="utf-8")
    (folder / "2026-12-14_10_00_00_000_-_Exam-details.csv").write_text(
        "Field,Value\r\nSample rate (Hz),1000\r\nTimestamp unit,100 us device ticks\r\nCOP threshold (N),50\r\n"
        "Session length (seconds),2.5\r\nRecorded data length (seconds),0.19\r\n", encoding="utf-8")
    if configuration is not None:
        (folder / "2026-12-14_10_00_00_000_-_Exam-configuration.csv").write_text(configuration, encoding="utf-8")
    return channels


class StudioPortsAndConfigurationTests(unittest.TestCase):
    def test_s_pair_on_ports_3_and_4_reads_with_its_layout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            recording = read_studio_csv(_write_exam(Path(tmp), (3, 4), S_PAIR_CONFIGURATION))
        self.assertEqual(recording.plates, ["p3", "p4"])
        self.assertEqual(recording.sample_rate_hz, 1000.0)
        self.assertEqual(recording.configuration["p3"]["model"], "single")
        # Measured on the real export: -0.1551 / +0.1551 m from Studio's comb_ columns.
        self.assertEqual(recording.plate_centres_m(), {"p3": (-0.155, 0.0), "p4": (0.155, 0.0)})
        self.assertEqual(recording.recorded_length_s, 0.19)
        xs, _ = recording.plate_cop("p4")
        self.assertIsNotNone(xs[0])

    def test_recording_from_an_s_pair_keeps_port_numbers_and_gets_s_plate_corners(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            recording = Recording.from_studio(read_studio_csv(_write_exam(Path(tmp), (3, 4), S_PAIR_CONFIGURATION)))
        self.assertEqual(sorted(recording.plates), [3, 4])
        # F1-3D S at E: 0.28 m along the room's x, 0.40 m along its y; centres 0.31 m apart. Its own x points to the back
        # and its own y to the left, so corner 1 (own +x +y) is the left rear one.
        self.assertEqual(recording.layout[3], ((0.0, 0.0, 0.0), (0.0, 400.0, 0.0), (280.0, 400.0, 0.0), (280.0, 0.0, 0.0)))
        self.assertEqual(recording.layout[4][0], (310.0, 0.0, 0.0))
        self.assertEqual(recording.no_twist, {3, 4})

    def test_the_reader_of_the_merge_knows_the_plates_too_and_leaves_the_details_alone(self) -> None:
        from movetrics_fdt.mocap import read_fdt_recording

        with tempfile.TemporaryDirectory() as tmp:
            path = _write_exam(Path(tmp), (3, 4), S_PAIR_CONFIGURATION)
            whole, path_2 = Recording.from_studio(read_studio_csv(path)), Path(tmp) / "other"
            take = read_fdt_recording(path)
            path_2.mkdir()
            bare = read_fdt_recording(_write_exam(path_2, (3, 4), None))
        self.assertEqual((take.recording.no_twist, take.recording.layout), ({3, 4}, whole.layout))
        self.assertTrue(any("twist" in note for note in bare.notes))

    def test_f1_3d_pair_configuration_gives_the_measured_studio_corners(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            studio = read_studio_csv(_write_exam(Path(tmp), (1, 2), F1_PAIR_CONFIGURATION))
        self.assertEqual(studio.plate_centres_m(), {"p1": (-0.175, 0.0), "p2": (0.175, 0.0)})
        self.assertEqual(studio_layout_mm(studio), STUDIO_CORNERS_MM)

    def test_plates_apart_mixed_and_a_combi_stand_where_the_configuration_says(self) -> None:
        head = F1_PAIR_CONFIGURATION[: F1_PAIR_CONFIGURATION.index("1,0,0")]
        cases = {
            "1,0,0,N,double,30,1\r\n2,100,20,N,double,30,1\r\n": {"p1": (-0.5, -0.1), "p2": (0.5, 0.1)},
            # A large plate at N reaches to the right and back of its marked corner, an S plate at E to the left and back.
            "1,0,0,N,double,30,1\r\n2,63,0,E,single,30,1\r\n": {"p1": (-0.1575, 0.05), "p2": (0.1575, -0.05)},
            "1,0,0,N,combi,30,1\r\n": {"p1": (0.0, -0.14), "p2": (0.0, 0.14)},
        }
        for rows, expected in cases.items():
            with tempfile.TemporaryDirectory() as tmp:
                studio = read_studio_csv(_write_exam(Path(tmp), (1, 2), head + rows))
            self.assertEqual(studio.plate_centres_m(), expected)
            self.assertEqual(set(studio_layout_mm(studio)), {1, 2})

    def test_no_guessing_for_unknown_or_missing_plates(self) -> None:
        for text in (S_PAIR_CONFIGURATION.replace("4,59,0,E,single", "4,59,0,E,triple"),
                     S_PAIR_CONFIGURATION.replace("4,59,0,E,single", "6,59,0,E,single"),
                     S_PAIR_CONFIGURATION.replace("4,59,0,E,single", "4,59,0,NE,single")):
            with tempfile.TemporaryDirectory() as tmp:
                exam = read_studio_csv(_write_exam(Path(tmp), (3, 4), text))
                self.assertEqual(exam.plate_centres_m(), {})
                self.assertEqual(Recording.from_studio(exam).layout, {})
        with tempfile.TemporaryDirectory() as tmp:
            bare = read_studio_csv(_write_exam(Path(tmp), (3, 4), None))
            self.assertEqual(bare.plate_centres_m(), {})
            with self.assertRaises(ValueError):
                from movetrics_fdt.writers import write_mot
                write_mot(Recording.from_studio(bare), Path(tmp) / "x.mot")

    def test_old_details_field_names_still_give_the_recorded_length(self) -> None:
        self.assertEqual(read_studio_csv(CHANNELS).recorded_length_s, 10.6)

    def test_configuration_without_platforms_is_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x-configuration.csv"
            path.write_text("[Configuration]\r\nname,x\r\n", encoding="utf-8")
            self.assertEqual(read_studio_configuration(path), {})


if __name__ == "__main__":
    unittest.main()
