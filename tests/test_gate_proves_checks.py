import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import run
import test_relock as relocks
from test_referee_lock import step, tail

VACUOUS_THROUGH_A_HELPER = "from support import READY\n" + relocks.WEAKENED_CHECK.replace(
    "assertTrue(True)", "assertTrue(READY)"
)


def judged(code, outside, failing_steps, with_work=0):
    outcome, reason = run.work_outcome(with_work)
    entry = {"step": "build", "outcome": outcome, "reason": reason, "with_work": with_work, "reverted": code}
    return run._base_run_verdict(entry, outside, frozenset(failing_steps))["outcome"]


class GateProvesChecks(unittest.TestCase):
    def test_a_folded_check_its_own_lane_wrote_to_assert_nothing_holds_the_part(self):
        built = relocks.Unbuilt(
            self,
            [step("build", ["calc.py"], relocks.LABEL, [relocks.PROPERTY])],
            {
                "build": {
                    "step": "build",
                    "writes": {
                        "calc.py": relocks.CALC,
                        relocks.CHECK: VACUOUS_THROUGH_A_HELPER,
                        relocks.HELPER: "READY = True\n",
                    },
                }
            },
            (relocks.CHECK, relocks.HELPER),
        )
        self.assertEqual(built.lanes(), {"0": ("ok", True)})
        self.assertEqual(built.gated(), {"Calc.adds": ("inert", 0)})

    def test_what_a_base_run_makes_of_a_check(self):
        for case, given, outcome in (
            ("fails on the base", (1, True, ("build",)), "pass"),
            ("passes on the base beside a failing check of its Step", (0, False, ("build",)), "pass"),
            ("passes on the base with no failing check in its Step", (0, False, ("other",)), "inert"),
            ("changed outside a Lane, beside a failing check of its Step", (0, True, ("build",)), "inert"),
            ("could not run on the base", (2, False, ()), "pass"),
            ("changed outside a Lane and could not run on the base", (2, True, ()), "inconclusive"),
            ("fails against the work", (0, True, (), 1), "inconclusive"),
        ):
            with self.subTest(case=case):
                self.assertEqual(judged(*given), outcome)


if __name__ == "__main__":
    unittest.main()
