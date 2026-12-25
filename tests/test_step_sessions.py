import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import step_scratch as steps
import test_every_finding as fixtures


class StepSessions(unittest.TestCase):
    def setUp(self):
        self.scratch = steps.StepScratch()
        self.addCleanup(self.scratch.close)

    def _run(self, names, jobs, code, *flags):
        completed, summary = self.scratch.run(steps.chained(*names), jobs, *flags)
        self.assertEqual(completed.returncode, code, fixtures.tail(completed))
        return summary

    def test_a_step_failing_twice_leaves_the_earlier_steps_commit_and_starts_no_later_step(self):
        self._run(
            ("one", "two", "three"),
            {"one": [steps.built("one")], "two": [steps.wrong("two", "one")], "three": [steps.built("three")]},
            10,
        )
        self.assertEqual(self.scratch.subjects(), ["chore: one"])
        self.assertEqual(self.scratch.walked(), [("fresh", "one"), ("continued", "two"), ("continued", "two")])
        turns = self.scratch.turns()
        self.assertEqual(len({turn["session"] for turn in turns}), 1)
        self.assertIn("tests/test_two.py::T.works", turns[2]["prompt"])
        self.assertIn("has no attribute 'two'", turns[2]["prompt"])
        rows = self.scratch.state()["lanes"]["0"]["steps"]
        self.assertEqual(
            [(row["name"], row["state"], row["commit"], row["session_id"]) for row in rows],
            [
                ("one", "committed", self.scratch.commit_of("chore: one"), turns[0]["session"]),
                ("two", "failed", None, turns[0]["session"]),
            ],
        )
        self.assertIn("tests/test_two.py::T.works", rows[1]["reason"])

    def test_every_step_lands_its_own_commit_from_one_session(self):
        summary = self._run(
            ("one", "two"), {"one": [steps.built("one")], "two": [steps.built("two", "one")]}, 0
        )
        self.assertEqual(self.scratch.subjects(), ["chore: one", "chore: two"])
        self.assertEqual(self.scratch.walked(), [("fresh", "one"), ("continued", "two")])
        self.assertEqual(len({turn["session"] for turn in self.scratch.turns()}), 1)
        self.assertEqual(summary["msps"][0]["state"], "committed")

    def _second_step_in_a_new_session(self, first, second):
        self._run(("one", "two"), {"one": [first], "two": second}, 0)
        turns = self.scratch.turns()
        self.assertEqual((turns[0]["kind"], turns[-1]["kind"]), ("fresh", "fresh"))
        self.assertNotEqual(turns[0]["session"], turns[-1]["session"])
        self.assertIn("chore: one", turns[-1]["subjects"])
        self.assertNotIn("build one", turns[-1]["prompt"])
        self.assertEqual(self.scratch.subjects(), ["chore: one", "chore: two"])
        return turns

    def test_a_summarised_session_gives_the_next_step_a_new_one_holding_the_earlier_commit(self):
        turns = self._second_step_in_a_new_session(
            steps.built("one", summarised=True), [steps.built("two", "one")]
        )
        self.assertEqual(len(turns), 2)

    def test_a_prompt_over_half_the_context_window_gives_the_next_step_a_new_session(self):
        turns = self._second_step_in_a_new_session(
            steps.built("one", prompt_tokens=100001), [steps.built("two", "one")]
        )
        self.assertEqual(len(turns), 2)

    def test_a_prompt_of_half_the_context_window_keeps_the_session(self):
        self._run(
            ("one", "two"),
            {"one": [steps.built("one", prompt_tokens=100000)], "two": [steps.built("two", "one")]},
            0,
        )
        self.assertEqual(self.scratch.walked(), [("fresh", "one"), ("continued", "two")])

    def test_a_session_that_cannot_be_resumed_gives_its_step_a_new_one(self):
        self._second_step_in_a_new_session(
            steps.built("one"), [steps.built("two", "one", lost=True)]
        )

    def test_a_step_that_failed_once_lands_from_its_second_attempt(self):
        self._run(
            ("one", "two"),
            {"one": [steps.wrong("one"), steps.built("one")], "two": [steps.built("two", "one")]},
            0,
        )
        self.assertEqual(self.scratch.walked(), [("fresh", "one"), ("continued", "one"), ("continued", "two")])
        self.assertEqual(self.scratch.subjects(), ["chore: one", "chore: two"])

    def test_a_resume_continues_at_the_first_uncommitted_step(self):
        jobs = {"one": [steps.built("one")], "two": [steps.wrong("two", "one")]}
        self._run(("one", "two"), jobs, 10)
        jobs = {**jobs, "two": [steps.wrong("two", "one"), steps.wrong("two", "one"), steps.built("two", "one")]}
        self._run(("one", "two"), jobs, 0, "--resume")
        self.assertEqual([step for _, step in self.scratch.walked()], ["one", "two", "two", "two"])
        self.assertEqual(self.scratch.subjects(), ["chore: one", "chore: two"])
        self.assertIn("chore: one", self.scratch.turns()[-1]["subjects"])

    def test_a_usage_limit_mid_lane_parks_it_and_a_resume_continues_the_same_session(self):
        jobs = {"one": [steps.built("one")], "two": [{"limit": True}, steps.built("two", "one")]}
        summary = self._run(("one", "two"), jobs, 13)
        self.assertEqual(summary["msps"][0]["state"], "parked")
        rows = self.scratch.state()["lanes"]["0"]["steps"]
        self.assertEqual([row["state"] for row in rows], ["committed", "parked-limit"])
        self._run(("one", "two"), jobs, 0, "--resume")
        self.assertEqual(
            self.scratch.walked(), [("fresh", "one"), ("continued", "two"), ("continued", "two")]
        )
        self.assertEqual(self.scratch.subjects(), ["chore: one", "chore: two"])

    def test_a_step_with_no_acceptance_test_commits_on_an_ok_reply(self):
        first, second = steps.chained("one", "two")
        completed, _ = self.scratch.run(
            [{**first, "acceptance": []}, second],
            {"one": [steps.built("one")], "two": [steps.wrong("two", "one")]},
        )
        self.assertEqual(completed.returncode, 10, fixtures.tail(completed))
        self.assertEqual(self.scratch.subjects(), ["chore: one"])
        self.assertEqual(self.scratch.judged(), ["tests/test_two.py"] * 2)

    def test_a_check_whose_file_a_later_step_writes_waits_for_the_gate(self):
        first, second = steps.chained("one", "two")
        borrowed = {**first, "acceptance": [*first["acceptance"], *second["acceptance"]]}
        completed, _ = self.scratch.run(
            [borrowed, second], {"one": [steps.built("one")], "two": [steps.built("two", "one")]}
        )
        self.assertEqual(completed.returncode, 0, fixtures.tail(completed))
        self.assertEqual(self.scratch.walked(), [("fresh", "one"), ("continued", "two")])

    def test_a_lane_of_one_step_is_judged_by_the_gate_alone(self):
        self._run(("one",), {"one": [steps.built("one")]}, 0)
        self.assertEqual(self.scratch.judged(), ["tests/test_one.py"])
        with open(os.path.join(self.scratch.run_dir, "plan.json"), encoding="utf-8") as handle:
            self.assertEqual(self.scratch.turns()[0]["prompt"], json.load(handle)["briefs"][0]["text"])

    def test_a_file_one_step_changed_outside_the_write_set_stays_out_of_every_check_and_on_the_branch(self):
        self.scratch = steps.StepScratch({"helper.py": "value = 1\n"})
        self.addCleanup(self.scratch.close)
        first = steps.built("one")
        first = {**first, "writes": {**first["writes"], "helper.py": "value = 2\n"}}
        second = steps.built("two", "one")
        reading = steps.own_test("two") + "        import helper\n        self.assertEqual(helper.value, 1)\n"
        second = {**second, "writes": {**second["writes"], steps.test_file("two"): reading}}
        summary = self._run(("one", "two"), {"one": [first], "two": [second]}, 0)
        self.assertEqual(self.scratch.walked(), [("fresh", "one"), ("continued", "two")])
        self.assertEqual(summary["msps"][0]["reconcile"]["undeclared"], ["helper.py"])
        self.assertEqual(self.scratch.checked("show", "mitosis/part:helper.py"), "value = 2\n")
        self.assertIn("helper.py", self.scratch.state()["lanes"]["0"]["replayed"])


class JointStepSessions(unittest.TestCase):
    def test_steps_of_two_lanes_adding_to_one_test_file_each_land_their_tests_once(self):
        shared = "tests/test_all.py"
        head = "import unittest\n\nimport a\nimport b\n"
        scratch = steps.StepScratch(
            {shared: head, "a.py": "", "b.py": ""}
        )
        self.addCleanup(scratch.close)

        def case(module, name):
            return "\n\nclass %s(unittest.TestCase):\n    def works(self):\n        self.assertEqual(%s.%s(), 2)\n" % (
                name.capitalize(), module, name,
            )

        def item(name, module, after=()):
            return fixtures.step(
                name, [module + ".py", shared], "part", [{"file": shared, "test": name.capitalize() + ".works"}], after
            )

        completed, summary = scratch.run(
            [item("one", "a"), item("two", "a", ["one"]), item("three", "b")],
            {
                "one": [{"writes": {"a.py": steps.source("one"), shared: head + case("a", "one")}}],
                "two": [
                    {"writes": {"a.py": steps.source("one", "two"), shared: head + case("a", "one") + case("a", "two")}}
                ],
                "three": [{"writes": {"b.py": steps.source("three"), shared: head + case("b", "three")}}],
            },
        )
        self.assertEqual(completed.returncode, 0, fixtures.tail(completed))
        self.assertEqual([lane["steps"] for lane in summary["lanes"]], [["one", "two"], ["three"]])
        landed = scratch.checked("show", "mitosis/part:" + shared)
        for name in ("One", "Two", "Three"):
            self.assertEqual(landed.count("class %s(" % name), 1, landed)
        self.assertEqual(sorted(scratch.subjects()), ["chore: one", "chore: three", "chore: two"])


if __name__ == "__main__":
    unittest.main()
