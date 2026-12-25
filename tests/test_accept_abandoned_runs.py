import argparse
import contextlib
import datetime
import fcntl
import os
import sys
import tempfile
import unittest
import unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

from test_metrics_run import isolated, named, read_lines, store_files

ARGS = argparse.Namespace(plan_only=True, resume=False, no_push=False, items="items.json", concurrency=1)

OLD_RUN = "old-run.20261201T100000Z"

REPO = "main-repo"

PARENT = "pipeline/demo.20261201T095900Z"

CLOSED_AT = "2026-12-01T10:05:00Z"

LANE_STATES = {"ok": 1, "failed": 0, "blocked": 0, "merge_blocked": 0, "held": 0, "parked_limit": 0, "needs_decision": 0, "interrupted": 0}


def at(text):
    return datetime.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ")


def old_environ(parent):
    chosen = {**os.environ, "CLAUDE_CODE_SESSION_ID": "sess-1"}
    if parent is None:
        chosen.pop("PLUGIN_METRICS_PARENT", None)
        return chosen
    return {**chosen, "PLUGIN_METRICS_PARENT": parent}


def lane_fields(lane, msp, session):
    return {"lane": lane, "msp": msp, "tier": "top", "model": None, "session_id": session}


def written_old_run(folder, parent=PARENT):
    import core
    import metrics_writer

    environ = old_environ(parent)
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
        (
            "plan",
            {"plan_id": "p-1", "steps": 2, "lanes": 2, "msps": 2, "clusters": 2, "lane_width": 2, "fatal": 0},
            "2026-12-01T10:00:01Z",
        ),
        ("lane.start", lane_fields(0, "alpha", "w0"), "2026-12-01T10:00:02Z"),
        ("lane.start", lane_fields(1, "beta", "w1"), "2026-12-01T10:00:03Z"),
        ("lane.end", {**lane_fields(0, "alpha", "w0"), "state": "ok", "exit": 0, "seconds": 298.0}, CLOSED_AT),
    ):
        warning = metrics_writer.append_event(
            "mitosis", core.__version__, REPO, OLD_RUN, event, fields, environ=environ, now=at(ts)
        )
        if warning is not None:
            raise AssertionError(warning)
    os.makedirs(os.path.join(folder, "old-run"), exist_ok=True)
    return environ


def old_lock(folder):
    return os.path.join(folder, "old-run", OLD_RUN + ".metrics.lock")


def placed_old_lock(folder):
    with open(old_lock(folder), "w"):
        pass
    return old_lock(folder)


def old_events(store):
    import metrics_writer

    return read_lines(metrics_writer.event_path(store, "mitosis", REPO, OLD_RUN))


def old_summaries(store):
    return [path for path in store_files(store, "summary") if os.path.basename(path) == OLD_RUN + ".json"]


def old_summary(store):
    found = old_summaries(store)
    if len(found) != 1:
        raise AssertionError("expected one summary of the old run, found %r" % (found,))
    return read_lines(found[0])[0]


def new_run_id(store):
    names = [
        os.path.basename(path)[: -len(".jsonl")]
        for path in store_files(store, "event")
        if os.path.basename(path) != OLD_RUN + ".jsonl"
    ]
    if len(names) != 1:
        raise AssertionError("expected one new event file, found %r" % (names,))
    return names[0]


@contextlib.contextmanager
def opened(folder, run_dir="new-run"):
    import metrics
    import mitosis

    repo = os.path.join(folder, REPO)
    os.makedirs(repo, exist_ok=True)
    recorder = metrics.opened(ARGS, repo, repo, os.path.join(folder, run_dir), {}, mitosis.achieved_parallelism)
    try:
        yield recorder
    finally:
        recorder.ended(0, "shipped")


@contextlib.contextmanager
def closing_session(parent=None):
    with unittest.mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "sess-2"}):
        os.environ.pop("PLUGIN_METRICS_PARENT", None)
        if parent is not None:
            os.environ["PLUGIN_METRICS_PARENT"] = parent
        yield


@contextlib.contextmanager
def held(path):
    with open(path, "a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


class AbandonedRun(unittest.TestCase):
    def a_run_whose_process_is_gone_is_closed_when_the_next_opens(self):
        with isolated() as (home, store), tempfile.TemporaryDirectory() as folder:
            written_old_run(folder)
            lock = placed_old_lock(folder)
            with closing_session(), opened(folder):
                lines = old_events(store)
                summary = old_summary(store)
                lock_left = os.path.exists(lock)
        self.assertEqual(len(lines), 7)
        closing = lines[5:]
        self.assertEqual([line["event"] for line in closing], ["lane.end", "run.end"])
        self.assertEqual(
            {key: closing[0][key] for key in ("lane", "msp", "tier", "model", "session_id", "state", "exit", "seconds")},
            {**lane_fields(1, "beta", "w1"), "state": "interrupted", "exit": None, "seconds": None},
        )
        self.assertEqual(
            {key: closing[1][key] for key in ("exit", "meaning", "stop", "signal")},
            {"exit": None, "meaning": None, "stop": "abandoned", "signal": None},
        )
        for line in closing:
            self.assertEqual((line["parent"], line["session"], line["ts"]), (PARENT, "sess-1", CLOSED_AT))
        expected = {
            "partial": True,
            "stop": "abandoned",
            "signal": None,
            "exit": None,
            "meaning": None,
            "mode": "build",
            "input": "items",
            "concurrency": 2,
            "run_dir": os.path.join(folder, "old-run"),
            "tier_models": [],
            "plan_id": "p-1",
            "steps": 2,
            "lanes": 2,
            "msps": 2,
            "clusters": 2,
            "lane_width": 2,
            "spend_complete": False,
            "lane_states": None,
            "gates": None,
            "usd": None,
            "lane_runs": None,
            "msp_runs": None,
            "children": None,
            "parent": PARENT,
            "session": "sess-1",
            "ts": CLOSED_AT,
        }
        self.assertEqual({key: summary[key] for key in expected}, expected)
        self.assertFalse(lock_left)

    def a_run_whose_lock_is_held_is_left_open(self):
        with isolated() as (home, store), tempfile.TemporaryDirectory() as folder:
            written_old_run(folder)
            lock = placed_old_lock(folder)
            with closing_session(), held(lock), opened(folder):
                lines = old_events(store)
                summaries = old_summaries(store)
                lock_left = os.path.exists(lock)
                new_lock = os.path.join(folder, "new-run", new_run_id(store) + ".metrics.lock")
                new_locked = os.path.exists(new_lock)
        self.assertEqual(len(lines), 5)
        self.assertEqual(summaries, [])
        self.assertTrue(lock_left)
        self.assertTrue(new_locked)

    def a_run_without_a_lock_file_is_left_open(self):
        with isolated() as (home, store), tempfile.TemporaryDirectory() as folder:
            written_old_run(folder)
            with closing_session(), opened(folder):
                lines = old_events(store)
                summaries = old_summaries(store)
                new_locked = os.path.exists(os.path.join(folder, "new-run", new_run_id(store) + ".metrics.lock"))
        self.assertEqual(len(lines), 5)
        self.assertEqual(summaries, [])
        self.assertTrue(new_locked)

    def a_closed_run_is_not_closed_twice(self):
        with isolated() as (home, store), tempfile.TemporaryDirectory() as folder:
            written_old_run(folder)
            placed_old_lock(folder)
            with closing_session():
                with opened(folder):
                    pass
                after_first = old_events(store)
                placed_old_lock(folder)
                with opened(folder, "newer-run"):
                    lines = old_events(store)
                    summaries = old_summaries(store)
        self.assertEqual(len(after_first), 7)
        self.assertEqual(lines, after_first)
        self.assertEqual(len(named(lines, "run.end")), 1)
        self.assertEqual(len(summaries), 1)

    def the_new_run_holds_its_own_lock(self):
        import metrics
        import mitosis

        with isolated() as (home, store), tempfile.TemporaryDirectory() as folder:
            run_dir = os.path.join(folder, "new-run")
            self.assertFalse(os.path.exists(run_dir))
            recorder = metrics.opened(ARGS, None, folder, run_dir, {}, mitosis.achieved_parallelism)
            lock = os.path.join(run_dir, new_run_id(store) + ".metrics.lock")
            self.assertTrue(os.path.exists(lock))
            with open(lock, "a") as handle:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            recorder.ended(0, "shipped")
            self.assertFalse(os.path.exists(lock))

    def a_null_parent_stays_null_when_the_closer_has_one(self):
        with isolated() as (home, store), tempfile.TemporaryDirectory() as folder:
            written_old_run(folder, parent=None)
            placed_old_lock(folder)
            with closing_session(parent="pipeline/other.20261201T110000Z"), opened(folder):
                closing = old_events(store)[5:]
                summary_paths = old_summaries(store)
                summary = old_summary(store)
        self.assertEqual(len(closing), 2)
        for line in closing + [summary]:
            self.assertEqual((line["parent"], line["session"], line["ts"]), (None, "sess-1", CLOSED_AT))
        self.assertEqual(
            [os.path.basename(os.path.dirname(path)) for path in summary_paths], ["repo=" + REPO]
        )

    def a_run_with_a_summary_keeps_its_figures(self):
        import core
        import metrics_writer

        kept = {
            "mode": "build",
            "input": "items",
            "exit": None,
            "meaning": None,
            "stop": None,
            "signal": None,
            "partial": True,
            "plan_id": "p-1",
            "lane_seconds": 298.0,
            "usd": 1.5,
            "lane_states": LANE_STATES,
        }
        with isolated() as (home, store), tempfile.TemporaryDirectory() as folder:
            environ = written_old_run(folder)
            warning = metrics_writer.write_summary(
                "mitosis", core.__version__, REPO, OLD_RUN, kept, environ=environ, now=at(CLOSED_AT)
            )
            self.assertIsNone(warning)
            placed_old_lock(folder)
            with closing_session(), opened(folder):
                closing = old_events(store)[5:]
                summary = old_summary(store)
        self.assertEqual([(line["event"], line.get("state"), line.get("stop")) for line in closing], [
            ("lane.end", "interrupted", None),
            ("run.end", None, "abandoned"),
        ])
        self.assertEqual(
            {key: summary[key] for key in ("mode", "plan_id", "lane_seconds", "usd", "lane_states")},
            {"mode": "build", "plan_id": "p-1", "lane_seconds": 298.0, "usd": 1.5, "lane_states": LANE_STATES},
        )
        self.assertEqual(
            {key: summary[key] for key in ("stop", "partial", "exit", "meaning", "signal")},
            {"stop": "abandoned", "partial": True, "exit": None, "meaning": None, "signal": None},
        )


def load_tests(loader, standard, pattern):
    suite = unittest.TestSuite()
    for case, names in (
        (
            AbandonedRun,
            (
                "a_run_whose_process_is_gone_is_closed_when_the_next_opens",
                "a_run_whose_lock_is_held_is_left_open",
                "a_run_without_a_lock_file_is_left_open",
                "a_closed_run_is_not_closed_twice",
                "the_new_run_holds_its_own_lock",
                "a_null_parent_stays_null_when_the_closer_has_one",
                "a_run_with_a_summary_keeps_its_figures",
            ),
        ),
    ):
        suite.addTests(case(name) for name in names)
    return suite


if __name__ == "__main__":
    unittest.main()
