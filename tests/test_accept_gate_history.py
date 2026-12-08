import argparse
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

from test_metrics_run import events_of, isolated, named, summary_of

ARGS = argparse.Namespace(plan_only=False, resume=False, no_push=True, items="items.json", concurrency=1)

NO_GATES = {"pass": 0, "weak": 0, "inert": 0, "inconclusive": 0, "not_applicable": 0}


def opened(folder):
    import metrics
    import mitosis

    return metrics.opened(ARGS, None, folder, os.path.join(folder, "run"), {}, mitosis.achieved_parallelism)


class GateHistory(unittest.TestCase):
    def a_second_gate_of_one_msp_keeps_the_first(self):
        with isolated() as (home, store), tempfile.TemporaryDirectory() as folder:
            recorder = opened(folder)
            recorder.observe("gated", {"msp": 0, "gate": {"outcome": "inconclusive"}, "reused": False, "seconds": 1})
            recorder.observe("gated", {"msp": 0, "gate": {"outcome": "pass"}, "reused": True, "seconds": 2})
            recorder.observe("msp-finished", {"msp": 0, "record": {"state": "committed"}})
            recorder.ended(0, "shipped")
            lines = events_of(store)
            summary = summary_of(store)
        self.assertEqual(summary["gates"], {**NO_GATES, "pass": 1, "inconclusive": 1})
        self.assertEqual(summary["gates_reused"], 1)
        self.assertEqual(
            summary["msp_runs"],
            [{"msp": "0", "state": "committed", "gate": "pass", "gates": ["inconclusive", "pass"], "reconcile_clean": None}],
        )
        self.assertEqual([line["outcome"] for line in named(lines, "gate")], ["inconclusive", "pass"])

    def an_msp_never_gated_lists_no_outcome(self):
        with isolated() as (home, store), tempfile.TemporaryDirectory() as folder:
            recorder = opened(folder)
            recorder.observe("msp-finished", {"msp": 0, "record": {"state": "blocked"}})
            recorder.ended(11, "a Lane or MSP was blocked by a predecessor")
            summary = summary_of(store)
        self.assertEqual(
            summary["msp_runs"],
            [{"msp": "0", "state": "blocked", "gate": None, "gates": [], "reconcile_clean": None}],
        )
        self.assertEqual(summary["gates"], NO_GATES)


def load_tests(loader, standard, pattern):
    suite = unittest.TestSuite()
    for case, names in (
        (
            GateHistory,
            (
                "a_second_gate_of_one_msp_keeps_the_first",
                "an_msp_never_gated_lists_no_outcome",
            ),
        ),
    ):
        suite.addTests(case(name) for name in names)
    return suite


if __name__ == "__main__":
    unittest.main()
