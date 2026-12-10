import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import core
import isolation
import isolation
import mitosis
import run
import test_run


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


GREET = "def greet():\n    return 'hi'\n"
GREET_THERE = "def greet():\n    return 'hi there'\n"
GREET_AND_SHOUT = GREET + "\n\ndef shout():\n    return greet().upper()\n"


class SameBatchOwner(test_run.RepoCase):
    def _batch(self, support_names=None, feature_names=None):
        self.seed_existing("helper.py", GREET)
        plan = core.plan(
            [
                test_run.step("support", ["helper.py"], msp="first"),
                test_run.step("feature", ["feature.py"], msp="first"),
            ]
        )
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        support, feature = test_run.lane_named(plan, "support"), test_run.lane_named(plan, "feature")
        prior = {
            support: self._held(trees[0], support, {"helper.py": GREET_THERE}, support_names),
            feature: self._held(
                trees[0], feature, {"feature.py": "import helper\n", "helper.py": GREET_AND_SHOUT}, feature_names
            ),
        }
        records = self.dispatch(plan, trees, prior=prior)
        return records, trees[0]["branch"], support, feature

    def _held(self, tree, lane, writes, names):
        folders = isolation.lane_folders(self.run_dir, lane)
        start = isolation.cut_clone(tree, folders)
        for path, content in sorted(writes.items()):
            test_run.write(os.path.join(folders["clone"], path), content)
        returned = {} if names is None else {"returned": {"status": "ok", "files_changed": names, "notes": ""}}
        return {"lane": lane, "msp": 0, "state": run.LANE_HELD, "commit": None, "start": start, **returned}

    def _on_branch(self, branch, path):
        return test_run.sh(["git", "show", "%s:%s" % (branch, path)], self.repo)

    def a_later_lane_in_a_batch_keeps_its_change_to_the_earlier_lanes_file(self):
        records, branch, support, feature = self._batch()
        self.assertEqual(
            records[feature]["foreign_writes"],
            [{"path": "helper.py", "owner": support, "suspects": [feature]}],
        )
        self.assertEqual(self._on_branch(branch, "helper.py"), GREET_AND_SHOUT.strip())
        subjects = test_run.sh(["git", "log", "--format=%s", "main.." + branch], self.repo).splitlines()
        self.assertTrue(
            any(subject.endswith("keep changes to files other Lanes own (helper.py)") for subject in subjects),
            subjects,
        )

    def a_later_lane_whose_reply_names_only_its_own_files_still_carries_the_write(self):
        records, branch, support, feature = self._batch(["helper.py"], ["feature.py"])
        self.assertEqual(
            records[feature]["foreign_writes"],
            [{"path": "helper.py", "owner": support, "suspects": [feature]}],
        )
        self.assertEqual(records[support]["foreign_writes"], [])
        self.assertEqual(self._on_branch(branch, "helper.py"), GREET_AND_SHOUT.strip())


class KeptWritePins(unittest.TestCase):
    def a_foreign_write_is_judged_as_the_branch_holds_it(self):
        plan = {
            "lanes": [{"msp": 0, "steps": ["support"]}, {"msp": 0, "steps": ["feature"]}],
            "msps": [{"label": "first", "steps": ["support", "feature"]}],
        }
        records = {
            "0": {"state": "ok", "replayed": {}},
            "1": {
                "state": "ok",
                "replayed": {"helper.py": [100644, "0" * 40], "notes.txt": None},
                "foreign_writes": [{"path": "helper.py", "owner": 0, "suspects": [1]}],
            },
        }
        self.assertEqual(isolation.msp_replayed(plan, 0, records), {"notes.txt": None})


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
