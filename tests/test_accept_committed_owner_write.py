import json
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import core
import run
import test_every_finding as fixtures
from test_finishes_the_work import Scratch, foreign_paths, msp_of

HELPER_TEST = "tests/test_helper.py"
FEATURE_TEST = "tests/test_feature.py"
HELPER_PROPERTY = {"file": HELPER_TEST, "test": "Helper.works"}
FEATURE_PROPERTY = {"file": FEATURE_TEST, "test": "Feature.works"}


def helper_test(expected):
    return (
        "import unittest\n\nimport helper\n\n\nclass Helper(unittest.TestCase):\n"
        "    def works(self):\n        self.assertEqual(helper.greet(), %r)\n" % expected
    )


FEATURE_TEXT = (
    "import unittest\n\nimport feature\n\n\nclass Feature(unittest.TestCase):\n"
    "    def works(self):\n        self.assertEqual(feature.run(), 'HI')\n"
)
SUPPORT_HELPER = "def greet():\n    return 'hi'\n"
EXTENDED_HELPER = "def greet():\n    return 'hi'\n\n\ndef shout(text):\n    return text.upper()\n"
LOUD_HELPER = "def greet():\n    return 'HELLO'\n"
FAILING_HELPER = "def greet():\n    return 'HEY'\n"
LOUD_EXTENDED_HELPER = "def greet():\n    return 'HELLO'\n\n\ndef shout(text):\n    return text.upper()\n"
SHOUTING_FEATURE = "import helper\n\n\ndef run():\n    return helper.shout('hi')\n"
PLAIN_FEATURE = "def run():\n    return 'HI'\n"
KEEP_SUBJECT = "chore(first): keep changes to files other Lanes own (helper.py)"
SERIAL = ("--concurrency", "1")
PULL_REQUEST_HEADER = {
    "type": "feat",
    "scope": None,
    "subject": "add the calculator",
    "why": ("Callers need it.",),
    "door": None,
    "blast_radius": None,
    "impact": ("Callers can add.",),
}


def steps():
    return [
        fixtures.step("support", ["helper.py", HELPER_TEST], "first", [HELPER_PROPERTY]),
        fixtures.step("feature", ["feature.py", FEATURE_TEST], "first", [FEATURE_PROPERTY]),
    ]


def extending_jobs():
    return {
        "support": [{"writes": {"helper.py": SUPPORT_HELPER, HELPER_TEST: helper_test("hi")}}],
        "feature": [
            {
                "writes": {
                    "feature.py": SHOUTING_FEATURE,
                    FEATURE_TEST: FEATURE_TEXT,
                    "helper.py": EXTENDED_HELPER,
                }
            }
        ],
    }


def repairing_jobs():
    return {
        **extending_jobs(),
        "support": [*extending_jobs()["support"], {"writes": {"helper.py": EXTENDED_HELPER}}],
    }


CONSUMER_TEST = "tests/test_consumer.py"
CONSUMER_STEP = fixtures.step(
    "consumer",
    ["consumer.py", CONSUMER_TEST],
    "second",
    [{"file": CONSUMER_TEST, "test": "Consumer.works"}],
    after=["support", "feature"],
)
CONSUMER_JOBS = {
    "consumer": [
        {
            "writes": {
                "consumer.py": "import helper\n\n\ndef run():\n    return helper.shout('hi') + '!'\n",
                CONSUMER_TEST: "import unittest\n\nimport consumer\n\n\nclass Consumer(unittest.TestCase):\n"
                "    def works(self):\n        self.assertEqual(consumer.run(), 'HI!')\n",
            }
        }
    ]
}


def read_json(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path, value):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(value, handle)


class CommittedOwnerWrite(unittest.TestCase):
    def setUp(self):
        self.scratch = Scratch()

    def tearDown(self):
        self.scratch.close()

    def _exit(self, completed, code):
        self.assertEqual(completed.returncode, code, "mitosis exit code" + fixtures.tail(completed))

    def _state_path(self):
        return os.path.join(self.scratch.run_dir, "state.json")

    def _on_branch(self, path):
        return self.scratch.checked("show", "refs/heads/mitosis/first:%s" % path)

    def a_lane_extending_a_file_its_committed_sibling_owns_finishes(self):
        completed, summary = self.scratch.built(steps(), extending_jobs(), flags=SERIAL)
        self._exit(completed, 0)
        self.assertEqual(msp_of(summary, "first")["state"], "committed")
        self.assertEqual(msp_of(summary, "first")["gate"]["outcome"], "pass")
        self.assertEqual(self._on_branch("helper.py"), EXTENDED_HELPER)
        self.assertEqual(foreign_paths(summary), ["helper.py"])
        log = self.scratch.checked("log", "--format=%s", "refs/heads/mitosis/first")
        self.assertIn(KEEP_SUBJECT, log.splitlines())

    def a_resume_of_a_run_stopped_on_that_write_finishes(self):
        completed, _ = self.scratch.built(steps(), extending_jobs(), flags=SERIAL)
        self._exit(completed, 0)
        state = read_json(self._state_path())
        support_blob = self.scratch.checked(
            "rev-parse", "%s:helper.py" % state["lanes"]["0"]["commit"]
        ).strip()
        pinned = {"helper.py": ["100644", support_blob]}
        recorded = state["msps"]["0"]
        gate = recorded["gate"]
        outcome, reason = run.work_outcome(1)
        properties = [
            {**entry, "outcome": outcome, "reason": reason, "with_work": 1}
            if entry["test"] == "Feature.works"
            else entry
            for entry in gate["properties"]
        ]
        failed_gate = {
            **gate,
            "outcome": run.gate_outcome(properties),
            "blocks": True,
            "counts": {**gate["counts"], "pass": 1, "inconclusive": 1},
            "properties": properties,
        }
        settings = {
            "acceptance_command": self.scratch.stub("accept.py", "unittest", "{file}", "{test}"),
            "gate_setup": None,
        }
        write_json(
            self._state_path(),
            {
                **state,
                "lanes": {**state["lanes"], "1": {**state["lanes"]["1"], "replayed": pinned}},
                "msps": {
                    **state["msps"],
                    "0": {
                        **recorded,
                        "state": run.MSP_GATE_FAILED,
                        "reason": "tests/test_feature.py::Feature.works failed against the finished "
                        "work, so mitosis/first was committed and not pushed",
                        "replayed": pinned,
                        "gate": failed_gate,
                        "gate_inputs": run.gate_inputs(settings, pinned),
                    },
                },
            },
        )
        resumed, summary = self.scratch.built(steps(), extending_jobs(), flags=(*SERIAL, "--resume"))
        self._exit(resumed, 0)
        self.assertEqual(msp_of(summary, "first")["state"], "committed")
        self.assertEqual(msp_of(summary, "first")["gate"]["outcome"], "pass")
        self.assertEqual(len(self.scratch.attempts("support")), 1)
        self.assertEqual(len(self.scratch.attempts("feature")), 1)

    def _gate_settings(self):
        return {
            "acceptance_command": self.scratch.stub("accept.py", "unittest", "{file}", "{test}"),
            "gate_setup": None,
        }

    def _executed(self, stepset, jobs, push=False, resume=False):
        self.scratch.jobs(jobs)
        source = self.scratch.source()
        plan = core.plan([{**entry, "source": source} for entry in stepset], root=self.scratch.repo)
        os.makedirs(self.scratch.run_dir, exist_ok=True)
        with mock.patch.dict(os.environ, self.scratch.env, clear=True):
            return run.execute(
                plan,
                self.scratch.repo,
                "feature",
                self.scratch.run_dir,
                self.scratch.stub("worker.py", "{task}", "{session_id}", "{schema}"),
                self._gate_settings()["acceptance_command"],
                self.scratch.stub("pr.py", "{branch}") if push else None,
                1,
                resume=resume,
                no_push=not push,
                header=PULL_REQUEST_HEADER if push else None,
                render_command=self.scratch.render,
                landing={"type": "feat", "scope": None},
                env=self.scratch.env,
                reask_command=fixtures.REASK_COMMAND,
            )

    def _amended_to_the_owners_copy_verdict(self, state, stale_head, shipped=None):
        pinned = state["lanes"]["1"]["replayed"]
        recorded = state["msps"]["0"]
        shipping = {} if shipped is None else {"ship": {**recorded["ship"], "pushed": shipped}}
        return {
            **state,
            "msps": {
                **state["msps"],
                "0": {
                    **recorded,
                    **shipping,
                    "replayed": pinned,
                    "gate": {**recorded["gate"], "commit": stale_head},
                    "gate_inputs": run.gate_inputs(self._gate_settings(), pinned),
                },
            },
        }

    def _loud_keep_commit(self):
        tree = self.scratch.worktree_of("mitosis/first")
        before = self.scratch.checked("-C", tree, "rev-parse", "HEAD").strip()
        with open(os.path.join(tree, "helper.py"), "w", encoding="utf-8") as handle:
            handle.write(LOUD_EXTENDED_HELPER)
        self.scratch.checked("-C", tree, "commit", "-q", "-a", "--amend", "--no-edit")
        return before, self.scratch.checked("-C", tree, "rev-parse", "HEAD").strip()

    def a_resume_judges_again_a_committed_msp_whose_gate_read_the_owners_copy(self):
        completed, _ = self.scratch.built(steps(), repairing_jobs(), flags=SERIAL)
        self._exit(completed, 0)
        state = read_json(self._state_path())
        _, stale_head = self._loud_keep_commit()
        write_json(self._state_path(), self._amended_to_the_owners_copy_verdict(state, stale_head))
        resumed, summary = self.scratch.built(steps(), repairing_jobs(), flags=(*SERIAL, "--resume"))
        self._exit(resumed, 0)
        self.assertEqual(msp_of(summary, "first")["state"], "committed")
        self.assertEqual(msp_of(summary, "first")["gate"]["outcome"], "pass")
        self.assertEqual(self._on_branch("helper.py"), EXTENDED_HELPER)
        self.assertEqual(read_json(self._state_path())["msps"]["0"]["replayed"], {})
        self.assertEqual(len(self.scratch.attempts("support")), 2)
        self.assertEqual(len(self.scratch.attempts("feature")), 1)

    def _stale_stack(self, state, push=False):
        owner_head, stale_head = self._loud_keep_commit()
        consumer_tree = self.scratch.worktree_of("mitosis/second")
        self.scratch.checked("-C", consumer_tree, "rebase", "-q", "--onto", stale_head, owner_head)
        stale_consumer = self.scratch.checked("-C", consumer_tree, "rev-parse", "HEAD").strip()
        if push:
            self.scratch.checked("push", "-q", "-f", "origin", "mitosis/first", "mitosis/second")
        amended = self._amended_to_the_owners_copy_verdict(
            state, stale_head, shipped=stale_head if push else None
        )
        consumer = amended["msps"]["1"]
        shipping = {"ship": {**consumer["ship"], "pushed": stale_consumer}} if push else {}
        write_json(
            self._state_path(),
            {
                **amended,
                "msps": {
                    **amended["msps"],
                    "1": {
                        **consumer,
                        **shipping,
                        "gate": {**consumer["gate"], "commit": stale_consumer},
                    },
                },
            },
        )
        return stale_consumer

    def a_resume_judges_again_the_msp_stacked_on_one_it_repaired(self):
        stacked = [*steps(), CONSUMER_STEP]
        jobs = {**repairing_jobs(), **CONSUMER_JOBS}
        built = self._executed(stacked, jobs)
        self.assertEqual({entry["state"] for entry in built["msps"].values()}, {"committed"})
        self._stale_stack(read_json(self._state_path()))
        resumed = self._executed(stacked, jobs, resume=True)
        consumer_head = self.scratch.checked("rev-parse", "refs/heads/mitosis/second").strip()
        repaired_owner = self.scratch.checked("rev-parse", "refs/heads/mitosis/first").strip()
        self.assertEqual(resumed["msps"]["1"]["state"], "committed")
        self.assertEqual(resumed["msps"]["1"]["gate"]["outcome"], "pass")
        self.assertEqual(resumed["msps"]["1"]["gate"]["commit"], consumer_head)
        self.assertEqual(
            self.scratch.checked("show", "refs/heads/mitosis/second:helper.py"), EXTENDED_HELPER
        )
        self.assertEqual(
            self.scratch.git("merge-base", "--is-ancestor", repaired_owner, consumer_head).returncode,
            0,
        )
        self.assertEqual(len(self.scratch.attempts("support")), 2)
        self.assertEqual(len(self.scratch.attempts("consumer")), 1)

    def a_resume_repairing_a_shipped_msp_keeps_its_pull_request(self):
        built = self._executed(steps(), repairing_jobs(), push=True)
        self.assertEqual(built["msps"]["0"]["state"], "shipped")
        state = read_json(self._state_path())
        opened = state["msps"]["0"]["ship"]["pull_request"]
        _, stale_head = self._loud_keep_commit()
        self.scratch.checked("push", "-q", "-f", "origin", "mitosis/first")
        write_json(
            self._state_path(),
            self._amended_to_the_owners_copy_verdict(state, stale_head, shipped=stale_head),
        )
        resumed = self._executed(steps(), repairing_jobs(), push=True, resume=True)
        repaired = self.scratch.checked("rev-parse", "refs/heads/mitosis/first").strip()
        self.assertEqual(resumed["msps"]["0"]["state"], "shipped")
        self.assertEqual(resumed["msps"]["0"]["gate"]["outcome"], "pass")
        self.assertEqual(self._on_branch("helper.py"), EXTENDED_HELPER)
        self.assertEqual(resumed["msps"]["0"]["ship"]["pull_request"], opened)
        self.assertEqual(
            self.scratch.checked("ls-remote", "origin", "mitosis/first").split()[0], repaired
        )
        with open(self.scratch.pr_log, encoding="utf-8") as handle:
            self.assertEqual(handle.read().splitlines(), ["mitosis/first"])
        self.assertEqual(len(self.scratch.attempts("support")), 2)

    def a_resume_whose_repair_fails_keeps_the_pull_requests_of_the_shipped_stack(self):
        stacked = [*steps(), CONSUMER_STEP]
        jobs = {
            **repairing_jobs(),
            **CONSUMER_JOBS,
            "support": [*extending_jobs()["support"], {"writes": {"helper.py": FAILING_HELPER}}],
        }
        built = self._executed(stacked, jobs, push=True)
        self.assertEqual({entry["state"] for entry in built["msps"].values()}, {"shipped"})
        opened = [built["msps"][msp]["ship"]["pull_request"] for msp in ("0", "1")]
        stale_consumer = self._stale_stack(read_json(self._state_path()), push=True)
        for _ in range(2):
            resumed = self._executed(stacked, jobs, push=True, resume=True)
            self.assertEqual(resumed["msps"]["0"]["state"], "gate-failed")
            self.assertEqual(resumed["msps"]["1"]["state"], "blocked")
            self.assertEqual(
                [resumed["msps"][msp]["ship"]["pull_request"] for msp in ("0", "1")], opened
            )
            self.assertEqual(resumed["msps"]["1"]["ship"]["pushed"], stale_consumer)
            recorded = read_json(self._state_path())["msps"]
            self.assertEqual([recorded[msp]["ship"]["pull_request"] for msp in ("0", "1")], opened)
        with open(self.scratch.pr_log, encoding="utf-8") as handle:
            self.assertEqual(handle.read().splitlines(), ["mitosis/first", "mitosis/second"])
        self.assertEqual(
            self.scratch.checked("ls-remote", "origin", "mitosis/second").split()[0], stale_consumer
        )

    def a_kept_write_that_breaks_the_owners_test_is_repaired_before_it_ships(self):
        completed, summary = self.scratch.built(
            steps(),
            {
                "support": [{"writes": {"helper.py": SUPPORT_HELPER, HELPER_TEST: helper_test("hi")}}],
                "feature": [
                    {
                        "writes": {
                            "feature.py": PLAIN_FEATURE,
                            FEATURE_TEST: FEATURE_TEXT,
                            "helper.py": LOUD_HELPER,
                        }
                    }
                ],
            },
            flags=SERIAL,
        )
        self._exit(completed, 0)
        self.assertEqual(msp_of(summary, "first")["state"], "committed")
        self.assertEqual(msp_of(summary, "first")["gate"]["outcome"], "pass")
        self.assertEqual(self._on_branch("helper.py"), SUPPORT_HELPER)
        self.assertEqual(len(self.scratch.attempts("support")), 2)
        self.assertEqual(foreign_paths(summary), ["helper.py"])

    def a_kept_write_to_the_owners_unlocked_test_is_judged_as_the_branch_holds_it_and_named(self):
        completed, summary = self.scratch.built(
            steps(),
            {
                "support": [{"writes": {"helper.py": SUPPORT_HELPER, HELPER_TEST: helper_test("hi")}}],
                "feature": [
                    {
                        "writes": {
                            "feature.py": SHOUTING_FEATURE,
                            FEATURE_TEST: FEATURE_TEXT,
                            "helper.py": LOUD_EXTENDED_HELPER,
                            HELPER_TEST: helper_test("HELLO"),
                        }
                    }
                ],
            },
            flags=SERIAL,
        )
        self._exit(completed, 0)
        self.assertEqual(msp_of(summary, "first")["state"], "committed")
        self.assertEqual(msp_of(summary, "first")["gate"]["outcome"], "pass")
        self.assertEqual(self._on_branch(HELPER_TEST), helper_test("HELLO"))
        self.assertEqual(len(self.scratch.attempts("support")), 1)
        self.assertEqual(foreign_paths(summary), ["helper.py", HELPER_TEST])


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(
        CommittedOwnerWrite(name)
        for name in sorted(vars(CommittedOwnerWrite))
        if not name.startswith("_") and callable(getattr(CommittedOwnerWrite, name))
    )


if __name__ == "__main__":
    unittest.main()
