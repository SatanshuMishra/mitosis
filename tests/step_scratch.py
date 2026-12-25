import json
import os

import test_every_finding as fixtures
import test_finishes_the_work as finishes

WORKER = r'''
import json
import os
import re
import subprocess
import sys

KIND, PROMPT, SESSION, SCHEMA = sys.argv[1:]
here = os.path.dirname(os.path.abspath(__file__))
log = os.path.join(here, "turns.jsonl")
turns = []
if os.path.exists(log):
    with open(log, encoding="utf-8") as handle:
        turns = [json.loads(line) for line in handle]
named = re.findall(r"the Step `([^`]+)`", PROMPT)
alone = re.findall(r'"name": "([^"]+)"', PROMPT)
step = named[-1] if named else alone[-1] if alone else [turn["step"] for turn in turns if turn["session"] == SESSION][-1]
earlier = sum(1 for turn in turns if turn["step"] == step)
subjects = subprocess.run(["git", "log", "--format=%s"], capture_output=True, text=True, check=True).stdout.splitlines()
with open(log, "a", encoding="utf-8") as handle:
    handle.write(
        json.dumps(
            {"kind": KIND, "step": step, "session": SESSION, "prompt": PROMPT, "subjects": subjects,
             "files": sorted(os.listdir("."))}
        )
        + "\n"
    )
with open(os.path.join(here, "worker.json"), encoding="utf-8") as handle:
    attempts = json.load(handle)[step]
attempt = attempts[min(earlier, len(attempts) - 1)]
if attempt.get("limit"):
    print("You've hit your usage limit")
    sys.exit(1)
if attempt.get("lost") and KIND == "continued":
    sys.stderr.write("No conversation found with session ID\n")
    sys.exit(1)
if attempt.get("summarised"):
    folder = os.path.join(
        os.environ["HOME"], ".claude", "projects", re.sub(r"[^A-Za-z0-9]", "-", os.path.realpath("."))
    )
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, SESSION + ".jsonl"), "a", encoding="utf-8") as handle:
        handle.write(json.dumps({"type": "system", "subtype": "compact_boundary"}) + "\n")
for path, content in sorted(attempt.get("writes", {}).items()):
    if os.path.dirname(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(content)
reply = {
    "status": attempt.get("status", "ok"),
    "files_changed": sorted(attempt.get("writes", {})),
    "notes": attempt.get("notes", "done"),
    **({"checks": attempt["checks"]} if "checks" in attempt else {}),
}
prompt = attempt.get("prompt_tokens", 1000)
print(
    json.dumps(
        {
            "type": "result",
            "session_id": SESSION,
            "result": "done",
            "structured_output": reply,
            "usage": {
                "input_tokens": 900000,
                "iterations": [
                    {"input_tokens": 2, "cache_read_input_tokens": prompt - 12, "cache_creation_input_tokens": 10}
                ],
            },
            "modelUsage": {
                "claude-opus-5-5": {"inputTokens": 9, "cacheReadInputTokens": 900000, "contextWindow": 200000},
                "claude-sonnet-5-5": {"inputTokens": 9, "cacheReadInputTokens": 10, "contextWindow": 1000},
            },
        }
    )
)
'''

ACCEPT = r'''
import os
import subprocess
import sys

file, test = sys.argv[1:]
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "judged.log"), "a") as handle:
    handle.write(file + "\n")
folder, name = os.path.split(file)
env = dict(os.environ, PYTHONPATH=os.pathsep.join([os.path.abspath(folder), os.getcwd()]))
completed = subprocess.run([sys.executable, "-m", "unittest", name[: -len(".py")] + "." + test], env=env)
sys.exit(completed.returncode)
'''


def source(*names):
    return "".join("def %s():\n    return 2\n" % name for name in names)


def own_test(name):
    return (
        "import unittest\n\nimport a\n\n\nclass T(unittest.TestCase):\n"
        "    def works(self):\n        self.assertEqual(a.%s(), 2)\n" % name
    )


def test_file(name):
    return "tests/test_%s.py" % name


def built(name, *earlier, **extra):
    return {"writes": {"a.py": source(*earlier, name), test_file(name): own_test(name)}, **extra}


def wrong(name, *earlier, **extra):
    return {"writes": {"a.py": source(*earlier), test_file(name): own_test(name)}, **extra}


def chained(*names, msp="part"):
    return [
        fixtures.step(
            name, ["a.py", test_file(name)], msp, [{"file": test_file(name), "test": "T.works"}], names[index - 1 : index]
        )
        for index, name in enumerate(names)
    ]


class StepScratch(finishes.Scratch):
    def __init__(self, seeded=None):
        super().__init__(seeded)
        fixtures.put(os.path.join(self.stubs, "worker.py"), WORKER)
        fixtures.put(os.path.join(self.stubs, "accept.py"), ACCEPT)

    def run(self, steps, jobs, *flags, push=False):
        self.jobs(jobs)
        shipping = (
            (*fixtures.PR_FLAGS, "--pr-command", self.stub("pr.py", "{branch}"), "--render-command", self.render)
            if push
            else ("--no-push",)
        )
        completed = self.mitosis(
            "--items",
            self.items(steps),
            "--run-dir",
            self.run_dir,
            "--feature-branch",
            "feature",
            "--dispatch-command",
            self.stub("worker.py", "fresh", "{task}", "{session_id}", "{schema}"),
            "--reask-command",
            self.stub("worker.py", "continued", "{prompt}", "{session_id}", "{schema}"),
            "--acceptance-command",
            self.stub("accept.py", "{file}", "{test}"),
            *shipping,
            *flags,
        )
        return completed, fixtures.summary_of(completed)

    def turns(self):
        with open(os.path.join(self.stubs, "turns.jsonl"), encoding="utf-8") as handle:
            return [json.loads(line) for line in handle]

    def walked(self):
        return [(turn["kind"], turn["step"]) for turn in self.turns()]

    def judged(self):
        with open(os.path.join(self.stubs, "judged.log"), encoding="utf-8") as handle:
            return handle.read().split()

    def state(self):
        with open(os.path.join(self.run_dir, "state.json"), encoding="utf-8") as handle:
            return json.load(handle)

    def subjects(self, branch="mitosis/part"):
        return self.checked("log", "--reverse", "--format=%s", "feature.." + branch).splitlines()

    def commit_of(self, subject, branch="mitosis/part"):
        lines = self.checked("log", "--format=%H %s", "feature.." + branch).splitlines()
        return next(line.split(" ", 1)[0] for line in lines if line.split(" ", 1)[1] == subject)
