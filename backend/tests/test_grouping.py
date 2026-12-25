"""Unit tests for M6 best-effort 10m Haversine candidate task grouping."""

from types import SimpleNamespace
import unittest

from app.services.grouping import assign_cleanup_task, haversine_distance_meters


def _task_factory(**kwargs):
    kwargs.setdefault("id", f"task-{len(kwargs)}-{kwargs['primary_class']}")
    return SimpleNamespace(**kwargs)


class TestCandidateTaskGrouping(unittest.TestCase):
    def test_haversine_distance_meters(self) -> None:
        # Identical points -> 0m
        self.assertAlmostEqual(
            haversine_distance_meters(35.681236, 139.767125, 35.681236, 139.767125),
            0.0,
            places=6,
        )
        # ~0.00005 deg latitude is ~5.56m
        dist_5m = haversine_distance_meters(35.681200, 139.767100, 35.681250, 139.767100)
        self.assertGreater(dist_5m, 4.5)
        self.assertLess(dist_5m, 6.5)

        # ~0.0002 deg latitude is ~22.2m
        dist_22m = haversine_distance_meters(35.681200, 139.767100, 35.681400, 139.767100)
        self.assertGreater(dist_22m, 20.0)
        self.assertLess(dist_22m, 25.0)

    def test_creates_new_open_task_and_merges_within_10m(self) -> None:
        tasks = []
        confs = {}

        t1, created1 = assign_cleanup_task(
            tasks,
            detection_id="det-1",
            waste_class="plastic_bottle",
            confidence=0.72,
            frame_utc="2026-12-25T08:00:02Z",
            latitude=35.681200,
            longitude=139.767100,
            gps_match_status="exact",
            is_synthetic_gps=True,
            detection_mode="mock",
            is_mock=True,
            dedup_radius_meters=10.0,
            task_factory=_task_factory,
            confidence_by_detection_id=confs,
        )
        self.assertTrue(created1)
        self.assertEqual(t1.status, "OPEN")
        self.assertEqual(t1.detection_count, 1)
        self.assertEqual(t1.representative_detection_id, "det-1")

        # ~5.5m away, same class & mode, higher confidence, later timestamp -> merges
        t2, created2 = assign_cleanup_task(
            tasks,
            detection_id="det-2",
            waste_class="plastic_bottle",
            confidence=0.91,
            frame_utc="2026-12-25T08:00:05Z",
            latitude=35.681250,
            longitude=139.767100,
            gps_match_status="interpolated",
            is_synthetic_gps=True,
            detection_mode="mock",
            is_mock=True,
            dedup_radius_meters=10.0,
            task_factory=_task_factory,
            confidence_by_detection_id=confs,
        )
        self.assertFalse(created2)
        self.assertIs(t2, t1)
        self.assertEqual(len(tasks), 1)
        self.assertEqual(t1.detection_count, 2)
        self.assertEqual(t1.first_seen_utc, "2026-12-25T08:00:02Z")
        self.assertEqual(t1.last_seen_utc, "2026-12-25T08:00:05Z")
        self.assertEqual(t1.representative_detection_id, "det-2")

    def test_merges_into_in_progress_task(self) -> None:
        existing = SimpleNamespace(
            id="t-ip",
            primary_class="cardboard",
            status="IN_PROGRESS",
            latitude=35.681200,
            longitude=139.767100,
            is_synthetic_gps=True,
            is_mock=True,
            detection_mode="mock",
            detection_count=1,
            representative_detection_id="det-a",
            first_seen_utc="2026-12-25T08:00:00Z",
            last_seen_utc="2026-12-25T08:00:00Z",
            updated_at="2026-12-25T08:00:00Z",
        )
        tasks = [existing]
        task, created = assign_cleanup_task(
            tasks,
            detection_id="det-b",
            waste_class="cardboard",
            confidence=0.80,
            frame_utc="2026-12-25T08:00:03Z",
            latitude=35.681210,
            longitude=139.767100,
            gps_match_status="interpolated",
            is_synthetic_gps=True,
            detection_mode="mock",
            is_mock=True,
            task_factory=_task_factory,
        )
        self.assertFalse(created)
        self.assertIs(task, existing)
        self.assertEqual(existing.detection_count, 2)

    def test_creates_new_task_when_beyond_10m(self) -> None:
        tasks = []
        t1, _ = assign_cleanup_task(
            tasks,
            detection_id="det-1",
            waste_class="plastic_bag",
            confidence=0.8,
            frame_utc="2026-12-25T08:00:00Z",
            latitude=35.681200,
            longitude=139.767100,
            gps_match_status="exact",
            is_synthetic_gps=True,
            detection_mode="mock",
            is_mock=True,
            task_factory=_task_factory,
        )
        t2, created2 = assign_cleanup_task(
            tasks,
            detection_id="det-2",
            waste_class="plastic_bag",
            confidence=0.8,
            frame_utc="2026-12-25T08:00:10Z",
            latitude=35.681400,  # ~22m away
            longitude=139.767100,
            gps_match_status="exact",
            is_synthetic_gps=True,
            detection_mode="mock",
            is_mock=True,
            task_factory=_task_factory,
        )
        self.assertTrue(created2)
        self.assertIsNot(t1, t2)
        self.assertEqual(len(tasks), 2)

    def test_never_merges_into_resolved_or_dismissed(self) -> None:
        for terminal_status in ("RESOLVED", "DISMISSED"):
            tasks = [
                SimpleNamespace(
                    id=f"t-{terminal_status}",
                    primary_class="plastic_bottle",
                    status=terminal_status,
                    latitude=35.681200,
                    longitude=139.767100,
                    is_synthetic_gps=True,
                    is_mock=True,
                    detection_mode="mock",
                    detection_count=1,
                    representative_detection_id="det-old",
                    first_seen_utc="2026-12-25T07:00:00Z",
                    last_seen_utc="2026-12-25T07:00:00Z",
                    updated_at="2026-12-25T07:00:00Z",
                )
            ]
            new_task, created = assign_cleanup_task(
                tasks,
                detection_id="det-new",
                waste_class="plastic_bottle",
                confidence=0.9,
                frame_utc="2026-12-25T08:00:00Z",
                latitude=35.681200,
                longitude=139.767100,
                gps_match_status="exact",
                is_synthetic_gps=True,
                detection_mode="mock",
                is_mock=True,
                task_factory=_task_factory,
            )
            self.assertTrue(created, msg=f"Must not merge into {terminal_status}")
            self.assertEqual(new_task.status, "OPEN")
            self.assertEqual(len(tasks), 2)

    def test_never_mixes_mock_and_real_tasks(self) -> None:
        tasks = [
            SimpleNamespace(
                id="t-mock",
                primary_class="plastic_bottle",
                status="OPEN",
                latitude=35.681200,
                longitude=139.767100,
                is_synthetic_gps=True,
                is_mock=True,
                detection_mode="mock",
                detection_count=1,
                representative_detection_id="det-mock",
                first_seen_utc="2026-12-25T08:00:00Z",
                last_seen_utc="2026-12-25T08:00:00Z",
                updated_at="2026-12-25T08:00:00Z",
            )
        ]
        real_task, created = assign_cleanup_task(
            tasks,
            detection_id="det-real",
            waste_class="plastic_bottle",
            confidence=0.85,
            frame_utc="2026-12-25T08:00:01Z",
            latitude=35.681200,
            longitude=139.767100,
            gps_match_status="exact",
            is_synthetic_gps=True,
            detection_mode="real",
            is_mock=False,
            task_factory=_task_factory,
        )
        self.assertTrue(created)
        self.assertEqual(real_task.detection_mode, "real")
        self.assertFalse(real_task.is_mock)
        self.assertEqual(len(tasks), 2)

    def test_ignores_unmatched_gps_detections(self) -> None:
        tasks = []
        result, created = assign_cleanup_task(
            tasks,
            detection_id="det-unmatched",
            waste_class="other_litter",
            confidence=0.9,
            frame_utc="2026-12-25T08:00:00Z",
            latitude=None,
            longitude=None,
            gps_match_status="unmatched",
            is_synthetic_gps=True,
            detection_mode="mock",
            is_mock=True,
            task_factory=_task_factory,
        )
        self.assertIsNone(result)
        self.assertFalse(created)
        self.assertEqual(tasks, [])


if __name__ == "__main__":
    unittest.main()
