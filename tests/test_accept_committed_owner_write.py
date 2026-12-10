import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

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
LOUD_EXTENDED_HELPER = "def greet():\n    return 'HELLO'\n\n\ndef shout(text):\n    return text.upper()\n"
SHOUTING_FEATURE = "import helper\n\n\ndef run():\n    return helper.shout('hi')\n"
PLAIN_FEATURE = "def run():\n    return 'HI'\n"
KEEP_SUBJECT = "chore(first): keep changes to files other Lanes own (helper.py)"
SERIAL = ("--concurrency", "1")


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

    def a_resume_judges_again_a_committed_msp_whose_gate_read_the_owners_copy(self):
        jobs = {
            **extending_jobs(),
            "support": [
                *extending_jobs()["support"],
                {"writes": {"helper.py": EXTENDED_HELPER}},
            ],
        }
        completed, _ = self.scratch.built(steps(), jobs, flags=SERIAL)
        self._exit(completed, 0)
        state = read_json(self._state_path())
        tree = self.scratch.worktree_of("mitosis/first")
        with open(os.path.join(tree, "helper.py"), "w", encoding="utf-8") as handle:
            handle.write(LOUD_EXTENDED_HELPER)
        self.scratch.checked("-C", tree, "commit", "-q", "-a", "--amend", "--no-edit")
        stale_head = self.scratch.checked("-C", tree, "rev-parse", "HEAD").strip()
        pinned = state["lanes"]["1"]["replayed"]
        recorded = state["msps"]["0"]
        settings = {
            "acceptance_command": self.scratch.stub("accept.py", "unittest", "{file}", "{test}"),
            "gate_setup": None,
        }
        write_json(
            self._state_path(),
            {
                **state,
                "msps": {
                    **state["msps"],
                    "0": {
                        **recorded,
                        "replayed": pinned,
                        "gate": {**recorded["gate"], "commit": stale_head},
                        "gate_inputs": run.gate_inputs(settings, pinned),
                    },
                },
            },
        )
        resumed, summary = self.scratch.built(steps(), jobs, flags=(*SERIAL, "--resume"))
        self._exit(resumed, 0)
        self.assertEqual(msp_of(summary, "first")["state"], "committed")
        self.assertEqual(msp_of(summary, "first")["gate"]["outcome"], "pass")
        self.assertEqual(self._on_branch("helper.py"), EXTENDED_HELPER)
        self.assertEqual(read_json(self._state_path())["msps"]["0"]["replayed"], {})
        self.assertEqual(len(self.scratch.attempts("support")), 2)
        self.assertEqual(len(self.scratch.attempts("feature")), 1)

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
