import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

from test_accept_abandoned_runs import (
    OLD_RUN,
    PARENT,
    REPO,
    at,
    closing_session,
    lane_fields,
    old_environ,
    old_events,
    opened,
    placed_old_lock,
)
from test_metrics_run import isolated, named

RETRIED_AT = "2026-12-01T10:03:00Z"


def written_retried_run(folder):
    import core
    import metrics_writer

    environ = old_environ(PARENT)
    for event, fields, ts in (
        (
            "run.start",
            {
                "mode": "build",
                "input": "items",
                "concurrency": 2,
                "plan_id": None,
                "run_dir": os.path.join(folder, "old-run"),
                "tier_models": [],
            },
            "2026-12-01T10:00:00Z",
        ),
        ("lane.start", lane_fields(0, "alpha", "first-try"), "2026-12-01T10:00:02Z"),
        ("lane.start", lane_fields(1, "beta", "w1"), "2026-12-01T10:00:03Z"),
        ("lane.start", lane_fields(0, "alpha", "second-try"), RETRIED_AT),
    ):
        warning = metrics_writer.append_event(
            "mitosis", core.__version__, REPO, OLD_RUN, event, fields, environ=environ, now=at(ts)
        )
        if warning is not None:
            raise AssertionError(warning)
    os.makedirs(os.path.join(folder, "old-run"), exist_ok=True)


def ended_lanes(lines):
    return [
        {key: line[key] for key in ("lane", "msp", "session_id", "state", "exit", "seconds")}
        for line in named(lines, "lane.end")
    ]


class RetriedLaneInAbandonedRun(unittest.TestCase):
    def test_a_retried_lane_is_ended_once_with_its_last_attempt(self):
        with isolated(), tempfile.TemporaryDirectory() as folder:
            written_retried_run(folder)
            placed_old_lock(folder)
            with closing_session(), opened(folder):
                lines = old_events(os.environ["PLUGIN_METRICS_DIR"])
        self.assertEqual(
            ended_lanes(lines),
            [
                {"lane": 0, "msp": "alpha", "session_id": "second-try", "state": "interrupted", "exit": None, "seconds": None},
                {"lane": 1, "msp": "beta", "session_id": "w1", "state": "interrupted", "exit": None, "seconds": None},
            ],
        )


if __name__ == "__main__":
    unittest.main()
