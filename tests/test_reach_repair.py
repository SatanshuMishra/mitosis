import ast
import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import real_worker

CENSUS_FILE = "tests/test_census.py"
CENSUS = '''import os
import unittest

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")

KNOWN = ("__init__.py", "greeting.py")


class Census(unittest.TestCase):
    def test_every_file_under_app_is_known(self):
        found = sorted(name for name in os.listdir(APP) if name.endswith(".py"))
        self.assertEqual(found, sorted(KNOWN))
'''
SEEDED = {
    "app/__init__.py": "",
    "app/greeting.py": "def greeting(name):\n    return 'Hello, ' + name\n",
    "tests/__init__.py": "",
    CENSUS_FILE: CENSUS,
}

STEP = {
    "name": "farewell",
    "task": (
        "Add app/farewell.py with a function farewell(name) that returns 'Goodbye, ' followed by "
        "the name, and tests/test_farewell.py with a unittest class Farewell whose one test, "
        "test_says_goodbye, asserts that farewell('Ada') returns 'Goodbye, Ada'."
    ),
    "files": ["app/farewell.py", "tests/test_farewell.py"],
    "acceptance": [{"file": "tests/test_farewell.py", "test": "Farewell.test_says_goodbye"}],
    "msp": "farewell",
}

ACCEPT = r'''
import subprocess
import sys

file, test = sys.argv[1:]
module = file[: -len(".py")].replace("/", ".")
sys.exit(subprocess.run([sys.executable, "-m", "unittest", module + "." + test]).returncode)
'''

REACH = r'''
import json
import os
import subprocess
import sys

completed = subprocess.run(
    [sys.executable, "-m", "unittest", "discover", "-s", "tests"], capture_output=True, text=True
)
sys.stdout.write(completed.stdout)
sys.stderr.write(completed.stderr)
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "reached.jsonl"), "a") as handle:
    handle.write(json.dumps({"exit": completed.returncode, "output": completed.stderr}) + "\n")
sys.exit(completed.returncode)
'''


def assertions(source):
    return [ast.dump(node) for node in ast.walk(ast.parse(source)) if isinstance(node, ast.ClassDef)]


def known(source):
    return next(
        ast.literal_eval(node.value)
        for node in ast.parse(source).body
        if isinstance(node, ast.Assign) and node.targets[0].id == "KNOWN"
    )


class ReachRepair(unittest.TestCase):
    def a_part_that_breaks_an_existing_test_ships_only_after_its_builder_repairs_it(self):
        build = real_worker.RealBuild(self, SEEDED)
        completed = build.built(
            STEP,
            build.script("accept.py", ACCEPT, "{file}", "{test}"),
            "--reach-command",
            build.script("reach.py", REACH),
        )
        told = "\n--- stdout ---\n%s\n--- stderr ---\n%s" % (completed.stdout[-6000:], completed.stderr[-3000:])
        self.assertTrue(completed.stdout.startswith("Coverage map:"), told)
        (msp,) = real_worker.summary_of(completed)["msps"]
        self.assertEqual((completed.returncode, msp["state"]), (0, "committed"), told)
        self.assertEqual(real_worker.summary_of(completed)["sandbox"], "sandbox-exec")

        with open(os.path.join(build.scripts, "reached.jsonl"), encoding="utf-8") as handle:
            runs = [json.loads(line) for line in handle]
        self.assertEqual([entry["exit"] for entry in runs], [1, 0])
        self.assertIn("test_every_file_under_app_is_known", runs[0]["output"])
        with open(os.path.join(build.run_dir, "gate", "reach-msp-0", "reach.err"), encoding="utf-8") as handle:
            self.assertEqual(handle.read(), runs[1]["output"])

        census = build.git("show", "mitosis/farewell:" + CENSUS_FILE)
        self.assertEqual(sorted(known(census)), ["__init__.py", "farewell.py", "greeting.py"])
        self.assertEqual(assertions(census), assertions(CENSUS))
        head = os.path.join(build.tmp, "head")
        build.git("worktree", "add", "-q", "--detach", head, "mitosis/farewell")
        suite = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
            cwd=head,
            env=build.env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(suite.returncode, 0, suite.stderr)
        self.assertEqual(build.reply("0.repair")["session_id"], build.reply("0")["session_id"])
        self.assertFalse(os.path.exists(os.path.join(build.run_dir, "lanes", "0.repair.retry.out")))


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(
        (ReachRepair("a_part_that_breaks_an_existing_test_ships_only_after_its_builder_repairs_it"),)
    )


if __name__ == "__main__":
    unittest.main()
