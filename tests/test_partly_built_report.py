import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import step_scratch as steps
import test_every_finding as fixtures


class PartlyBuiltReport(unittest.TestCase):
    def setUp(self):
        self.scratch = steps.StepScratch()
        self.addCleanup(self.scratch.close)

    def _part_with_a_consumer(self):
        return [
            *steps.chained("one", "two", "three"),
            fixtures.step("beyond", ["beyond.txt"], "beyond", after=["three"]),
        ]

    def test_a_part_whose_second_step_fails_is_reported_partly_built_and_a_resume_ships_it(self):
        failing = {
            "one": [steps.built("one")],
            "two": [steps.wrong("two", "one"), steps.wrong("two", "one"), steps.built("two", "one")],
            "three": [steps.built("three", "one", "two")],
            "beyond": [{"writes": {"beyond.txt": "beyond\n"}}],
        }
        completed, summary = self.scratch.run(self._part_with_a_consumer(), failing, push=True)
        self.assertEqual(completed.returncode, 10, fixtures.tail(completed))
        part, beyond = summary["msps"]
        commit = self.scratch.commit_of("feat: one")
        self.assertEqual((part["state"], part["branch"]), ("partly-built", "mitosis/part"))
        self.assertEqual(beyond["state"], "blocked")
        for told in (
            "mitosis/part holds one (%s)" % commit[:12],
            "the Step two failed: ",
            "tests/test_two.py::T.works failed",
            "not started: three",
            "--resume",
        ):
            self.assertIn(told, part["reason"])
        self.assertEqual(
            [(row["name"], row["state"], row["commit"]) for row in summary["lanes"][0]["step_states"]],
            [("one", "committed", commit), ("two", "failed", None), ("three", "not-started", None)],
        )
        self.assertIn(
            ("part", None, "partly-built", 10),
            [(entry["msp"], entry["lane"], entry["kind"], entry["exit"]) for entry in summary["findings"]],
        )
        self.assertTrue(
            [line for line in summary["attention"] if line.startswith("MSP part is partly-built: ")],
            summary["attention"],
        )
        self.assertIsNone(part["gate"]["outcome"])
        self.assertFalse(self.scratch.pushed("mitosis/part"))
        self.assertFalse(os.path.exists(self.scratch.pr_log))
        self.assertEqual(self.scratch.subjects(), ["feat: one"])

        resumed, summary = self.scratch.run(self._part_with_a_consumer(), failing, "--resume", push=True)
        self.assertEqual(resumed.returncode, 0, fixtures.tail(resumed))
        self.assertEqual([msp["state"] for msp in summary["msps"]], ["shipped", "shipped"])
        self.assertEqual(self.scratch.subjects(), ["feat: one", "feat: two", "feat: three"])

    def test_a_part_whose_first_step_fails_stays_blocked(self):
        completed, summary = self.scratch.run(
            steps.chained("one", "two"), {"one": [steps.wrong("one")], "two": [steps.built("two")]}
        )
        self.assertEqual(completed.returncode, 10, fixtures.tail(completed))
        self.assertEqual(summary["msps"][0]["state"], "blocked")


if __name__ == "__main__":
    unittest.main()
