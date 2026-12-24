import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import run

PRICE = "def price():\n    return 2\n"
RAISED = "def price():\n    return 3\n"
EXISTING_TEST = (
    "import unittest\n\nimport shop\n\n\nclass Shop(unittest.TestCase):\n"
    "    def test_price_is_two(self):\n        self.assertEqual(shop.price(), 2)\n"
)
FAILING_NAME = "test_price_is_two"
BRANCH = "mitosis/shop"
GATE_INPUTS_BEFORE_THE_FLAG = "819a5ae28b78c7fc731199f88d6ce0886001e8cb7ed2129825f60ae4378ef562"
PASSING_GATE = {
    "gate": {"properties": [{"file": "tests/test_till.py", "test": "Till.opens", "with_work": 0}]},
    "gate_error": None,
}

REACH = r'''
import json
import os
import subprocess
import sys

log, worktree, base, msp, run_dir = sys.argv[1:]


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout.split()


entry = {
    "worktree": worktree,
    "cwd": os.getcwd(),
    "base": base,
    "msp": msp,
    "run_dir": run_dir,
    "head": git("rev-parse", "HEAD"),
    "branch": git("branch", "--show-current"),
    "changed": git("diff", "--name-only", base),
    "files": sorted(os.listdir(".")),
    "linked": [name for name in sorted(os.listdir(".")) if os.path.islink(name)],
}
with open(log, "a", encoding="utf-8") as handle:
    handle.write(json.dumps(entry) + "\n")
if os.path.exists("unjudgeable"):
    sys.exit(3)
sys.exit(subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"]).returncode)
'''


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


class ReachStage(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="mitosis-reach-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo = os.path.join(self.tmp, "repo")
        self.record = os.path.join(self.tmp, "reached.jsonl")
        self.log_dir = os.path.join(self.tmp, "run", "gate", "reach-msp-0")
        os.makedirs(self.repo)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        put(os.path.join(self.repo, ".gitignore"), "__pycache__/\nnode_modules\n")
        put(os.path.join(self.repo, "tests", "__init__.py"), "")
        put(os.path.join(self.repo, "tests", "test_shop.py"), EXISTING_TEST)
        self.base = self.committed("shop.py", PRICE)
        put(os.path.join(self.repo, "node_modules", "installed.txt"), "installed\n")
        put(os.path.join(self.repo, "uncommitted.txt"), "left out\n")
        script = put(os.path.join(self.tmp, "reach.py"), REACH)
        self.command = " ".join(
            [shlex.quote(word) for word in (sys.executable, script, self.record)]
            + ["{worktree}", "{base}", "{msp}", "{run_dir}"]
        )

    def git(self, *args):
        return subprocess.run(
            ["git", *args], cwd=self.repo, capture_output=True, text=True, check=True
        ).stdout.strip()

    def committed(self, path, text):
        put(os.path.join(self.repo, path), text)
        self.git("add", "--", ".gitignore", "tests", path)
        self.git("commit", "-q", "-m", "change " + path)
        return self.git("rev-parse", "HEAD")

    def head_with(self, path, text):
        self.git("checkout", "-q", "--detach", self.base)
        return self.committed(path, text)

    def reached(self, head, command=None):
        return run.msp_reach(
            self.repo,
            self.base,
            head,
            command or self.command,
            self.log_dir,
            {"msp": "shop", "run_dir": os.path.join(self.tmp, "run")},
            None,
            self.repo,
            None,
        )

    def outcome(self, head, command=None):
        hold, told = run._reach_outcome(self.reached(head, command), BRANCH)
        return run._held_back(PASSING_GATE, BRANCH, None, None, hold), told

    def records(self):
        if not os.path.exists(self.record):
            return []
        with open(self.record, encoding="utf-8") as handle:
            return [json.loads(line) for line in handle]

    def a_head_whose_reached_tests_fail_is_held_with_their_output(self):
        breaking = self.head_with("shop.py", RAISED)
        keeping = self.head_with("till.py", "OPEN = True\n")
        unjudgeable = self.head_with("unjudgeable", "")

        self.assertIsNone(run.msp_reach(self.repo, self.base, breaking, None, self.log_dir, {}))
        self.assertIsNone(self.reached(self.base))
        self.assertEqual(self.records(), [])

        held, told = self.outcome(breaking)
        self.assertEqual(held["state"], "gate-failed")
        self.assertTrue(
            held["reason"].startswith(
                "existing tests the change reaches failed against the finished work, so %s was "
                "committed and not pushed: " % BRANCH
            ),
            held["reason"],
        )
        self.assertIn(FAILING_NAME, held["reason"])
        self.assertEqual(told, ())
        (seen,) = self.records()
        self.assertEqual(seen["worktree"], seen["cwd"])
        self.assertEqual(os.path.dirname(seen["worktree"]), self.log_dir)
        self.assertEqual((seen["base"], seen["head"], seen["branch"]), (self.base, [breaking], []))
        self.assertEqual((seen["msp"], seen["run_dir"]), ("shop", os.path.join(self.tmp, "run")))
        self.assertEqual(seen["changed"], ["shop.py"])
        self.assertEqual(seen["files"], [".git", ".gitignore", "node_modules", "shop.py", "tests"])
        self.assertEqual(seen["linked"], ["node_modules"])
        self.assertFalse(os.path.lexists(seen["worktree"]))
        self.assertEqual(len(self.git("worktree", "list", "--porcelain").split("\n\n")), 1)
        self.assertTrue(os.path.isfile(os.path.join(self.repo, "node_modules", "installed.txt")))
        self.assertEqual(sorted(os.listdir(self.log_dir)), ["reach.err", "reach.out"])

        self.assertEqual(self.outcome(keeping), (None, ()))

        self.assertEqual(
            self.outcome(unjudgeable),
            (
                None,
                (
                    "the reach command exited 3, so nothing judged the existing tests the change "
                    "reaches",
                ),
            ),
        )
        held, told = self.outcome(breaking, os.path.join(self.tmp, "absent") + " {worktree}")
        self.assertIsNone(held)
        self.assertEqual(len(told), 1)
        self.assertIn("nothing judged the existing tests the change reaches", told[0])
        self.assertEqual(len(self.git("worktree", "list", "--porcelain").split("\n\n")), 1)

        settings = {"acceptance_command": "accept {file} {test}", "gate_setup": None}
        without = run.gate_inputs(settings, {})
        self.assertEqual(without, GATE_INPUTS_BEFORE_THE_FLAG)
        self.assertEqual(run.gate_inputs({**settings, "reach_command": None}, {}), without)
        self.assertNotEqual(run.gate_inputs({**settings, "reach_command": self.command}, {}), without)


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(
        (ReachStage("a_head_whose_reached_tests_fail_is_held_with_their_output"),)
    )


if __name__ == "__main__":
    unittest.main()
