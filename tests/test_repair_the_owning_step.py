import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import step_scratch as steps
import test_every_finding as fixtures

REACH = "import os, sys\nsys.exit(0 if os.path.exists('fixed.txt') else 1)\n"


class RepairTheOwningStep(unittest.TestCase):
    def setUp(self):
        self.scratch = steps.StepScratch()
        self.addCleanup(self.scratch.close)

    def _two_sessions(self, first, second, *flags):
        completed, summary = self.scratch.run(
            steps.chained("one", "two"),
            {"one": [steps.built("one", summarised=True), *first], "two": second},
            *flags,
        )
        self.assertEqual(completed.returncode, 0, fixtures.tail(completed))
        turns = self.scratch.turns()
        self.assertNotEqual(turns[0]["session"], turns[1]["session"])
        return turns, summary

    def test_a_first_steps_failing_test_returns_to_the_session_that_built_it(self):
        turns, summary = self._two_sessions([steps.built("one", "two")], [steps.built("two")])
        self.assertEqual(
            [(turn["kind"], turn["session"]) for turn in turns[2:]], [("continued", turns[0]["session"])]
        )
        self.assertIn("the Step `one`", turns[2]["prompt"])
        self.assertIn("tests/test_one.py::T.works", turns[2]["prompt"])
        self.assertEqual(self.scratch.subjects(), ["chore: one", "chore: two", "chore: one"])
        self.assertEqual(
            [(row["name"], row["session_id"]) for row in summary["lanes"][0]["step_states"]],
            [("one", turns[0]["session"]), ("two", turns[1]["session"])],
        )

    def test_a_session_that_cannot_take_the_repair_leaves_it_to_a_new_one_briefed_on_that_step(self):
        turns, summary = self._two_sessions([steps.built("one", "two", lost=True)] * 2, [steps.built("two")])
        self.assertEqual([turn["kind"] for turn in turns[-2:]], ["continued", "fresh"])
        self.assertNotIn(turns[-1]["session"], [turn["session"] for turn in turns[:-1]])
        self.assertIn("build one", turns[-1]["prompt"])
        self.assertNotIn("build two", turns[-1]["prompt"])
        self.assertEqual(summary["lanes"][0]["step_states"][0]["session_id"], turns[-1]["session"])

    def test_a_reached_test_returns_to_the_last_step_that_landed(self):
        script = os.path.join(self.scratch.stubs, "reach.py")
        fixtures.put(script, REACH)
        turns, _ = self._two_sessions(
            [],
            [steps.built("two", "one"), {"writes": {"fixed.txt": "1"}}],
            "--reach-command",
            "%s %s" % (sys.executable, script),
        )
        self.assertEqual(
            [(turn["kind"], turn["session"]) for turn in turns[2:]], [("continued", turns[1]["session"])]
        )


if __name__ == "__main__":
    unittest.main()
