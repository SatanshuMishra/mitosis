import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import core
import handoff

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

    def test_the_brief_says_when_a_check_is_an_unreached_target(self):
        self.assertIn("`checks`", core.RETURN_CONTRACT)
        self.assertIn("unreached-target", core.RETURN_CONTRACT)


if __name__ == "__main__":
    unittest.main()
