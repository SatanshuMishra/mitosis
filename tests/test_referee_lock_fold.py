import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import own_tests

REPORT = "tests/test_report.py"
SUMMARY = "tests/snapshots/summary.txt"
MATCHES = {"file": REPORT, "test": "Report.matches"}


def check_author(name, files):
    return {"name": name, "role": "check-author", "msp": "summary", "files": list(files)}


def order(files, acceptance=(), after=()):
    base = {"name": "order", "msp": "summary", "files": list(files), "acceptance": list(acceptance)}
    return {**base, "after": list(after)} if after else base


class FoldLock(unittest.TestCase):
    def a_check_authors_snapshot_reaches_the_steps_that_take_its_tests(self):
        steps, notices = own_tests.folded(
            [
                check_author("check-author-summary", [REPORT, SUMMARY, "tests/snapshots/locked.txt"]),
                order(["ledger.py"], [MATCHES], ["check-author-summary"]),
            ],
            ("tests/snapshots/locked.txt",),
        )
        self.assertEqual([step["name"] for step in steps], ["order"])
        self.assertEqual(steps[0]["files"], ["ledger.py", REPORT, SUMMARY])
        self.assertIn(
            "tests/snapshots/summary.txt, written by the check-author Step check-author-summary, is "
            "named by no Step's acceptance and goes to the lock stage of the MSP of the Steps that "
            "take that Step's test files",
            notices,
        )
        self.assertIn(
            "tests/snapshots/locked.txt, written by the check-author Step check-author-summary, is "
            "named by no Step's acceptance and is dropped, because it is locked by the charter and "
            "no Step may write the referee",
            notices,
        )
        self.assertEqual(
            [notice for notice in notices if SUMMARY in notice and "is dropped" in notice], []
        )
        self.assertIn(
            "the check-author Step check-author-summary is folded: each Step whose acceptance names "
            "its files writes them, so no lock stage runs for them",
            notices,
        )

    def a_check_authors_snapshot_no_step_takes_is_dropped(self):
        steps, notices = own_tests.folded(
            [
                check_author("check-author-unused", ["tests/test_unused.py", "tests/snapshots/unused.txt"]),
                order(["ledger.py"]),
            ]
        )
        self.assertEqual([step["name"] for step in steps], ["order"])
        self.assertEqual(steps[0]["files"], ["ledger.py"])
        self.assertIn(
            "tests/snapshots/unused.txt, written by the check-author Step check-author-unused, is "
            "named by no Step's acceptance and is dropped",
            notices,
        )

    def a_check_authors_snapshot_a_step_already_writes_goes_to_the_lock_stage(self):
        steps, notices = own_tests.folded(
            [
                check_author("check-author-summary", [REPORT, SUMMARY]),
                order(["ledger.py", SUMMARY], [MATCHES], ["check-author-summary"]),
            ]
        )
        self.assertEqual([step["name"] for step in steps], ["order"])
        self.assertEqual(steps[0]["files"], ["ledger.py", SUMMARY, REPORT])
        self.assertIn(
            "tests/snapshots/summary.txt, written by the check-author Step check-author-summary, is "
            "named by no Step's acceptance and goes to the lock stage of the MSP of the Steps that "
            "take that Step's test files",
            notices,
        )
        self.assertEqual([notice for notice in notices if "stays with Step order" in notice], [])


def load_tests(loader, standard, pattern):
    suite = unittest.TestSuite()
    suite.addTests(
        FoldLock(name)
        for name in (
            "a_check_authors_snapshot_reaches_the_steps_that_take_its_tests",
            "a_check_authors_snapshot_no_step_takes_is_dropped",
            "a_check_authors_snapshot_a_step_already_writes_goes_to_the_lock_stage",
        )
    )
    return suite


if __name__ == "__main__":
    unittest.main()
