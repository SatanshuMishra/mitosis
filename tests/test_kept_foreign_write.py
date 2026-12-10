import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import mitosis


class KeptWriteExit(unittest.TestCase):
    def a_foreign_write_is_listed_and_sets_no_exit_code(self):
        plan = {
            "lanes": [{"msp": 0, "steps": ["support"]}, {"msp": 0, "steps": ["feature"]}],
            "msps": [{"label": "first", "steps": ["support", "feature"]}],
        }
        state = {
            "worktrees": [{"msp": 0}],
            "lanes": {
                "0": {"state": "ok"},
                "1": {"state": "ok", "foreign_writes": [{"path": "helper.py", "owner": 0, "suspects": [1]}]},
            },
            "msps": {
                "0": {
                    "state": "committed",
                    "gate": {"outcome": "pass", "blocks": False},
                    "reconcile": {"undeclared": [], "unwritten": [], "crossing": []},
                }
            },
        }
        self.assertEqual(mitosis.exit_code(state, plan), 0)
        self.assertEqual(
            mitosis.findings(state, plan),
            [{"msp": "first", "lane": 1, "kind": "foreign", "exit": 8, "detail": "helper.py"}],
        )


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(
        case(name)
        for case in sorted(globals().values(), key=repr)
        if isinstance(case, type) and issubclass(case, unittest.TestCase)
        for name in sorted(vars(case))
        if not name.startswith("_") and callable(getattr(case, name))
    )


if __name__ == "__main__":
    unittest.main()
