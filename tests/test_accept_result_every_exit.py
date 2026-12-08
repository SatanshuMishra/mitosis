import json
import os
import subprocess
import sys
import unittest
import unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

from test_metrics_run import (
    briefed,
    events_of,
    invoke,
    isolated,
    items_document,
    named,
    only,
    scratch,
    summary_of,
    write,
)

UNEXPECTED = "an unexpected error stopped mitosis before it finished"

PROCESS_LIMIT = 60


def one_step(root):
    write(root, "items.json", items_document(root, [briefed("alpha")]))


class ResultLineCase(unittest.TestCase):
    def result_line(self, out, code, meaning):
        import handoff

        self.assertTrue(out.strip(), "stdout is empty")
        value = json.loads(out.splitlines()[-1])
        self.assertEqual(handoff.errors("h8-mitosis-result", value), ())
        self.assertIsNone(value["plan_id"])
        self.assertEqual(value["lanes"], [])
        self.assertEqual(value["msps"], [])
        self.assertEqual(value["findings"], [])
        self.assertEqual(value["coupling"], {"parallel": []})
        self.assertIsNone(value["referee"])
        self.assertEqual(value["sandbox"], "off")
        self.assertEqual((value["exit"], value["meaning"]), (code, meaning))
        self.assertEqual(len(value["attention"]), 1, value["attention"])
        return value["attention"][0]

    def recorded_end(self, store, code, meaning):
        ended = only(named(events_of(store), "run.end"))
        summary = summary_of(store)
        self.assertEqual((ended["exit"], ended["meaning"]), (code, meaning))
        self.assertEqual((summary["exit"], summary["meaning"]), (code, meaning))


class EveryExit(ResultLineCase):
    def a_flag_error_prints_the_result_line(self):
        import mitosis

        with isolated(), scratch() as (root, elsewhere):
            one_step(root)
            code, out, err = invoke(root, ["--items", "items.json", "--plan-only", "--structure-samples", "0"])
        self.assertEqual(code, 2, out + err)
        reason = self.result_line(out, 2, mitosis.EXIT_MEANING[2])
        self.assertEqual(reason, "--structure-samples must be at least 1")
        self.assertEqual(err.splitlines()[-1], "mitosis: error: --structure-samples must be at least 1")

    def a_refusal_prints_the_result_line(self):
        with isolated(), scratch() as (root, elsewhere):
            code, out, err = invoke(root, ["--items", "missing.json", "--plan-only"])
        self.assertEqual(code, 3, out + err)
        reason = self.result_line(out, 3, "refused to start")
        self.assertIn("missing.json", reason)
        self.assertIn("is not readable", reason)
        self.assertIn("mitosis: " + reason, err)
        self.assertEqual(err.splitlines()[-1], "exit 3: refused to start")

    def an_unknown_proven_head_prints_the_result_line(self):
        import mitosis

        with isolated() as (home, store), scratch() as (root, elsewhere):
            one_step(root)
            code, out, err = invoke(
                root,
                [
                    "--items",
                    "items.json",
                    "--run-dir",
                    os.path.join(elsewhere, "run"),
                    "--plan-only",
                    "--proven-head",
                    "nosuch=abcdef1",
                ],
            )
            self.assertEqual(code, 2, out + err)
            self.recorded_end(store, 2, mitosis.EXIT_MEANING[2])
        reason = self.result_line(out, 2, mitosis.EXIT_MEANING[2])
        self.assertIn("nosuch", reason)
        self.assertIn("mitosis: " + reason, err)

    def a_failed_handoff_prints_the_result_line(self):
        import mitosis

        with isolated(), scratch() as (root, elsewhere):
            one_step(root)
            with unittest.mock.patch.object(mitosis, "summary", return_value={}):
                code, out, err = invoke(
                    root, ["--items", "items.json", "--run-dir", os.path.join(elsewhere, "run"), "--plan-only"]
                )
        self.assertEqual(code, 15, out + err)
        reason = self.result_line(out, 15, mitosis.EXIT_MEANING[15])
        self.assertIn("h8-mitosis-result", reason)
        self.assertIn("mitosis: " + reason, err)

    def an_unexpected_error_prints_the_result_line(self):
        import mitosis

        with isolated() as (home, store), scratch() as (root, elsewhere):
            one_step(root)
            with unittest.mock.patch.object(mitosis, "run_stages", side_effect=RuntimeError("boom")):
                try:
                    code, out, err = invoke(
                        root, ["--items", "items.json", "--run-dir", os.path.join(elsewhere, "run"), "--plan-only"]
                    )
                except Exception as error:
                    self.fail("main raised %s: %s" % (type(error).__name__, error))
            self.assertEqual(code, 1, out + err)
            self.recorded_end(store, 1, UNEXPECTED)
        self.assertEqual(self.result_line(out, 1, UNEXPECTED), "RuntimeError: boom")
        self.assertIn("Traceback", err)
        self.assertIn("exit 1: " + UNEXPECTED, err.splitlines())

    def an_unusable_relock_prints_the_result_line(self):
        import mitosis

        with isolated(), scratch() as (root, elsewhere):
            write(root, "items.json", "[]")
            code, out, err = invoke(
                root,
                ["--items", "items.json", "--relock", "tests/x.py", "--run-dir", os.path.join(elsewhere, "empty")],
            )
        self.assertEqual(code, 2, out + err)
        reason = self.result_line(out, 2, mitosis.RELOCK_UNUSABLE)
        self.assertIn("holds no built run", reason)
        self.assertIn("mitosis: " + reason, err)


class RealProcess(ResultLineCase):
    def started(self, root, *argv):
        return subprocess.run(
            [sys.executable, os.path.join(ROOT, "mitosis.py"), *argv],
            cwd=root,
            env=dict(os.environ),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=PROCESS_LIMIT,
        )

    def a_refusal_from_the_command_prints_the_result_line(self):
        with isolated(), scratch() as (root, elsewhere):
            completed = self.started(root, "--items", "missing.json", "--plan-only")
        self.assertEqual(completed.returncode, 3, completed.stdout + completed.stderr)
        reason = self.result_line(completed.stdout, 3, "refused to start")
        self.assertIn("missing.json", reason)
        self.assertEqual(completed.stderr.splitlines()[-1], "exit 3: refused to start")

    def a_flag_error_from_the_command_prints_the_result_line(self):
        with isolated(), scratch() as (root, elsewhere):
            one_step(root)
            completed = self.started(root, "--items", "items.json", "--plan-only", "--structure-samples", "0")
        self.assertEqual(completed.returncode, 2, completed.stdout + completed.stderr)
        reason = self.result_line(completed.stdout, 2, "the flags did not parse")
        self.assertEqual(reason, "--structure-samples must be at least 1")
        self.assertEqual(
            completed.stderr.splitlines()[-1], "mitosis: error: --structure-samples must be at least 1"
        )


def load_tests(loader, standard, pattern):
    suite = unittest.TestSuite()
    for case, names in (
        (
            EveryExit,
            (
                "a_flag_error_prints_the_result_line",
                "a_refusal_prints_the_result_line",
                "an_unknown_proven_head_prints_the_result_line",
                "a_failed_handoff_prints_the_result_line",
                "an_unexpected_error_prints_the_result_line",
                "an_unusable_relock_prints_the_result_line",
            ),
        ),
        (
            RealProcess,
            (
                "a_refusal_from_the_command_prints_the_result_line",
                "a_flag_error_from_the_command_prints_the_result_line",
            ),
        ),
    ):
        suite.addTests(case(name) for name in names)
    return suite


if __name__ == "__main__":
    unittest.main()
