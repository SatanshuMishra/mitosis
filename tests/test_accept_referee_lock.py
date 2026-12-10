import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import test_accept_execution as accept
from test_accept_execution import tail

SUMMARY = "tests/snapshots/summary.txt"
REPORT = "tests/test_report.py"
MATCHES = {"file": REPORT, "test": "Report.matches"}
SPEC_ITEM = {
    "name": "order",
    "task": "Order the summary.",
    "files": ["ledger.py", SUMMARY],
    "spec_ref": ["1.1"],
    "acceptance": [],
}
ASK_ITEM = {
    "name": "order",
    "task": "Order the summary.",
    "files": ["ledger.py", SUMMARY],
    "acceptance": "the summary lists the largest total first",
    "tests": [],
}
APP = 'def summary():\n    return "%s"\n'
BASE_APP = APP % "b\\na\\n"
BUILT_APP = APP % "a\\nb\\n"
REPORT_TEXT = (
    "import os\nimport unittest\n\nimport app\n\n\n"
    "class Report(unittest.TestCase):\n"
    "    def matches(self):\n"
    "        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'snapshots', 'summary.txt')\n"
    "        with open(path, encoding='utf-8', newline='') as handle:\n"
    "            self.assertEqual(app.summary(), handle.read())\n"
)
SEEDED = {"app.py": BASE_APP, SUMMARY: "b\na\n", REPORT: REPORT_TEXT}

STRUCTURE = r'''
import json
import os
import sys

here = os.path.dirname(os.path.abspath(__file__))
sys.stdin.read()
with open(os.path.join(here, "reply.json"), encoding="utf-8") as handle:
    reply = json.load(handle)
print(json.dumps({"type": "result", "session_id": sys.argv[1], "result": "done", "structured_output": {"reply": reply}}))
'''

DECOMPOSE = r'''
import json
import os
import sys

here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, "reply.json"), encoding="utf-8") as handle:
    reply = json.load(handle)
print(json.dumps({"type": "result", "session_id": sys.argv[-2], "result": "done", "structured_output": reply}))
'''

FAIL = r'''
import sys

sys.exit(1)
'''

DISPATCH = r'''
import json
import os
import sys

here = os.path.dirname(os.path.abspath(__file__))
brief, session = sys.argv[1], sys.argv[2]
with open(os.path.join(here, "jobs.json"), encoding="utf-8") as handle:
    jobs = json.load(handle)
writes = jobs["lock"] if brief.startswith("Lane check-author") else jobs["lane"]
for path, content in sorted(writes.items()):
    if os.path.dirname(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(content)
print(json.dumps({"type": "result", "session_id": session, "result": "done", "structured_output": {"status": "ok", "files_changed": sorted(writes), "notes": "done"}}))
'''

UNITTEST = r'''
import os
import subprocess
import sys

worktree, test = sys.argv[1], sys.argv[2]
env = dict(os.environ, PYTHONPATH=worktree, PYTHONDONTWRITEBYTECODE="1")
completed = subprocess.run(
    [sys.executable, "-m", "unittest", "tests.test_report." + test],
    cwd=worktree,
    env=env,
    stdin=subprocess.DEVNULL,
    timeout=120,
)
sys.exit(completed.returncode)
'''


def plan_of(case, completed, scratch):
    return case.loaded(os.path.join(scratch.run_dir, "plan.json"), completed)


def by_name(plan, name):
    return next(item for item in plan["items"] if item["name"] == name)


def order_step(files, acceptance=(), after=()):
    base = {**accept.S("order", files, msp="summary"), "acceptance": list(acceptance)}
    return {**base, "after": list(after)} if after else base


def summary_author():
    return accept.check_author("check-author-summary", [REPORT, SUMMARY], "summary")


class RefereeCase(accept.Case):
    def plan_only(self, *flags):
        return self.scratch.mitosis(
            *flags,
            "--plan-only",
            "--no-trajectories",
            "--feature-branch",
            "feature",
            "--run-dir",
            self.scratch.run_dir,
        )

    def stub(self, name, text):
        accept.put(os.path.join(self.scratch.stubs, name), text)

    def reply(self, value):
        accept.put_json(os.path.join(self.scratch.stubs, "reply.json"), value)

    def full_run(self, steps, lock, lane, *flags):
        self.stub("dispatch.py", DISPATCH)
        self.stub("unittest_accept.py", UNITTEST)
        accept.put_json(os.path.join(self.scratch.stubs, "jobs.json"), {"lock": lock, "lane": lane})
        items = self.scratch.items(steps)
        return items, self.scratch.mitosis(*self.run_flags(items), *flags)

    def run_flags(self, items):
        return (
            "--items",
            items,
            "--run-dir",
            self.scratch.run_dir,
            "--feature-branch",
            "feature",
            "--no-trajectories",
            "--dispatch-command",
            self.scratch.stub("dispatch.py", "{task}", "{session_id}", "{schema}"),
            "--reask-command",
            self.scratch.stub("fail.py", "{prompt}", "{session_id}", "{schema}"),
            "--acceptance-command",
            self.scratch.stub("unittest_accept.py", "{worktree}", "{test}"),
            "--no-push",
        )

    def make_scratch(self):
        return self.scratch_seeded(self.seeded())

    def scratch_seeded(self, seeded):
        scratch = accept.Scratch(seeded)
        accept.put(os.path.join(scratch.stubs, "fail.py"), FAIL)
        return scratch

    def reseeded(self, seeded):
        self.scratch = self.scratch_seeded(seeded)
        self.addCleanup(self.scratch.close)

    def seeded(self):
        return None

    def git_text(self, *args):
        completed = self.scratch.git(*args)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        return completed.stdout

    def only_msp(self, completed):
        msps = accept.summary_of(completed).get("msps") or []
        self.assertEqual(len(msps), 1, tail(completed))
        return msps[0]


class EveryInput(RefereeCase):
    def an_items_check_author_snapshot_plans_a_lock_stage(self):
        items = self.scratch.items(
            [summary_author(), order_step(["ledger.py"], [MATCHES], ["check-author-summary"])]
        )
        completed = self.plan_only("--items", items)
        self.exits(completed, 0)
        plan = plan_of(self, completed, self.scratch)
        self.assertEqual(len(plan["check_authors"]), 1)
        self.assertEqual(plan["check_authors"][0]["label"], "summary")
        self.assertEqual(plan["check_authors"][0]["slice"], [SUMMARY])
        self.assertEqual(by_name(plan, "order")["files"], ["ledger.py", REPORT])
        self.assertIn(SUMMARY, plan["locked"])
        self.assertEqual(
            [line for line in completed.stderr.splitlines() if SUMMARY in line and "is dropped" in line], []
        )

    def an_items_step_baseline_plans_a_lock_stage(self):
        items = self.scratch.items([order_step(["ledger.py", "tests/a11y_baseline.json"])])
        completed = self.plan_only("--items", items)
        self.exits(completed, 0)
        plan = plan_of(self, completed, self.scratch)
        self.assertEqual(len(plan["check_authors"]), 1)
        self.assertEqual(plan["check_authors"][0]["label"], "summary")
        self.assertEqual(plan["check_authors"][0]["slice"], ["tests/a11y_baseline.json"])
        self.assertEqual(by_name(plan, "order")["files"], ["ledger.py"])

    def a_spec_step_snapshot_plans_a_lock_stage(self):
        accept.put(os.path.join(self.scratch.repo, "spec.md"), accept.SPEC_DOCUMENT)
        self.stub("structure.py", STRUCTURE)
        self.reply({"items": [SPEC_ITEM], "assumptions": [], "constraints": []})
        completed = self.plan_only(
            "--spec",
            "spec.md",
            "--decompose-command",
            self.scratch.stub("structure.py", "{session_id}", "{schema}"),
            "--reask-command",
            self.scratch.stub("fail.py", "{prompt}", "{session_id}", "{schema}"),
        )
        self.exits(completed, 0)
        plan = plan_of(self, completed, self.scratch)
        self.assertEqual([entry["slice"] for entry in plan["check_authors"]], [[SUMMARY]])
        self.assertNotIn(SUMMARY, by_name(plan, "order")["files"])

    def an_ask_step_snapshot_plans_a_lock_stage(self):
        asks = accept.put(self.scratch.path("asks.txt"), "order the summary by total\n")
        self.stub("decompose.py", DECOMPOSE)
        self.reply({"items": [ASK_ITEM]})
        completed = self.plan_only(
            "--asks",
            asks,
            "--decompose-command",
            self.scratch.stub("decompose.py", "{session_id}", "{schema}"),
            "--reask-command",
            self.scratch.stub("fail.py", "{prompt}", "{session_id}", "{schema}"),
            "--tier-model",
            "top=test-top",
        )
        self.exits(completed, 0)
        plan = plan_of(self, completed, self.scratch)
        self.assertEqual([entry["slice"] for entry in plan["check_authors"]], [[SUMMARY]])
        self.assertNotIn(SUMMARY, by_name(plan, "order")["files"])


class LockStage(RefereeCase):
    def seeded(self):
        return SEEDED

    def a_locked_snapshot_is_the_first_commit_and_the_gate_passes(self):
        _, completed = self.full_run(
            [order_step(["app.py", SUMMARY], [MATCHES])],
            {SUMMARY: "a\nb\n"},
            {"app.py": BUILT_APP},
        )
        self.exits(completed, 0)
        msp = self.only_msp(completed)
        self.assertEqual(msp["gate"]["outcome"], "pass", tail(completed))
        self.assertEqual(msp["lock"]["state"], "ok", tail(completed))
        self.assertIn(SUMMARY, msp["lock"]["reason"])
        self.assertNotIn("each locked test passes with its probe", msp["lock"]["reason"])
        self.assertNotIn("are already on the feature branch", msp["lock"]["reason"])
        first = self.git_text("rev-list", "--reverse", "feature..mitosis/summary").split()[0]
        self.assertEqual(
            self.git_text("log", "-1", "--format=%s", first).strip(), "test: lock the acceptance checks"
        )
        self.assertEqual(self.git_text("show", "%s:%s" % (first, SUMMARY)), "a\nb\n")
        self.assertEqual(self.git_text("show", "mitosis/summary:%s" % SUMMARY), "a\nb\n")

    def a_worker_write_to_the_locked_snapshot_is_restored_and_held_back(self):
        _, completed = self.full_run(
            [order_step(["app.py", SUMMARY], [MATCHES])],
            {SUMMARY: "a\nb\n"},
            {"app.py": BUILT_APP, SUMMARY: "x\n"},
        )
        self.exits(completed, 9)
        msp = self.only_msp(completed)
        self.assertEqual(msp["state"], "referee-reverted", tail(completed))
        self.assertIn(SUMMARY, msp["reconcile"]["referee"])
        self.assertEqual(self.git_text("show", "mitosis/summary:%s" % SUMMARY), "a\nb\n")

    def a_referee_path_the_check_author_leaves_unwritten_refuses_the_lock(self):
        self.reseeded({"app.py": BASE_APP})
        _, completed = self.full_run(
            [order_step(["app.py", "tests/perf_baseline.json"])],
            {},
            {"app.py": BUILT_APP},
        )
        self.exits(completed, 21)
        msp = self.only_msp(completed)
        self.assertEqual(msp["lock"]["state"], "failed", tail(completed))
        self.assertIn("left tests/perf_baseline.json unwritten", msp["lock"]["reason"])
        commits = self.scratch.git("rev-list", "feature..mitosis/summary")
        held = [
            commit
            for commit in commits.stdout.split()
            if self.scratch.git("cat-file", "-e", "%s:tests/perf_baseline.json" % commit).returncode == 0
        ]
        self.assertEqual(held, [])


class Relock(RefereeCase):
    def seeded(self):
        return SEEDED

    def a_folded_run_relocks_its_repaired_snapshot(self):
        items, built = self.full_run(
            [summary_author(), order_step(["app.py"], [MATCHES], ["check-author-summary"])],
            {SUMMARY: "a\nb\n"},
            {"app.py": BUILT_APP, REPORT: REPORT_TEXT},
        )
        self.exits(built, 0)
        tree = os.path.join(self.scratch.run_dir, "trees", "summary")
        accept.put(os.path.join(tree, "app.py"), APP % "a\\nb\\nc\\n")
        accept.put(os.path.join(tree, SUMMARY), "a\nb\nc\n")
        self.git_in(tree, "add", "-A")
        self.git_in(tree, "commit", "-q", "-m", "fix: repair the summary snapshot")
        relocked = self.scratch.mitosis(
            *self.run_flags(items), "--relock", "summary", "--repairable", SUMMARY
        )
        self.exits(relocked, 0)
        self.assertEqual(
            json.loads(relocked.stdout.splitlines()[-1]), {"relocked": [SUMMARY], "refused": None}
        )

    def git_in(self, tree, *args):
        completed = self.scratch.git("-C", tree, *args)
        self.assertEqual(completed.returncode, 0, completed.stderr)


def load_tests(loader, standard, pattern):
    suite = unittest.TestSuite()
    for case, names in (
        (
            EveryInput,
            (
                "an_items_check_author_snapshot_plans_a_lock_stage",
                "an_items_step_baseline_plans_a_lock_stage",
                "a_spec_step_snapshot_plans_a_lock_stage",
                "an_ask_step_snapshot_plans_a_lock_stage",
            ),
        ),
        (
            LockStage,
            (
                "a_locked_snapshot_is_the_first_commit_and_the_gate_passes",
                "a_worker_write_to_the_locked_snapshot_is_restored_and_held_back",
                "a_referee_path_the_check_author_leaves_unwritten_refuses_the_lock",
            ),
        ),
        (Relock, ("a_folded_run_relocks_its_repaired_snapshot",)),
    ):
        suite.addTests(case(name) for name in names)
    return suite


if __name__ == "__main__":
    unittest.main()
