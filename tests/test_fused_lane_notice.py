import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import core
import shape
import test_referee_lock as fixtures
from test_shape import step

WATCHING_WORKER = "import os, shutil\n\nshutil.copy(os.environ['BUILD_OUTPUT'], os.environ['BUILD_OUTPUT'] + '.seen')\n"


def notices(items, shared_files=()):
    lanes = tuple(
        tuple(items[index]["name"] for index in lane) for lane in core.lane_items(items, shared_files)
    )
    return shape.fused_lane_notices(items, lanes, shared_files)


class FusedLaneNotice(unittest.TestCase):
    def test_a_notice_says_what_joined_the_parts(self):
        contracted = {"contract_group": "wire"}
        for case, items, expected in (
            (
                "files of any type",
                [
                    step("tint", ["lib/theme.dart", "web/a.ts", "own.py"], msp="colour"),
                    step("size", ["lib/theme.dart", "web/a.ts", "web/b.js"], msp="type"),
                    step("wide", ["web/b.js"], msp="layout"),
                ],
                (
                    "Lane 0 builds the planned parts colour, type and layout together, joined by the "
                    "shared files lib/theme.dart (Steps tint and size), web/a.ts (Steps tint and size) "
                    "and web/b.js (Steps size and wide)",
                ),
            ),
            (
                "an after chain, untagged",
                [step("first", ["a.py"], contract_group="g", type="contract"),
                 step("then", ["b.py"], contract_group="g", after=["first"])],
                (
                    "Lane 0 builds the planned parts first and then together, joined by the after chain "
                    "from Step first to Step then",
                ),
            ),
            (
                "an unpinned interface",
                [step("send", ["a.ts"], msp="client", **contracted),
                 step("take", ["b.ts"], msp="server", **contracted)],
                (
                    "Lane 0 builds the planned parts client and server together, joined by contract_group "
                    "wire, which no contract Step pins (Steps send and take)",
                ),
            ),
            (
                "one part",
                [step("a", ["a.py"], msp="m"), step("b", ["a.py"], msp="m")],
                (),
            ),
            ("separate Lanes", [step("a", ["a.py"]), step("b", ["b.py"])], ()),
        ):
            with self.subTest(case=case):
                self.assertEqual(notices(items), expected)

    def test_steps_no_file_chain_or_interface_joins_are_said_to_share_a_tag(self):
        items = [
            step("a", ["a.py"], msp="m"),
            step("b", ["b.py"], msp="m"),
            step("c", ["b.py"], msp="n"),
        ]
        self.assertEqual(
            shape.fused_lane_notices(items, (("a", "b", "c"),)),
            (
                "Lane 0 builds the planned parts m and n together, joined by the shared file b.py "
                "(Steps b and c) and the msp tag m, whose Lanes wait on each other",
            ),
        )

    def test_the_notice_is_printed_before_the_first_worker_starts_and_in_the_report(self):
        scratch = fixtures.Scratch()
        self.addCleanup(scratch.close)
        output = os.path.join(scratch.tmp, "output.txt")
        scratch.env = {**scratch.env, "BUILD_OUTPUT": output}
        fixtures.put(os.path.join(scratch.stubs, "worker.py"), WATCHING_WORKER + fixtures.WORKER)
        scratch.jobs({"first-part": {"step": "tint", "writes": {"lib/theme.dart": "int tint = 1;\n"}}})
        items = scratch.items(
            [
                fixtures.step("tint", ["lib/theme.dart"], "first-part"),
                fixtures.step("size", ["lib/theme.dart"], "second-part"),
            ]
        )
        with open(output, "w", encoding="utf-8") as handle:
            scratch.mitosis = lambda *flags: subprocess.run(
                [sys.executable, fixtures.MITOSIS, *flags],
                cwd=scratch.repo,
                env=scratch.env,
                stdout=handle,
                stderr=subprocess.PIPE,
                text=True,
            )
            completed = scratch.build(items)
        with open(output, encoding="utf-8") as handle:
            printed = handle.read()
        self.assertTrue(os.path.isfile(output + ".seen"), completed.stderr + printed)
        with open(output + ".seen", encoding="utf-8") as handle:
            seen = handle.read()
        named = "shared file lib/theme.dart (Steps tint and size)"
        self.assertIn(named, seen)
        self.assertIn(named, printed[printed.index("Split shape:"):printed.index("Split quality:")])
        self.assertIsInstance(json.loads(printed.splitlines()[-1]), dict)


if __name__ == "__main__":
    unittest.main()
