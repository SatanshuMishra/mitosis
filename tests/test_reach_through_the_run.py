import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import test_every_finding as fixtures
import test_finishes_the_work as finishes

BUILT = {"writes": {"a.py": finishes.RIGHT, finishes.TEST_FILE: finishes.PROPERTY_TEXT}}
COUNTED = (
    "import os, sys\n"
    "with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'calls'), 'a') as handle:\n"
    "    handle.write('x')\n"
)
ALWAYS_RED = COUNTED + "print('FAIL test_existing')\nsys.exit(1)\n"
RED_WITH_NUL = COUNTED + "sys.stdout.write('FAIL \\0 test_existing')\nsys.exit(1)\n"
GREEN_ONCE_FIXED = COUNTED + "sys.exit(0 if os.path.exists('fixed.txt') else 1)\n"


class ReachThroughTheRun(unittest.TestCase):
    def setUp(self):
        self.scratch = finishes.Scratch()
        self.addCleanup(self.scratch.close)

    def reach_flags(self, body):
        script = os.path.join(self.scratch.stubs, "reach.py")
        fixtures.put(script, body)
        return ("--reach-command", "%s %s" % (sys.executable, script))

    def reach_calls(self):
        counted = os.path.join(self.scratch.stubs, "calls")
        if not os.path.exists(counted):
            return 0
        with open(counted, encoding="utf-8") as handle:
            return len(handle.read())

    def built(self, jobs, flags):
        return self.scratch.built(
            [finishes.built_step()],
            {"first": jobs},
            push=True,
            flags=flags,
            reask=self.scratch.continuing_worker(),
        )

    def held(self, summary):
        (msp,) = summary["msps"]
        return msp

    def a_part_whose_reached_tests_stay_red_is_repaired_once_and_held(self):
        flags = self.reach_flags(ALWAYS_RED)
        completed, summary = self.built([BUILT], flags)
        self.assertEqual(self.held(summary)["state"], "gate-failed")
        self.assertIn("test_existing", self.held(summary)["reason"])
        self.assertNotEqual(completed.returncode, 0)
        self.assertEqual(self.reach_calls(), 2)
        self.assertEqual(len(set(self.scratch.sessions("first"))), 1)

        resumed, again = self.built([BUILT], flags + ("--resume",))
        self.assertEqual(self.held(again)["state"], "gate-failed")
        self.assertLessEqual(self.reach_calls(), 3)

    def a_part_ships_once_its_builder_turns_the_reached_tests_green(self):
        completed, summary = self.built([BUILT, {"writes": {"fixed.txt": "1"}}], self.reach_flags(GREEN_ONCE_FIXED))
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(self.held(summary)["state"], "shipped")
        self.assertTrue(self.scratch.on_branch("mitosis/first", "fixed.txt"))
        self.assertEqual(self.reach_calls(), 2)

    def reached_output_holding_a_nul_byte_still_ends_in_a_summary(self):
        completed, summary = self.built([BUILT], self.reach_flags(RED_WITH_NUL))
        self.assertEqual(self.held(summary)["state"], "gate-failed")
        self.assertNotIn("\0", self.held(summary)["reason"])


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(
        ReachThroughTheRun(name)
        for name in (
            "a_part_whose_reached_tests_stay_red_is_repaired_once_and_held",
            "a_part_ships_once_its_builder_turns_the_reached_tests_green",
            "reached_output_holding_a_nul_byte_still_ends_in_a_summary",
        )
    )


if __name__ == "__main__":
    unittest.main()
