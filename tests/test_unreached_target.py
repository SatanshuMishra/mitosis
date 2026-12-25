import json
import os
import sys
import unittest
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import handoff
import run
import step_scratch as steps
import test_every_finding as fixtures
import test_finishes_the_work as finishes

MEMORY = {
    "check": "C1.1",
    "outcome": "unreached-target",
    "measured": "65.7 MB",
    "target": "37.5 MB",
    "tried": "shared one decoder between the two screens",
}
LABEL = {
    "check": "C1.2",
    "outcome": "failed",
    "measured": "no label",
    "target": "a label",
    "tried": "nothing yet",
}
UNREACHED = {"status": "failed", "notes": "over the target", "checks": [MEMORY]}
FAILED = {"status": "failed", "notes": "ran out of ideas"}
RIGHT = {"writes": {"a.py": finishes.RIGHT, finishes.TEST_FILE: finishes.PROPERTY_TEXT}}
WRONG = {"writes": {"a.py": finishes.WRONG, finishes.TEST_FILE: finishes.PROPERTY_TEXT}}


def decision(check, steps_named, msp="first"):
    return {"msp": msp, "lane": 0, "steps": steps_named, **check}


class UnreachedTarget(unittest.TestCase):
    def _scratch(self, kind=finishes.Scratch):
        scratch = kind()
        self.addCleanup(scratch.close)
        return scratch

    def _decided(self, completed, summary, *decisions):
        self.assertEqual(completed.returncode, 23, fixtures.tail(completed))
        self.assertEqual(summary["exit"], 23)
        self.assertEqual(handoff.errors("h8-mitosis-result", summary), ())
        self.assertEqual(summary["decisions"], list(decisions))
        self.assertEqual(summary["lanes"][0]["state"], "needs-decision")

    def test_an_unreached_target_is_dispatched_once_and_returned_with_its_measurements(self):
        scratch = self._scratch()
        completed, summary = scratch.built(
            [
                finishes.built_step(),
                fixtures.step("beyond", ["beyond.txt"], "beyond", after=["first"]),
                fixtures.step("beside", ["beside.txt"], "beside"),
            ],
            {
                "first": [UNREACHED, RIGHT],
                "beyond": [{"writes": {"beyond.txt": "beyond\n"}}],
                "beside": [{"writes": {"beside.txt": "beside\n"}}],
            },
        )
        self.assertEqual(len(scratch.attempts("first")), 1)
        self._decided(completed, summary, decision(MEMORY, ["first"]))
        self.assertEqual([msp["state"] for msp in summary["msps"]], ["blocked", "blocked", "committed"])
        told = [line for line in summary["attention"] if line.startswith("decision needed")]
        self.assertEqual(len(told), 1, summary["attention"])
        for text in ("C1.1", "65.7 MB", "37.5 MB", MEMORY["tried"]):
            self.assertIn(text, told[0])

    def test_a_retry_that_misses_its_target_ends_in_a_decision(self):
        scratch = self._scratch()
        completed, summary = scratch.built([finishes.built_step()], {"first": [FAILED, UNREACHED]})
        self.assertEqual(len(scratch.attempts("first")), 2)
        self._decided(completed, summary, decision(MEMORY, ["first"]))

    def test_a_reply_mixing_failed_and_unreached_checks_is_not_retried_and_reports_both(self):
        scratch = self._scratch()
        completed, summary = scratch.built(
            [finishes.built_step()], {"first": [{**UNREACHED, "checks": [LABEL, MEMORY]}, RIGHT]}
        )
        self.assertEqual(len(scratch.attempts("first")), 1)
        self._decided(completed, summary, decision(LABEL, ["first"]), decision(MEMORY, ["first"]))

    def test_an_ok_reply_naming_an_unreached_target_lands_nothing(self):
        scratch = self._scratch()
        completed, summary = scratch.built([finishes.built_step()], {"first": [{**RIGHT, "checks": [MEMORY]}]})
        self._decided(completed, summary, decision(MEMORY, ["first"]))
        self.assertFalse(scratch.on_branch("mitosis/first", "a.py"))

    def test_a_later_step_missing_its_target_keeps_the_earlier_commit_and_exits_for_a_decision(self):
        scratch = self._scratch(steps.StepScratch)
        jobs = {
            "one": [steps.built("one")],
            "two": [UNREACHED, steps.built("two", "one")],
            "three": [steps.built("three", "one", "two")],
        }
        completed, summary = scratch.run(steps.chained("one", "two", "three"), jobs)
        self.assertEqual(scratch.walked(), [("fresh", "one"), ("continued", "two")])
        self._decided(completed, summary, decision(MEMORY, ["two"], "part"))
        self.assertEqual(scratch.subjects(), ["chore: one"])
        self.assertEqual(summary["msps"][0]["state"], "partly-built")
        self.assertIn("65.7 MB", summary["msps"][0]["reason"])
        self.assertEqual(
            [row["state"] for row in summary["lanes"][0]["step_states"]],
            ["committed", "needs-decision", "not-started"],
        )
        resumed, summary = scratch.run(steps.chained("one", "two", "three"), jobs, "--resume")
        self.assertEqual(resumed.returncode, 0, fixtures.tail(resumed))
        self.assertNotIn("decisions", summary)

    def test_a_repair_missing_its_target_takes_no_new_session_and_tells_the_measurements(self):
        scratch = self._scratch()
        completed, summary = scratch.built(
            [finishes.built_step()], {"first": [WRONG, UNREACHED, RIGHT]}, reask=scratch.continuing_worker()
        )
        self.assertEqual(completed.returncode, 21, fixtures.tail(completed))
        self.assertEqual(len(scratch.attempts("first")), 2)
        (told,) = finishes.msp_of(summary, "first")["repair"]
        for text in ("C1.1", "65.7 MB", "37.5 MB", MEMORY["tried"]):
            self.assertIn(text, told)

    def _lock_attempts(self, *attempts):
        scratch = self._scratch()
        completed, summary = scratch.built(
            [finishes.lock_author(), finishes.builder()],
            {"check-author": list(attempts), "first": [{"writes": {"a.py": finishes.RIGHT}}]},
            reask=scratch.continuing_worker(),
            saved=True,
        )
        self.assertEqual(completed.returncode, 21, fixtures.tail(completed))
        self.assertIn("65.7 MB", finishes.msp_of(summary, "first")["lock"]["reason"])
        return len(scratch.attempts("check-author"))

    def test_a_check_author_missing_a_target_is_not_started_again(self):
        self.assertEqual(self._lock_attempts(UNREACHED), 1)

    def test_a_refused_check_author_missing_a_target_is_not_started_again(self):
        refused = {"writes": {finishes.TEST_FILE: finishes.REFUSED_LOCK}}
        self.assertEqual(self._lock_attempts(refused, UNREACHED), 2)

    def _judged(self, code, stdout, stderr=""):
        scratch = self._scratch()
        out = fixtures.put(os.path.join(scratch.stubs, "0.out"), stdout)
        err = fixtures.put(os.path.join(scratch.stubs, "0.err"), stderr)
        returned = {"files_changed": [], **UNREACHED}
        called = {
            "exit": code, "returned": returned, "errors": (), "stdout": out, "stderr": err, "first_exit": None
        }
        return run._lane_outcome(called)[0]

    def test_a_worker_stopped_at_a_usage_limit_parks_before_any_decision(self):
        self.assertEqual(self._judged(1, "{}", "You've hit your usage limit\n"), "parked-limit")

    def test_a_finished_reply_that_mentions_a_usage_limit_still_needs_its_decision(self):
        said = json.dumps({"measured": "memory usage limit reached at 65.7 MB"})
        self.assertEqual(self._judged(0, said), "needs-decision")

    def test_a_worker_joining_tests_that_misses_a_target_hands_its_measurements_on(self):
        returned = {"files_changed": [], **UNREACHED}
        refused = run._joined_by_its_worker(
            0,
            {"session_id": "s"},
            lambda lane, record, marked: ("needs-decision", "a target", returned),
            SimpleNamespace(marked={"tests/test_a.py": None}),
        )
        self.assertEqual((refused["state"], refused["returned"]), ("needs-decision", returned))


if __name__ == "__main__":
    unittest.main()
