import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import core
import handoff
import run
import step_scratch as steps
import test_every_finding as fixtures
import test_finishes_the_work as finishes

MISSED = {
    "check": "C1.1",
    "outcome": "failed",
    "measured": "65.7 MB",
    "target": "37.5 MB",
    "tried": "shared one decoder between the two screens",
}


def reply(*checks):
    return {"status": "failed", "files_changed": [], "notes": "over the target", "checks": list(checks)}


class ReplyCarriesChecks(unittest.TestCase):
    def test_a_reply_listing_its_failing_checks_meets_the_worker_return_schema(self):
        self.assertEqual(handoff.errors("h10-worker-return", reply(MISSED)), ())

    def test_a_check_without_what_was_measured_is_refused(self):
        unmeasured = {key: value for key, value in MISSED.items() if key != "measured"}
        found = handoff.errors("h10-worker-return", reply(unmeasured))
        self.assertEqual(len(found), 1, found)
        self.assertIn("measured", found[0])

    def test_a_reply_listing_more_checks_than_a_prompt_can_hold_is_refused(self):
        self.assertEqual(handoff.errors("h10-worker-return", reply(*[MISSED] * 50)), ())
        self.assertEqual(len(handoff.errors("h10-worker-return", reply(*[MISSED] * 51))), 1)

    def test_a_check_field_longer_than_its_limit_is_refused(self):
        for field in ("check", "measured", "target", "tried"):
            with self.subTest(field=field):
                found = handoff.errors("h10-worker-return", reply({**MISSED, field: "x" * 1001}))
                self.assertEqual(len(found), 1, found)

    def test_the_brief_says_when_a_check_is_an_unreached_target(self):
        self.assertIn("`checks`", core.RETURN_CONTRACT)
        self.assertIn(
            "Use the outcome unreached-target only for a check that compares a measured number",
            core.RETURN_CONTRACT,
        )


OVER_TARGET = {"status": "failed", "notes": "still over the target", "checks": [MISSED]}
BUILT = {"writes": {"a.py": finishes.RIGHT, finishes.TEST_FILE: finishes.PROPERTY_TEXT}}


class RetryCarriesChecks(unittest.TestCase):
    def _told(self, note):
        for text in (
            *(MISSED[key] for key in ("check", "measured", "target", "tried")),
            "still over the target",
            "different approach",
            "unreached-target",
        ):
            self.assertIn(text, note)

    def _scratch(self, kind):
        scratch = kind()
        self.addCleanup(scratch.close)
        return scratch

    def test_a_lanes_second_brief_lists_each_failing_check(self):
        scratch = self._scratch(finishes.Scratch)
        completed, _ = scratch.built([finishes.built_step()], {"first": [OVER_TARGET, BUILT]})
        self.assertEqual(completed.returncode, 0, fixtures.tail(completed))
        first, second = scratch.attempts("first")
        self._told(second[len(first) :])

    def test_a_second_brief_holds_a_bounded_list_and_counts_the_checks_left_out(self):
        long = {**MISSED, "tried": "x" * 900}
        note = run._retry_guidance({"checks": [long] * 50})
        self.assertLess(len(note), run.MAX_OUTPUT + 1000)
        shown = note.count("C1.1 measured")
        self.assertGreater(shown, 0)
        self.assertIn("%d more" % (50 - shown), note)

    def test_a_nul_byte_in_a_reply_never_stops_the_second_attempt(self):
        scratch = self._scratch(finishes.Scratch)
        dirty = {**OVER_TARGET, "notes": "over\0 it", "checks": [{**MISSED, "tried": "a\0b"}]}
        completed, _ = scratch.built([finishes.built_step()], {"first": [dirty, BUILT]})
        self.assertEqual(completed.returncode, 0, fixtures.tail(completed))
        self.assertIn("over it", scratch.attempts("first")[1])

    def test_a_worker_command_that_cannot_start_fails_its_lane_and_the_run_reports(self):
        scratch = self._scratch(finishes.Scratch)
        missing = os.path.join(scratch.stubs, "no-such-worker") + " {task} {session_id} {schema}"
        completed, summary = scratch.built(
            [finishes.built_step()], {"first": [BUILT]}, flags=("--dispatch-command", missing)
        )
        self.assertEqual(completed.returncode, 10, fixtures.tail(completed))
        self.assertEqual(summary["lanes"][0]["state"], "failed")
        self.assertIn("no-such-worker", summary["lanes"][0]["reason"])

    def test_a_re_ask_command_that_cannot_start_fails_its_lane_and_the_run_reports(self):
        scratch = self._scratch(finishes.Scratch)
        missing = os.path.join(scratch.stubs, "no-such-worker") + " {prompt} {session_id} {schema}"
        completed, summary = scratch.built(
            [finishes.built_step()], {"first": [{"status": "unknown"}]}, reask=missing
        )
        self.assertEqual(completed.returncode, 10, fixtures.tail(completed))
        self.assertIn("no-such-worker", summary["lanes"][0]["reason"])

    def test_a_session_that_cannot_be_asked_again_leaves_the_step_to_a_new_one(self):
        scratch = self._scratch(steps.StepScratch)
        missing = os.path.join(scratch.stubs, "no-such-worker") + " {prompt} {session_id} {schema}"
        completed, _ = scratch.run(
            steps.chained("one", "two"),
            {"one": [steps.built("one")], "two": [steps.built("two", "one")]},
            "--reask-command",
            missing,
        )
        self.assertEqual(completed.returncode, 0, fixtures.tail(completed))
        self.assertEqual(scratch.walked(), [("fresh", "one"), ("fresh", "two")])

    def _second_step_asked_again(self, *attempts):
        scratch = self._scratch(steps.StepScratch)
        completed, _ = scratch.run(
            steps.chained("one", "two"), {"one": [steps.built("one")], "two": [OVER_TARGET, *attempts]}
        )
        self.assertEqual(completed.returncode, 0, fixtures.tail(completed))
        return scratch.turns()[2:]

    def test_a_step_asked_again_in_its_session_is_told_each_failing_check(self):
        (again,) = self._second_step_asked_again(steps.built("two", "one"))
        self.assertEqual(again["kind"], "continued")
        self._told(again["prompt"])

    def test_a_step_that_lost_its_session_is_told_each_failing_check_in_the_new_one(self):
        lost, *_, fresh = self._second_step_asked_again(steps.built("two", "one", lost=True))
        self.assertEqual((lost["kind"], fresh["kind"]), ("continued", "fresh"))
        self._told(fresh["prompt"])

    def test_a_repair_in_a_new_session_is_told_what_the_first_repair_measured(self):
        scratch = self._scratch(finishes.Scratch)
        wrong = {"writes": {"a.py": finishes.WRONG, finishes.TEST_FILE: finishes.PROPERTY_TEXT}}
        completed, _ = scratch.built(
            [finishes.built_step()], {"first": [wrong, OVER_TARGET, BUILT]}, reask=scratch.continuing_worker()
        )
        self.assertEqual(completed.returncode, 0, fixtures.tail(completed))
        self._told(scratch.attempts("first")[2])

    def _check_author_started_again(self, *attempts):
        scratch = self._scratch(finishes.Scratch)
        completed, _ = scratch.built(
            [finishes.lock_author(), finishes.builder()],
            {
                "check-author": [
                    *attempts,
                    {"writes": {finishes.TEST_FILE: finishes.PROPERTY_TEXT, "a.py": finishes.RIGHT}},
                ],
                "first": [{"writes": {"a.py": finishes.RIGHT}}],
            },
            reask=scratch.continuing_worker(),
            saved=True,
        )
        self.assertEqual(completed.returncode, 0, fixtures.tail(completed))
        return scratch.attempts("check-author")[-1]

    def test_a_check_author_starting_again_is_told_each_failing_check(self):
        self._told(self._check_author_started_again(OVER_TARGET))

    def test_a_check_author_starting_again_after_a_refusal_is_told_both_failures(self):
        refused = {"writes": {finishes.TEST_FILE: finishes.REFUSED_LOCK}}
        note = self._check_author_started_again(refused, OVER_TARGET)
        self.assertIn("tests/test_a.py::A.works", note.split("An earlier attempt at this work failed")[1])
        self._told(note)


if __name__ == "__main__":
    unittest.main()
