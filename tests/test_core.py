"""Regression tests for timestamp alignment, selection and stereo processing."""

import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from cw_replay.audio import (
    DOTNET_EPOCH_TICKS,
    SAMPLE_RATE,
    decode_dxlog_timestamp,
    extract_audio,
    plan_audio,
    spectrogram,
    validate_coverage,
)
from cw_replay.dxlog import parse_time
from cw_replay.models import Clip, Correction, QSO, Recording
from cw_replay.statistics import Statistics, best_window, select_clip


def qso(identifier, time, radio="R1", dupe=False):
    return QSO(identifier, time, "TEST", "40", 7025.0, radio, "14", "EA", False,
               False, dupe, False)


class ClockTests(unittest.TestCase):
    def test_dotnet_utc_binary(self):
        ticks = DOTNET_EPOCH_TICKS + 123456789
        self.assertAlmostEqual(decode_dxlog_timestamp(f"DXLog.net - {ticks | (1 << 62)}"),
                               12.3456789, places=7)

    def test_invalid_comment(self):
        with self.assertRaises(ValueError):
            decode_dxlog_timestamp("unknown")

    def test_qso_utc(self):
        self.assertAlmostEqual(parse_time("1970-01-01T00:00:12.3456789"), 12.345678)
        self.assertEqual(parse_time("1970-01-01T01:00:12+01:00"), 12)


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.qsos = [qso(1, 10), qso(3, 20, "R2"), qso(8, 25, dupe=True), qso(9, 800)]

    def test_select_ids_not_row_numbers(self):
        self.assertEqual(select_clip(self.qsos, 3, 8, 2, 3), Clip(18, 28))
        with self.assertRaises(ValueError):
            select_clip(self.qsos, 2, 8)
        with self.assertRaises(ValueError):
            select_clip(self.qsos, 8, 3)

    def test_best_window(self):
        best = best_window(self.qsos, 20)
        self.assertEqual((best.first, best.last, best.count, best.r1, best.r2), (1, 8, 3, 2, 1))
        self.assertEqual(best_window(self.qsos, 20, True).count, 2)
        self.assertIsNone(best_window([]))

    def test_no_future_contacts_and_rate(self):
        stats = Statistics(self.qsos)
        self.assertEqual(stats.recent(19.99, "R2"), ())
        self.assertEqual(stats.recent(20, "R2")[0].id, 3)
        self.assertEqual(stats.rate(25, 15), 480)
        self.assertEqual(Statistics(self.qsos, True).rate(25, 15), 240)
        self.assertEqual(stats.clip_count(25, 20), 2)

    def test_next_qso_is_independent_for_each_radio(self):
        stats = Statistics(self.qsos)
        self.assertEqual(stats.next_qso(0, "R1").id, 1)
        self.assertEqual(stats.next_qso(0, "R2").id, 3)
        self.assertEqual(stats.next_qso(9.999, "R1").id, 1)
        self.assertEqual(stats.next_qso(10, "R1").id, 8)
        self.assertEqual(stats.recent(10, "R1")[0].id, 1)
        self.assertEqual(stats.next_qso(10, "R2").id, 3)
        self.assertIsNone(stats.next_qso(20, "R2"))
        self.assertIsNone(stats.next_qso(800, "R1"))

    def test_next_qso_includes_duplicates_and_handles_equal_times(self):
        stats = Statistics(self.qsos, valid_only=True)
        self.assertEqual(stats.next_qso(10, "R1").id, 8)
        self.assertEqual(stats.next_qso(25, "R1").id, 9)
        tied = Statistics([qso(1, 10), qso(2, 10), qso(3, 11)])
        self.assertEqual(tied.next_qso(9, "R1").id, 1)
        self.assertEqual(tied.next_qso(10, "R1").id, 3)
        self.assertIsNone(Statistics([]).next_qso(0, "R1"))


class AudioTests(unittest.TestCase):
    def test_gap_and_overlap(self):
        a = Recording(Path("a.mp3"), 10, 5, SAMPLE_RATE)
        b = Recording(Path("b.mp3"), 17, 5, SAMPLE_RATE)
        segments = plan_audio([b, a], Clip(12, 20))
        self.assertEqual([(s.start, s.end) for s in segments], [(12, 15), (15, 17), (17, 20)])
        self.assertEqual(segments[0].position, 2)
        with self.assertRaises(ValueError):
            validate_coverage(segments)
        validate_coverage(segments, True)
        b = Recording(Path("b.mp3"), 14, 6, SAMPLE_RATE)
        segments = plan_audio([b, a], Clip(12, 20))
        self.assertEqual(segments[1].position, 1)
        validate_coverage(segments)

    def test_clock_correction(self):
        a = Recording(Path("a.mp3"), 10, 30, SAMPLE_RATE)
        segment = plan_audio([a], Clip(15, 18), Correction(2, 3.6))[0]
        self.assertAlmostEqual(segment.position, 7.005)

    def test_audio_stereo_and_spectrogram(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "stereo.wav"
            t = np.arange(2 * SAMPLE_RATE) / SAMPLE_RATE
            samples = np.column_stack((0.1 * np.sin(2 * np.pi * 500 * t),
                                       0.2 * np.sin(2 * np.pi * 900 * t)))
            with wave.open(str(path), "wb") as wav:
                wav.setparams((2, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
                wav.writeframes((samples * 32768).astype("<i2").tobytes())
            recording = Recording(path, 10, 2, SAMPLE_RATE)
            clip = Clip(10.5, 11.5)
            plan = plan_audio([recording], clip)
            audio = extract_audio(plan, clip)
            self.assertEqual(audio.shape, (SAMPLE_RATE, 2))
            np.testing.assert_allclose(audio, samples[4000:12000], atol=1 / 32768)
            np.testing.assert_array_equal(extract_audio(plan, clip, swap_channels=True), audio[:, ::-1])
            spectrum = spectrogram(audio)
            self.assertEqual(spectrum.shape[0], 51)
            self.assertNotEqual(spectrum[10, :, 0].argmax(), spectrum[10, :, 1].argmax())


if __name__ == "__main__":
    unittest.main()
