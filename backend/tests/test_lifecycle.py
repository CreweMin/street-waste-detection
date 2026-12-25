"""Unit tests for M3 job/task state machines, bbox parsing, and error codes."""

from types import SimpleNamespace
import unittest

from app.errors import (
    INVALID_JOB_STATE,
    INVALID_PATH,
    INVALID_TASK_TRANSITION,
    PROCESS_RESTARTED,
    VALID_ERROR_CODES,
    AppError,
    build_error_payload,
)
from app.services.jobs import (
    JOB_TRANSITIONS,
    validate_job_status,
    validate_job_transition,
)
from app.services.tasks import (
    ACTIVE_TASK_STATUSES_FOR_DEDUP,
    TASK_TRANSITIONS,
    apply_task_update,
    parse_bbox_param,
    validate_task_transition,
)


class TestLifecycleAndTransitions(unittest.TestCase):
    def test_process_restarted_error_code_registered(self) -> None:
        self.assertIn(PROCESS_RESTARTED, VALID_ERROR_CODES)
        payload = build_error_payload(
            PROCESS_RESTARTED,
            "Server restarted while job was running. Retry to reprocess.",
        )
        self.assertEqual(payload["error"]["code"], PROCESS_RESTARTED)

    def test_job_transition_matrix(self) -> None:
        all_statuses = sorted(JOB_TRANSITIONS.keys())
        for src in all_statuses:
            validate_job_status(src)
            for dst in all_statuses:
                if dst in JOB_TRANSITIONS[src]:
                    validate_job_transition(src, dst)
                else:
                    with self.assertRaises(AppError, msg=f"{src} -> {dst}") as ctx:
                        validate_job_transition(src, dst)
                    self.assertEqual(ctx.exception.status_code, 409)
                    self.assertEqual(ctx.exception.code, INVALID_JOB_STATE)

    def test_job_completed_has_no_outbound_transitions(self) -> None:
        self.assertEqual(JOB_TRANSITIONS["COMPLETED"], frozenset())

    def test_job_unknown_status_raises_400_and_409(self) -> None:
        with self.assertRaises(AppError) as ctx:
            validate_job_status("UNKNOWN")
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(ctx.exception.code, INVALID_JOB_STATE)

        with self.assertRaises(AppError) as ctx:
            validate_job_transition("UNKNOWN", "FAILED")
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(ctx.exception.code, INVALID_JOB_STATE)

    def test_task_transition_matrix(self) -> None:
        all_statuses = sorted(TASK_TRANSITIONS.keys())
        for src in all_statuses:
            for dst in all_statuses:
                if dst in TASK_TRANSITIONS[src]:
                    validate_task_transition(src, dst)
                else:
                    with self.assertRaises(AppError, msg=f"{src} -> {dst}") as ctx:
                        validate_task_transition(src, dst)
                    self.assertEqual(ctx.exception.status_code, 409)
                    self.assertEqual(ctx.exception.code, INVALID_TASK_TRANSITION)

    def test_active_task_statuses_for_dedup(self) -> None:
        self.assertEqual(ACTIVE_TASK_STATUSES_FOR_DEDUP, frozenset({"OPEN", "IN_PROGRESS"}))

    def test_apply_task_update_transitions_and_notes(self) -> None:
        task = SimpleNamespace(status="OPEN", notes=None, updated_at="2026-12-25T08:00:00Z")
        apply_task_update(task, new_status="IN_PROGRESS", notes_provided=True, notes="On site")
        self.assertEqual(task.status, "IN_PROGRESS")
        self.assertEqual(task.notes, "On site")
        self.assertNotEqual(task.updated_at, "2026-12-25T08:00:00Z")

        # Same-status patch with updated notes is allowed
        apply_task_update(task, new_status="IN_PROGRESS", notes_provided=True, notes="Clearing")
        self.assertEqual(task.status, "IN_PROGRESS")
        self.assertEqual(task.notes, "Clearing")

        # Transition to RESOLVED
        apply_task_update(task, new_status="RESOLVED", notes_provided=False)
        self.assertEqual(task.status, "RESOLVED")
        self.assertEqual(task.notes, "Clearing")

        # Disallowed transition RESOLVED -> DISMISSED raises 409 and leaves task unchanged
        with self.assertRaises(AppError) as ctx:
            apply_task_update(task, new_status="DISMISSED", notes_provided=True, notes="Oops")
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(ctx.exception.code, INVALID_TASK_TRANSITION)
        self.assertEqual(task.status, "RESOLVED")
        self.assertEqual(task.notes, "Clearing")

        # Re-open RESOLVED -> OPEN allowed
        apply_task_update(task, new_status="OPEN", notes_provided=False)
        self.assertEqual(task.status, "OPEN")

    def test_parse_bbox_param_valid(self) -> None:
        self.assertEqual(
            parse_bbox_param("139.70,35.60,139.80,35.70"),
            (139.70, 35.60, 139.80, 35.70),
        )
        self.assertEqual(
            parse_bbox_param("-180,-90,180,90"),
            (-180.0, -90.0, 180.0, 90.0),
        )

    def test_parse_bbox_param_invalid(self) -> None:
        bad_values = [
            "",
            "1,2,3",
            "1,2,3,4,5",
            "a,b,c,d",
            "NaN,0,1,1",
            "0,0,inf,1",
            "-181,0,10,10",
            "0,-91,10,10",
            "0,0,181,10",
            "0,0,10,91",
            "20,0,10,10",  # min_lon > max_lon
            "0,20,10,10",  # min_lat > max_lat
        ]
        for raw in bad_values:
            with self.assertRaises(AppError, msg=f"bbox={raw!r}") as ctx:
                parse_bbox_param(raw)
            self.assertEqual(ctx.exception.status_code, 400)
            self.assertEqual(ctx.exception.code, INVALID_PATH)


if __name__ == "__main__":
    unittest.main()
