"""Tests for PTS-aware frame sampling and explicit fps_fallback."""

from __future__ import annotations

import unittest

from cv_pipeline.models import VideoReadError
from cv_pipeline.video_reader import RawFrame, sample_frames_from_iterator


class TestVideoReaderSampling(unittest.TestCase):
    def test_monotonic_pts_sampling(self) -> None:
        # Variable-frame-rate PTS timestamps
        frames = [
            RawFrame(frame_index=0, image="f0", pts_sec=0.0, width_px=640, height_px=480),
            RawFrame(frame_index=1, image="f1", pts_sec=0.45, width_px=640, height_px=480),
            RawFrame(frame_index=2, image="f2", pts_sec=1.05, width_px=640, height_px=480),
            RawFrame(frame_index=3, image="f3", pts_sec=1.80, width_px=640, height_px=480),
            RawFrame(frame_index=4, image="f4", pts_sec=2.10, width_px=640, height_px=480),
        ]
        sampled = sample_frames_from_iterator(frames, reported_fps=30.0, sample_interval_sec=1.0)
        self.assertEqual([f.frame_index for f in sampled], [0, 2, 4])
        self.assertTrue(all(f.timestamp_source == "pts" for f in sampled))
        self.assertAlmostEqual(sampled[1].frame_pts_sec, 1.05, places=6)

    def test_missing_pts_triggers_fps_fallback(self) -> None:
        frames = [
            RawFrame(frame_index=0, image="f0", pts_sec=None),
            RawFrame(frame_index=1, image="f1", pts_sec=None),
            RawFrame(frame_index=2, image="f2", pts_sec=None),
            RawFrame(frame_index=3, image="f3", pts_sec=None),
            RawFrame(frame_index=4, image="f4", pts_sec=None),
        ]
        sampled = sample_frames_from_iterator(frames, reported_fps=2.0, sample_interval_sec=1.0)
        self.assertEqual([f.frame_index for f in sampled], [0, 2, 4])
        self.assertTrue(all(f.timestamp_source == "fps_fallback" for f in sampled))
        self.assertAlmostEqual(sampled[1].frame_pts_sec, 1.0, places=6)
        self.assertAlmostEqual(sampled[2].frame_pts_sec, 2.0, places=6)

    def test_non_monotonic_pts_triggers_fps_fallback(self) -> None:
        frames = [
            RawFrame(frame_index=0, image="f0", pts_sec=0.0),
            RawFrame(frame_index=1, image="f1", pts_sec=0.5),
            RawFrame(frame_index=2, image="f2", pts_sec=0.4),  # goes backwards
            RawFrame(frame_index=3, image="f3", pts_sec=1.5),
        ]
        sampled = sample_frames_from_iterator(frames, reported_fps=2.0, sample_interval_sec=1.0)
        self.assertTrue(all(f.timestamp_source == "fps_fallback" for f in sampled))
        self.assertEqual([f.frame_index for f in sampled], [0, 2])
        self.assertAlmostEqual(sampled[1].frame_pts_sec, 1.0, places=6)

    def test_fallback_without_valid_fps_raises(self) -> None:
        frames = [RawFrame(frame_index=0, image="f0", pts_sec=None)]
        with self.assertRaises(VideoReadError):
            sample_frames_from_iterator(frames, reported_fps=0.0, sample_interval_sec=1.0)


if __name__ == "__main__":
    unittest.main()
