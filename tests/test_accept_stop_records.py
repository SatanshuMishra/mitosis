import argparse
import contextlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

from test_metrics_run import (
    REASK_COMMAND,
    WORKER,
    acceptance,
    briefed,
    command,
    events_of,
    invoke,
    isolated,
    items_document,
    named,
    only,
    read_json,
    read_lines,
    scratch,
    store_files,
    summary_of,
    write,
)

ARGS = argparse.Namespace(plan_only=False, resume=False, no_push=True, items="items.json", concurrency=1)

LANE_START_FIELDS = ("lane", "msp", "tier", "model", "session_id")

SETTLED = {
    "msp": 0,
    "state": "ok",
    "exit": 0,
    "session_id": "w0",
    "started": "2026-12-01T10:00:00+00:00",
    "finished": "2026-12-01T10:01:00+00:00",
}

NO_LANES = {"ok": 0, "failed": 0, "blocked": 0, "merge_blocked": 0, "held": 0, "parked_limit": 0, "needs_decision": 0, "interrupted": 0}

WORKER_LINE = 'chosen = {**config.get("all", {}), **config.get("lanes", {}).get(lane, {})}\n'

SLEEPING_BLOCK = """if "sleep" in chosen:
    import time

    with open(chosen["sleep"]["pid_file"], "w") as handle:
        handle.write(str(os.getpid()))
    time.sleep(chosen["sleep"]["seconds"])
"""

SLEEPING_WORKER = WORKER.replace(WORKER_LINE, WORKER_LINE + SLEEPING_BLOCK)

SETTLE_LIMIT = 60

STOP_LIMIT = 30

POLL_PAUSE = 0.1


def opened(folder, name="run"):
    import metrics
    import mitosis

    return metrics.opened(ARGS, None, folder, os.path.join(folder, name), {}, mitosis.achieved_parallelism)


def dispatched(recorder, lane):
    recorder.observe("lane-dispatched", {"lane": lane, "msp": lane, "tier": "top", "session_id": "w%d" % lane})


def lane_ends(lines):
    return named(lines, "lane.end")


def ending(line):
    return {key: line[key] for key in LANE_START_FIELDS + ("state", "exit", "seconds")}


class RecordedStop(unittest.TestCase):
    def a_signal_ends_the_open_lanes_and_marks_the_summary_partial(self):
        with isolated() as (home, store), tempfile.TemporaryDirectory() as folder:
            recorder = opened(folder)
            dispatched(recorder, 0)
            dispatched(recorder, 1)
            recorder.observe("lane-settled", {"lane": 0, "record": dict(SETTLED)})
            recorder.interrupted("SIGTERM")
            lines = events_of(store)
            summary = summary_of(store)
        ends = lane_ends(lines)
        self.assertEqual([line["lane"] for line in ends], [0, 1])
        self.assertEqual(
            (ends[0]["msp"], ends[0]["state"], ends[0]["exit"], ends[0]["seconds"]), ("0", "ok", 0, 60.0)
        )
        self.assertEqual(
            ending(ends[1]),
            {
                "lane": 1,
                "msp": "1",
                "tier": "top",
                "model": None,
                "session_id": "w1",
                "state": "interrupted",
                "exit": None,
                "seconds": None,
            },
        )
        ended = only(named(lines, "run.end"))
        self.assertEqual(
            (ended["exit"], ended["meaning"], ended["stop"], ended["signal"]), (None, None, "signal", "SIGTERM")
        )
        self.assertEqual(lines[-1]["event"], "run.end")
        self.assertIs(summary["partial"], True)
        self.assertEqual((summary["stop"], summary["signal"]), ("signal", "SIGTERM"))
        self.assertEqual((summary["exit"], summary["meaning"]), (None, None))
        self.assertEqual(
            (summary["usd"], summary["tokens"], summary["sessions_missing"], summary["spend_complete"]),
            (None, None, None, False),
        )
        self.assertEqual(summary["lane_states"], {**NO_LANES, "ok": 1, "interrupted": 1})
        self.assertEqual(summary["lane_seconds"], 60.0)
        self.assertEqual(
            [(entry["lane"], entry["state"], entry["seconds"]) for entry in summary["lane_runs"]],
            [(0, "ok", 60.0), (1, "interrupted", None)],
        )

    def an_exit_marks_the_summary_whole(self):
        with isolated() as (home, store), tempfile.TemporaryDirectory() as folder:
            opened(folder).ended(0, "shipped")
            ended = only(named(events_of(store), "run.end"))
            summary = summary_of(store)
        self.assertEqual(
            (ended["exit"], ended["meaning"], ended["stop"], ended["signal"]), (0, "shipped", "exit", None)
        )
        self.assertIs(summary["partial"], False)
        self.assertEqual((summary["stop"], summary["signal"]), ("exit", None))

    def the_summary_at_dispatch_end_is_partial(self):
        with isolated() as (home, store), tempfile.TemporaryDirectory() as folder:
            recorder = opened(folder)
            dispatched(recorder, 0)
            recorder.observe("dispatch-ended", {"lanes": {"0": dict(SETTLED)}})
            lines = events_of(store)
            summary = summary_of(store)
            recorder.ended(0, "shipped")
        self.assertEqual([(line["lane"], line["state"]) for line in lane_ends(lines)], [(0, "ok")])
        self.assertEqual(named(lines, "run.end"), [])
        self.assertIs(summary["partial"], True)
        self.assertEqual((summary["stop"], summary["signal"], summary["exit"]), (None, None, None))

    def a_second_stop_writes_nothing_more(self):
        with isolated() as (home, store), tempfile.TemporaryDirectory() as folder:
            recorder = opened(folder)
            dispatched(recorder, 0)
            recorder.interrupted("SIGTERM")
            recorder.interrupted("SIGHUP")
            recorder.ended(0, "shipped")
            lines = events_of(store)
            summary = summary_of(store)
        self.assertEqual([(line["lane"], line["state"]) for line in lane_ends(lines)], [(0, "interrupted")])
        ended = only(named(lines, "run.end"))
        self.assertEqual((ended["stop"], ended["signal"]), ("signal", "SIGTERM"))
        self.assertIs(summary["partial"], True)
        self.assertEqual((summary["stop"], summary["signal"]), ("signal", "SIGTERM"))

    def a_stop_after_the_dispatch_ends_ends_no_lane_twice(self):
        with isolated() as (home, store), tempfile.TemporaryDirectory() as folder:
            recorder = opened(folder)
            dispatched(recorder, 0)
            recorder.observe("dispatch-ended", {"lanes": {"0": dict(SETTLED)}})
            recorder.interrupted("SIGTERM")
            lines = events_of(store)
            summary = summary_of(store)
        self.assertEqual([(line["lane"], line["state"]) for line in lane_ends(lines)], [(0, "ok")])
        ended = only(named(lines, "run.end"))
        self.assertEqual((ended["stop"], ended["signal"]), ("signal", "SIGTERM"))
        self.assertIs(summary["partial"], True)
        self.assertEqual((summary["lane_states"]["ok"], summary["lane_states"]["interrupted"]), (1, 0))

    def an_exit_mid_dispatch_ends_the_open_lanes(self):
        import mitosis

        with isolated() as (home, store), tempfile.TemporaryDirectory() as folder:
            recorder = opened(folder)
            dispatched(recorder, 0)
            dispatched(recorder, 1)
            recorder.observe("lane-settled", {"lane": 0, "record": dict(SETTLED)})
            recorder.ended(4, mitosis.EXIT_MEANING[4])
            lines = events_of(store)
            summary = summary_of(store)
        ends = lane_ends(lines)
        self.assertEqual(
            [(line["lane"], line["state"], line["exit"], line["seconds"]) for line in ends],
            [(0, "ok", 0, 60.0), (1, "interrupted", None, None)],
        )
        self.assertEqual((ends[1]["msp"], ends[1]["session_id"]), ("1", "w1"))
        ended = only(named(lines, "run.end"))
        self.assertEqual(
            (ended["exit"], ended["meaning"], ended["stop"], ended["signal"]),
            (4, mitosis.EXIT_MEANING[4], "exit", None),
        )
        self.assertIs(summary["partial"], False)
        self.assertEqual((summary["stop"], summary["exit"]), ("exit", 4))
        self.assertEqual((summary["lane_states"]["ok"], summary["lane_states"]["interrupted"]), (1, 1))

    def a_lane_a_resume_lands_without_dispatching_is_not_counted(self):
        with isolated() as (home, store), tempfile.TemporaryDirectory() as folder:
            recorder = opened(folder)
            dispatched(recorder, 1)
            earlier = {
                **SETTLED,
                "started": "2026-12-01T09:00:00+00:00",
                "finished": "2026-12-01T09:01:00+00:00",
            }
            recorder.observe("lane-settled", {"lane": 0, "record": earlier})
            recorder.interrupted("SIGTERM")
            lines = events_of(store)
            summary = summary_of(store)
        self.assertEqual([(line["lane"], line["state"]) for line in lane_ends(lines)], [(1, "interrupted")])
        self.assertEqual((summary["lane_states"]["ok"], summary["lane_states"]["interrupted"]), (0, 1))
        self.assertEqual([entry["lane"] for entry in summary["lane_runs"]], [1])
        self.assertEqual(summary["lane_seconds"], 0)

    def noting_summary_writes(self, notes):
        import metrics_writer

        original = metrics_writer.write_summary

        def noting(plugin, plugin_version, repo, run, fields, environ=None, now=None):
            path = metrics_writer.event_path(metrics_writer.store_root(os.environ), plugin, repo, run)
            lines = read_lines(path) if os.path.isfile(path) else []
            notes.append((run, any(line["event"] == "run.end" for line in lines)))
            return original(plugin, plugin_version, repo, run, fields, environ=environ, now=now)

        return unittest.mock.patch.object(metrics_writer, "write_summary", noting)

    def the_summary_is_written_before_the_run_end(self):
        notes = []
        with isolated() as (home, store), tempfile.TemporaryDirectory() as folder:
            with self.noting_summary_writes(notes):
                opened(folder).ended(0, "shipped")
                second = opened(folder, "run2")
                dispatched(second, 0)
                second.interrupted("SIGTERM")
            files = [read_lines(path) for path in store_files(store, "event")]
        runs = list(dict.fromkeys(run for run, _ in notes))
        self.assertEqual(len(runs), 2)
        for run in runs:
            self.assertIs(next(noted for name, noted in notes if name == run), False, run)
        self.assertEqual(len(files), 2)
        for lines in files:
            self.assertEqual(lines[-1]["event"], "run.end")
            self.assertEqual(len(named(lines, "run.end")), 1)


@contextlib.contextmanager
def stopped_run(private=False):
    with isolated() as (home, store), scratch() as (root, elsewhere), tempfile.TemporaryDirectory() as scratch_tmp:
        write(root, "items.json", items_document(root, [briefed("alpha"), briefed("beta")]))
        pid_file = os.path.join(elsewhere, "worker.pid")
        write(elsewhere, os.path.join("worker", "config.json"), json.dumps(
            {"lanes": {"1": {"sleep": {"pid_file": pid_file, "seconds": 60}}}}
        ))
        template = command(elsewhere, "worker.py", SLEEPING_WORKER, "{task}", "{lane}", "{session_id}", "{schema}")
        run_dir = os.path.join(elsewhere, "run")
        where = ("--no-run-dir",) if private else ("--run-dir", run_dir)
        argv = [
            sys.executable,
            os.path.join(ROOT, "mitosis.py"),
            "--items",
            "items.json",
            *where,
            "--feature-branch",
            "feature",
            "--dispatch-command",
            template,
            "--reask-command",
            REASK_COMMAND,
            "--acceptance-command",
            acceptance(elsewhere),
            "--no-push",
        ]
        environment = {**os.environ, "TMPDIR": scratch_tmp}
        out_path, err_path = os.path.join(elsewhere, "out.txt"), os.path.join(elsewhere, "err.txt")
        with open(out_path, "w") as out, open(err_path, "w") as err:
            process = subprocess.Popen(
                argv,
                cwd=root,
                env=environment,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=err,
                start_new_session=True,
                preexec_fn=default_stop_signals,
            )
        try:
            yield {
                "process": process,
                "store": store,
                "run_dir": run_dir,
                "pid_file": pid_file,
                "tmp": scratch_tmp,
                "out": out_path,
                "err": err_path,
            }
        finally:
            killed(pid_file)
            killed_process(process)


def default_stop_signals():
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    signal.signal(signal.SIGHUP, signal.SIG_DFL)


def killed(pid_file):
    if not os.path.isfile(pid_file):
        return
    with open(pid_file) as handle:
        text = handle.read().strip()
    if text:
        with contextlib.suppress(ProcessLookupError):
            os.kill(int(text), signal.SIGKILL)


def killed_process(process):
    if process.poll() is None:
        process.kill()
        process.wait(timeout=STOP_LIMIT)


def every_event(store):
    return [line for path in store_files(store, "event") for line in read_lines(path)]


def lane_ok(run_dir):
    path = os.path.join(run_dir, "state.json") if run_dir else None
    if path is None or not os.path.isfile(path):
        return False
    try:
        state = read_json(path)
    except ValueError:
        return False
    return ((state.get("lanes") or {}).get("0") or {}).get("state") == "ok"


def started_run_dir(store):
    starts = named(every_event(store), "run.start")
    return starts[0]["run_dir"] if starts else None


class RealStop(unittest.TestCase):
    def settled_then_stopped(self, running, number):
        deadline = time.monotonic() + SETTLE_LIMIT
        ready = False
        while time.monotonic() < deadline and not ready:
            ready = (
                len(named(every_event(running["store"]), "lane.start")) == 2
                and lane_ok(started_run_dir(running["store"]))
                and os.path.isfile(running["pid_file"])
            )
            if not ready:
                self.assertIsNone(running["process"].poll(), self.told(running))
                time.sleep(POLL_PAUSE)
        self.assertTrue(ready, "the run never reached Lane 0 ok with Lane 1 running" + self.told(running))
        os.kill(running["process"].pid, number)
        return running["process"].wait(timeout=STOP_LIMIT)

    def told(self, running):
        with open(running["out"]) as out, open(running["err"]) as err:
            return "\n" + out.read()[-3000:] + "\n" + err.read()[-3000:]

    def stop_recorded(self, running, number):
        name = signal.Signals(number).name
        code = self.settled_then_stopped(running, number)
        self.assertEqual(code, -number, self.told(running))
        lines = every_event(running["store"])
        starts = {line["lane"]: line["msp"] for line in named(lines, "lane.start")}
        ends = {line["lane"]: line for line in named(lines, "lane.end")}
        self.assertEqual(starts, {0: "alpha", 1: "beta"})
        self.assertEqual(ends[0]["state"], "ok")
        self.assertEqual(
            (ends[1]["msp"], ends[1]["state"], ends[1]["exit"], ends[1]["seconds"]), ("beta", "interrupted", None, None)
        )
        ended = only(named(lines, "run.end"))
        self.assertEqual(
            (ended["exit"], ended["meaning"], ended["stop"], ended["signal"]), (None, None, "signal", name)
        )
        summary = summary_of(running["store"])
        self.assertIs(summary["partial"], True)
        self.assertEqual((summary["stop"], summary["signal"]), ("signal", name))
        self.assertIs(summary["spend_complete"], False)
        return lines

    def sigterm_during_dispatch_records_the_stop_and_ends_by_the_signal(self):
        with stopped_run() as running:
            self.stop_recorded(running, signal.SIGTERM)

    def sighup_is_recorded_like_sigterm(self):
        with stopped_run() as running:
            self.stop_recorded(running, signal.SIGHUP)

    def sigint_is_recorded_like_sigterm(self):
        with stopped_run() as running:
            self.stop_recorded(running, signal.SIGINT)

    def sigterm_removes_a_private_run_directory(self):
        with stopped_run(private=True) as running:
            lines = self.stop_recorded(running, signal.SIGTERM)
            private = only(named(lines, "run.start"))["run_dir"]
            self.assertFalse(os.path.exists(private), private)
            self.assertEqual(os.listdir(running["tmp"]), [])


class StopHandlers(unittest.TestCase):
    def setUp(self):
        stops = (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)
        before = {stop: signal.getsignal(stop) for stop in stops}
        self.addCleanup(lambda: [signal.signal(stop, handler) for stop, handler in before.items()])

    def handlers_during_the_run(self):
        import mitosis

        seen = {}
        original = mitosis.run_stages

        def watching(*args, **named_args):
            seen.update({stop: signal.getsignal(stop) for stop in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)})
            return original(*args, **named_args)

        with isolated(), scratch() as (root, elsewhere):
            write(root, "items.json", items_document(root, [briefed("alpha")]))
            with unittest.mock.patch.object(mitosis, "run_stages", watching):
                code, out, err = invoke(
                    root, ["--items", "items.json", "--run-dir", os.path.join(elsewhere, "run"), "--plan-only"]
                )
        self.assertEqual(code, 0, out + err)
        return seen

    def a_stop_signal_the_caller_ignores_stays_ignored(self):
        def caller(number, frame):
            return None

        signal.signal(signal.SIGHUP, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, caller)
        signal.signal(signal.SIGINT, caller)
        seen = self.handlers_during_the_run()
        self.assertEqual(seen[signal.SIGHUP], signal.SIG_IGN)
        self.assertIs(seen[signal.SIGTERM], seen[signal.SIGINT])
        self.assertTrue(callable(seen[signal.SIGTERM]))
        self.assertIsNot(seen[signal.SIGTERM], caller)
        self.assertEqual(signal.getsignal(signal.SIGHUP), signal.SIG_IGN)
        self.assertIs(signal.getsignal(signal.SIGTERM), caller)
        self.assertIs(signal.getsignal(signal.SIGINT), caller)

    def the_callers_handlers_come_back_when_the_run_returns(self):
        def on_term(number, frame):
            return None

        def on_hup(number, frame):
            return None

        def on_int(number, frame):
            return None

        callers = {signal.SIGTERM: on_term, signal.SIGHUP: on_hup, signal.SIGINT: on_int}
        for stop, handler in callers.items():
            signal.signal(stop, handler)
        seen = self.handlers_during_the_run()
        self.assertIs(seen[signal.SIGTERM], seen[signal.SIGHUP])
        self.assertIs(seen[signal.SIGTERM], seen[signal.SIGINT])
        self.assertTrue(callable(seen[signal.SIGTERM]))
        self.assertNotIn(seen[signal.SIGTERM], list(callers.values()))
        for stop, handler in callers.items():
            self.assertIs(signal.getsignal(stop), handler)


def load_tests(loader, standard, pattern):
    suite = unittest.TestSuite()
    for case, names in (
        (
            RecordedStop,
            (
                "a_signal_ends_the_open_lanes_and_marks_the_summary_partial",
                "an_exit_marks_the_summary_whole",
                "the_summary_at_dispatch_end_is_partial",
                "a_second_stop_writes_nothing_more",
                "a_stop_after_the_dispatch_ends_ends_no_lane_twice",
                "an_exit_mid_dispatch_ends_the_open_lanes",
                "a_lane_a_resume_lands_without_dispatching_is_not_counted",
                "the_summary_is_written_before_the_run_end",
            ),
        ),
        (
            RealStop,
            (
                "sigterm_during_dispatch_records_the_stop_and_ends_by_the_signal",
                "sighup_is_recorded_like_sigterm",
                "sigint_is_recorded_like_sigterm",
                "sigterm_removes_a_private_run_directory",
            ),
        ),
        (
            StopHandlers,
            (
                "a_stop_signal_the_caller_ignores_stays_ignored",
                "the_callers_handlers_come_back_when_the_run_returns",
            ),
        ),
    ):
        suite.addTests(case(name) for name in names)
    return suite


if __name__ == "__main__":
    unittest.main()
