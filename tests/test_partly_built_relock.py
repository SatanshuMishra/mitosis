import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import test_every_finding as fixtures
import test_relock as relock

BUILT = "def add(a, b):\n    return a + b\n"
SUMS_NOTHING = BUILT + "\n\ndef total(values):\n    return 0\n"
THIRD = "tests/test_third.py"
THIRD_PROPERTY = {"file": THIRD, "test": "Third.empties"}
THIRD_CHECK = (
    "import unittest\n\nfrom calc import total\n\n\n"
    "class Third(unittest.TestCase):\n    def empties(self):\n        self.assertEqual(total([]), 0)\n"
)
ANY_STEP = "[sys.argv[1] if sys.argv[1] == 'lock' else os.environ['MITOSIS_ITEM']]"


def partly_built(case, properties, authored):
    built = relock.Unbuilt(
        case,
        [
            relock.step("build", ["calc.py"], relock.LABEL, [relock.PROPERTY]),
            relock.step("sum", ["calc.py"], relock.LABEL, properties, ["build"]),
        ],
        {"build": {"step": "build", "writes": {"calc.py": BUILT, relock.CHECK: relock.LOCKED_CHECK}}},
        authored,
    )
    with open(built.state, encoding="utf-8") as handle:
        rows = json.load(handle)["lanes"]["0"]["steps"]
    case.assertEqual([(row["name"], row["state"]) for row in rows], [("build", "committed"), ("sum", "failed")])
    return built


class ARelockOnAPartlyBuiltLane(unittest.TestCase):
    def test_the_check_of_a_step_not_built_yet_is_unjudged_and_not_refused(self):
        built = partly_built(self, [relock.OTHER_PROPERTY], (relock.CHECK, relock.OTHER))
        built.commit({relock.OTHER: relock.OTHER_REPAIRED})
        completed = built.relock(relock.OTHER)
        self.assertEqual(completed.returncode, 0, relock.tail(completed))
        self.assertEqual(relock.last_line(completed)["unjudged"], [relock.OTHER])

    def test_an_emptied_check_of_that_step_holds_the_part_once_the_step_is_built(self):
        built = partly_built(
            self, [relock.OTHER_PROPERTY, THIRD_PROPERTY], (relock.CHECK, relock.OTHER, THIRD)
        )
        built.commit({relock.OTHER: relock.VACUOUS_OTHER, THIRD: THIRD_CHECK})
        built.relock(relock.OTHER, THIRD)
        worker = os.path.join(built.scratch.stubs, "worker.py")
        with open(worker, encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn(ANY_STEP, text)
        fixtures.put(worker, text.replace(ANY_STEP, "['sum']"))
        built.scratch.jobs({"sum": {"step": "sum", "writes": {"calc.py": SUMS_NOTHING}}})
        completed = built.scratch.build(built.items, "--resume")
        with open(built.state, encoding="utf-8") as handle:
            state = json.load(handle)["msps"]["0"]["state"]
        self.assertEqual((completed.returncode, state), (21, "gate-failed"), relock.tail(completed))


if __name__ == "__main__":
    unittest.main()
