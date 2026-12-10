import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import core

SOURCE = {"path": "/work/spec.md", "sha256": "0" * 64}
SUMMARY = "tests/snapshots/summary.txt"


def step(name, files, msp=None, task=None):
    base = {
        "name": name,
        "task": task or "Build %s." % name,
        "files": list(files),
        "acceptance": [],
        "source": SOURCE,
    }
    return {**base, "msp": msp} if msp else base


def by_name(plan, name):
    return next(item for item in plan["items"] if item["name"] == name)


class PlanLock(unittest.TestCase):
    def _charter(self, text):
        folder = tempfile.mkdtemp(prefix="mitosis-referee-plan-")
        self.addCleanup(shutil.rmtree, folder, True)
        path = os.path.join(folder, "charter.md")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def a_snapshot_a_step_names_goes_to_its_msps_lock_stage(self):
        plan = core.plan([step("order", ["ledger.py", SUMMARY], "summary", "Order by total.")])
        self.assertEqual([item["name"] for item in plan["items"]], ["order"])
        self.assertEqual(by_name(plan, "order")["files"], ["ledger.py"])
        self.assertEqual(plan["locked"], [SUMMARY])
        self.assertEqual(len(plan["check_authors"]), 1)
        entry = plan["check_authors"][0]
        self.assertEqual(entry["msp"], 0)
        self.assertEqual(entry["label"], "summary")
        self.assertEqual(entry["name"], "check-author-summary")
        self.assertEqual(entry["slice"], [SUMMARY])
        self.assertEqual([msp["label"] for msp in plan["msps"]], ["summary"])
        self.assertEqual(plan["msps"][0]["steps"], ["order"])

    def each_built_in_marker_goes_to_the_lock_stage(self):
        for path in (
            "tests/conftest.py",
            "tests/__snapshots__/calc.snap",
            "tests/perf_baseline.json",
            "tests/allowlist.txt",
            "tests/skiplist.txt",
        ):
            with self.subTest(path=path):
                plan = core.plan([step("build", ["calc.py", path])])
                self.assertEqual(by_name(plan, "build")["files"], ["calc.py"])
                self.assertEqual([entry["slice"] for entry in plan["check_authors"]], [[path]])
                self.assertEqual(plan["locked"], [path])

    def steps_naming_one_referee_path_build_in_one_msp(self):
        shared = "tests/snapshots/s.txt"
        plan = core.plan([step("a", ["a.py", shared]), step("b", ["b.py", shared])])
        self.assertEqual(len(plan["msps"]), 1)
        self.assertEqual(plan["msps"][0]["steps"], ["a", "b"])
        self.assertEqual(len(plan["check_authors"]), 1)
        self.assertEqual(plan["check_authors"][0]["msp"], 0)
        self.assertEqual(plan["check_authors"][0]["slice"], [shared])
        self.assertNotIn(shared, by_name(plan, "a")["files"])
        self.assertNotIn(shared, by_name(plan, "b")["files"])

    def each_msp_locks_the_referee_paths_its_own_steps_name(self):
        plan = core.plan(
            [
                step("a", ["a.py", "tests/snapshots/a.txt"], "one"),
                step("b", ["b.py", "tests/snapshots/b.txt"], "two"),
            ]
        )
        self.assertEqual(len(plan["check_authors"]), 2)
        entries = {entry["label"]: entry for entry in plan["check_authors"]}
        self.assertEqual(entries["one"]["slice"], ["tests/snapshots/a.txt"])
        self.assertEqual(entries["two"]["slice"], ["tests/snapshots/b.txt"])
        labels = [msp["label"] for msp in plan["msps"]]
        self.assertEqual(entries["one"]["msp"], labels.index("one"))
        self.assertEqual(entries["two"]["msp"], labels.index("two"))
        self.assertIn("tests/snapshots/a.txt", plan["locked"])
        self.assertIn("tests/snapshots/b.txt", plan["locked"])

    def a_step_whose_every_file_is_a_referee_path_is_refused(self):
        with self.assertRaises(core.ValidationError) as caught:
            core.plan([step("refresh", ["tests/snapshots/s.txt"], "summary", "Refresh the snapshot.")])
        self.assertEqual(
            caught.exception.errors,
            (
                "refresh: every file it names is a built-in referee path, which its MSP's lock "
                "stage writes, so it leaves a Worker nothing to build; name those paths in the "
                "files of the Step whose work changes them",
            ),
        )

    def a_charter_locked_path_is_refused_and_a_built_in_one_is_not(self):
        charter = self._charter("# Charter\n\n- Locked: tests/snapshots/locked.txt\n")
        with self.assertRaises(core.ValidationError) as caught:
            core.plan(
                [
                    step("build", ["calc.py", "tests/snapshots/locked.txt"]),
                    step("conf", ["conf.py", "tests/conftest.py"]),
                ],
                charter=charter,
            )
        self.assertEqual(
            caught.exception.errors,
            (
                "build: writes tests/snapshots/locked.txt, which locked by the charter; no Step "
                "may write the referee",
            ),
        )

    def the_lock_brief_carries_the_referee_path_and_the_step_task(self):
        charter = self._charter("# Charter\n\n- Locked: tests/test_locked.py\n")
        plan = core.plan(
            [step("order", ["ledger.py", SUMMARY], "summary", "List categories by total, largest first.")],
            charter=charter,
        )
        self.assertEqual(len(plan["check_authors"]), 1)
        brief = plan["check_authors"][0]["brief"]
        self.assertEqual(brief["write_set"], [SUMMARY])
        self.assertEqual(brief["document"], "/work/spec.md")
        self.assertIn("List categories by total, largest first.", brief["text"])
        self.assertIn(
            "Write tests/snapshots/summary.txt exactly as the finished work of MSP summary leaves "
            "them: they are referee files no Worker may write, and the build is judged against "
            "what you write.",
            brief["text"],
        )
        self.assertNotIn("Never write any test configuration", brief["text"])
        self.assertNotIn("Never write them or any test configuration", brief["text"])

    def the_lane_brief_lists_the_referee_path_as_locked(self):
        plan = core.plan(
            [step("order", ["ledger.py", SUMMARY], "summary", "List categories by total, largest first.")]
        )
        self.assertEqual(len(plan["briefs"]), 1)
        brief = plan["briefs"][0]
        self.assertIn(SUMMARY, brief["locked"])
        self.assertEqual(brief["write_set"], ["ledger.py"])
        self.assertIn("The locked checks tests/snapshots/summary.txt are read-only.", brief["text"])


def load_tests(loader, standard, pattern):
    suite = unittest.TestSuite()
    suite.addTests(
        PlanLock(name)
        for name in (
            "a_snapshot_a_step_names_goes_to_its_msps_lock_stage",
            "each_built_in_marker_goes_to_the_lock_stage",
            "steps_naming_one_referee_path_build_in_one_msp",
            "each_msp_locks_the_referee_paths_its_own_steps_name",
            "a_step_whose_every_file_is_a_referee_path_is_refused",
            "a_charter_locked_path_is_refused_and_a_built_in_one_is_not",
            "the_lock_brief_carries_the_referee_path_and_the_step_task",
            "the_lane_brief_lists_the_referee_path_as_locked",
        )
    )
    return suite


if __name__ == "__main__":
    unittest.main()
