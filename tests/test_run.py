import contextlib
import errno
import hashlib
import io
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import core
import isolation
import pr_facts
import run

ISOLATED_GIT_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_SYSTEM": os.devnull,
    "GIT_AUTHOR_NAME": "mitosis test",
    "GIT_AUTHOR_EMAIL": "test@example.invalid",
    "GIT_COMMITTER_NAME": "mitosis test",
    "GIT_COMMITTER_EMAIL": "test@example.invalid",
    "HOME": tempfile.gettempdir(),
}


def sh(args, cwd):
    return subprocess.run(
        args, cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


def write(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(content)


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def step(name, files, **extra):
    base = {
        "name": name,
        "task": "Do %s." % name,
        "files": list(files),
        "source": None,
        "acceptance": [],
    }
    return {**base, **extra}


def lane_named(plan, name):
    return next(i for i, lane in enumerate(plan["lanes"]) if name in lane["steps"])


WORKER_SCRIPT = r'''
import json
import os
import subprocess
import sys
import time

mode, marker_dir, lane, task, session = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5]
running = os.path.join(marker_dir, "running-%s" % lane)
open(running, "w").close()
if mode == "slow-" + lane:
    time.sleep(1.5)
if mode.startswith("held-"):
    held_lane = mode[len("held-"):]
    awaited = "released" if lane == held_lane else "running-" + held_lane
    deadline = time.monotonic() + 120
    while not os.path.exists(os.path.join(marker_dir, awaited)) and time.monotonic() < deadline:
        time.sleep(0.01)
lines = task.splitlines()
opened = lines.index("{")
spec = json.loads("\n".join(lines[opened : lines.index("}", opened) + 1]))
write_set = list(dict.fromkeys(path for leaf in spec["leaves"] for path in leaf["edit"]))
with open(os.path.join(marker_dir, "lane-%s" % lane), "a") as handle:
    handle.write("ran; saw " + " ".join(sorted(os.listdir("."))) + "\n")
if mode == "outlive":
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"], stdin=subprocess.DEVNULL)
    with open(os.path.join(marker_dir, "child-%s" % lane), "w") as handle:
        handle.write(str(child.pid))
    time.sleep(2)
written = write_set[:1] if mode == "partial" else write_set
if mode == "tests-only":
    written = [p for p in write_set if p.startswith("tests/")]
if mode in ("nothing", "nothing-" + lane):
    written = []
for path in written:
    if os.path.dirname(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a") as handle:
        handle.write("work by lane %s\n" % lane)
reported = list(write_set)
if mode in ("foreign-" + lane, "sneak-" + lane):
    with open("iface.txt", "a") as handle:
        handle.write("shape changed by lane %s\n" % lane)
    if mode == "foreign-" + lane:
        reported = reported + ["iface.txt"]
if mode in ("undeclared", "undeclared-unnamed"):
    with open("stray.txt", "w") as handle:
        handle.write("undeclared\n")
if mode in ("referee", "referee-unnamed"):
    os.makedirs("tests", exist_ok=True)
    with open(os.path.join("tests", "conftest.py"), "w") as handle:
        handle.write("collect_ignore = ['test_a.py']\n")
if mode in ("cross", "cross-unnamed"):
    with open("b.txt", "a") as handle:
        handle.write("written across an MSP boundary by lane %s\n" % lane)
named_outside = {"undeclared": "stray.txt", "referee": "tests/conftest.py", "cross": "b.txt"}
if mode in named_outside and named_outside[mode] not in reported:
    reported = reported + [named_outside[mode]]
if mode == "noisy":
    for i in range(5000):
        print("prose line %d" % i, file=sys.stderr)
status = "failed" if mode == "reports-failed" else "ok"
reply = {"status": status, "files_changed": reported, "notes": "done"}
if mode != "silent":
    print(json.dumps({"type": "result", "session_id": session, "result": "done", "structured_output": reply}))
os.remove(running)
sys.exit(3 if mode in ("crash", "crash-" + lane) else 0)
'''


REASK_SCRIPT = r'''
import json
import os
import sys

marker_dir = sys.argv[1]
with open(os.path.join(marker_dir, "reask"), "a") as handle:
    handle.write(json.dumps(sys.argv[2:]) + "\n")
'''


ACCEPT_SCRIPT = r'''
import os
import sys

mode, marker_dir, file, test = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
has_work = os.path.exists("impl.txt") and "work" in open("impl.txt").read()
with open(os.path.join(marker_dir, "gate"), "a") as handle:
    handle.write("%s %s %s work=%s\n" % (mode, file, test, has_work))
if mode == "inert":
    sys.exit(0)
if mode == "real":
    sys.exit(0 if has_work else 1)
if mode == "brittle":
    sys.exit(0 if has_work else 2)
if mode == "failing":
    sys.exit(1)
sys.exit(7)
'''


PR_SCRIPT = r'''
import json
import os
import sys

marker_dir = sys.argv[1]
with open(os.path.join(marker_dir, "pr"), "a") as handle:
    handle.write(json.dumps(sys.argv[2:]) + "\n")
print("https://example.invalid/pull/%d" % len(open(os.path.join(marker_dir, "pr")).read().splitlines()))
'''


FAKE_BODY = (
    "## Problem\nFake problem.\n\n## Change\n- Fake change.\n\n## Impact\nFake impact.\n\n"
    "## Testing\n| Check | Result |\n|---|---|\n| tests/t_impl.txt | passed |"
)


RENDER_SCRIPT = r'''
import json
import os
import shutil
import sys

FAKE_BODY = %r

here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, "calls"), "a") as handle:
    handle.write(json.dumps(sys.argv) + "\n")
shutil.copyfile(sys.argv[sys.argv.index("--fields") + 1], os.path.join(here, "fields.copy.json"))
sys.stdout.write(json.dumps({"title": "feat(ship): fake title", "body": FAKE_BODY}) + "\n")
''' % (FAKE_BODY,)


REFUSING_RENDER_SCRIPT = r'''
import os
import sys

here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, "calls"), "a") as handle:
    handle.write("called\n")
sys.stderr.write("--problem: at least one value is required\n")
sys.exit(2)
'''


HEADER = {
    "type": "feat",
    "scope": "ship",
    "subject": "write pull requests in the house format",
    "why": ("Callers need it.",),
    "impact": ("Callers notice nothing.",),
}

PR_STUB = object()

RELEASE_LIMIT = 30

SPAWN_UNSET = ("CLAUDE_CODE_SESSION_ID", "PLUGIN_METRICS_PARENT", "SHIP")


def spawn_env():
    return {key: value for key, value in os.environ.items() if key not in SPAWN_UNSET}


def fake_render(folder, source):
    path = os.path.join(folder, "render")
    write(path, "#!%s\n%s" % (sys.executable, source))
    os.chmod(path, 0o755)
    return path


def sha256_of(path):
    import hashlib

    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


class RepoCase(unittest.TestCase):
    def setUp(self):
        self.saved_env = {key: os.environ.get(key) for key in ISOLATED_GIT_ENV}
        os.environ.update(ISOLATED_GIT_ENV)
        self.tmp = tempfile.mkdtemp(prefix="mitosis-")
        self.repo = os.path.join(self.tmp, "repo")
        self.trees = os.path.join(self.tmp, "trees")
        self.run_dir = os.path.join(self.tmp, "run")
        self.markers = os.path.join(self.tmp, "markers")
        os.makedirs(self.repo)
        sh(["git", "init", "-q", "-b", "main"], self.repo)
        write(os.path.join(self.repo, "README.md"), "seed\n")
        sh(["git", "add", "-A"], self.repo)
        sh(["git", "commit", "-q", "-m", "seed"], self.repo)
        self.render_command = fake_render(os.path.join(self.tmp, "render"), RENDER_SCRIPT)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        for key, value in self.saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def seed_existing(self, relative, content):
        write(os.path.join(self.repo, relative), content)
        sh(["git", "add", "-A"], self.repo)
        sh(["git", "commit", "-q", "-m", "seed existing implementation"], self.repo)

    def commit_files(self, contents):
        for relative, content in contents.items():
            path = os.path.join(self.repo, relative)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as handle:
                handle.write(content)
        sh(["git", "add", "-A"], self.repo)
        sh(["git", "commit", "-q", "-m", "change files"], self.repo)

    def worker_command(self, mode="ok"):
        script = os.path.join(self.tmp, "worker.py")
        if not os.path.exists(script):
            write(script, WORKER_SCRIPT)
        os.makedirs(self.markers, exist_ok=True)
        return "%s %s %s %s {lane} {task} {session_id} {schema}" % (
            shlex.quote(sys.executable),
            shlex.quote(script),
            mode,
            shlex.quote(self.markers),
        )

    def reask_command(self):
        script = os.path.join(self.tmp, "reask.py")
        if not os.path.exists(script):
            write(script, REASK_SCRIPT)
        os.makedirs(self.markers, exist_ok=True)
        return "%s %s %s {prompt} {session_id} {schema}" % (
            shlex.quote(sys.executable),
            shlex.quote(script),
            shlex.quote(self.markers),
        )

    def reask_calls(self):
        path = os.path.join(self.markers, "reask")
        return [json.loads(line) for line in read(path).splitlines()] if os.path.exists(path) else []

    def marker(self, lane):
        path = os.path.join(self.markers, "lane-%d" % lane)
        return read(path) if os.path.exists(path) else None

    def acceptance_command(self, mode="real"):
        script = os.path.join(self.tmp, "accept.py")
        if not os.path.exists(script):
            write(script, ACCEPT_SCRIPT)
        os.makedirs(self.markers, exist_ok=True)
        return "%s %s %s %s {file} {test}" % (
            shlex.quote(sys.executable),
            shlex.quote(script),
            mode,
            shlex.quote(self.markers),
        )

    def gate_checkouts(self):
        folder = os.path.join(self.run_dir, "gate")
        if not os.path.isdir(folder):
            return []
        return sorted(name for name in os.listdir(folder) if name.startswith(run.GATE_FOLDER_PREFIX))

    def gate_runs(self):
        path = os.path.join(self.markers, "gate")
        return read(path).splitlines() if os.path.exists(path) else []

    def filter_landings(self, pattern, clean):
        sh(["git", "config", "filter.landing.clean", clean], self.repo)
        sh(["git", "config", "filter.landing.required", "true"], self.repo)
        write(os.path.join(self.repo, ".git", "info", "attributes"), "%s filter=landing\n" % pattern)

    def release_the_held_lane_when_landing(self, path, before_release=":"):
        os.makedirs(self.markers, exist_ok=True)
        released = shlex.quote(os.path.join(self.markers, "released"))
        script = os.path.join(self.markers, "landing.sh")
        write(script, "#!/bin/sh\nif [ ! -e %s ]; then\n%s\ntouch %s\nfi\ncat\n" % (released, before_release, released))
        os.chmod(script, 0o755)
        self.filter_landings(path, shlex.quote(script))

    def execute(self, plan, mode="ok", accept="real", pr=PR_STUB, **extra):
        return run.execute(
            plan,
            self.repo,
            "main",
            self.run_dir,
            self.worker_command(mode),
            self.acceptance_command(accept),
            self.pr_command() if pr is PR_STUB else pr,
            2,
            trees_root=self.trees, reask_command=self.reask_command(),
            **{
                "header": HEADER,
                "render_command": self.render_command,
                "env": spawn_env(),
                **extra,
            },
        )

    def fields(self, msp):
        return json.loads(read(os.path.join(self.run_dir, "ship", "msp-%d" % msp, "fields.json")))

    def state(self):
        return json.loads(read(os.path.join(self.run_dir, run.STATE_FILE)))

    def commit_file(self, tree, path, content, message="commit"):
        write(os.path.join(tree, path), content)
        sh(["git", "add", "-A", "--", path], tree)
        sh(["git", "commit", "-q", "-m", message], tree)
        return sh(["git", "rev-parse", "HEAD"], tree)

    def dispatch(self, plan, trees, mode="ok", prior=None, concurrency=2, **extra):
        return run.dispatch(
            plan,
            trees,
            self.worker_command(mode),
            concurrency,
            self.run_dir,
            "main",
            prior=prior,
            **{"reask": self.reask_command(), **extra},
        )

    def build(self, plan, mode="ok"):
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        records = self.dispatch(plan, trees, mode=mode)
        self.assertTrue(all(r["state"] == "ok" for r in records.values()))
        return trees

    def gate(self, plan, trees, accept="real", msp=0, command=None):
        return run.gate(
            plan,
            msp,
            trees[msp]["path"],
            "main",
            command or self.acceptance_command(accept),
            os.path.join(self.run_dir, "gate"),
        )

    def pr_command(self):
        script = os.path.join(self.tmp, "pr.py")
        if not os.path.exists(script):
            write(script, PR_SCRIPT)
        os.makedirs(self.markers, exist_ok=True)
        return "%s %s %s {branch} {base} {title} {body}" % (
            shlex.quote(sys.executable),
            shlex.quote(script),
            shlex.quote(self.markers),
        )

    def pull_requests(self):
        path = os.path.join(self.markers, "pr")
        if not os.path.exists(path):
            return []
        return [json.loads(line) for line in read(path).splitlines()]

    def add_remote(self):
        remote = os.path.join(self.tmp, "remote.git")
        sh(["git", "init", "-q", "--bare", remote], self.tmp)
        sh(["git", "remote", "add", "origin", remote], self.repo)
        return remote

    def remote_heads(self):
        out = sh(["git", "ls-remote", "--heads", "origin"], self.repo)
        return sorted(line.split("refs/heads/", 1)[1] for line in out.splitlines() if "refs/heads/" in line)

    def branches(self):
        out = sh(["git", "for-each-ref", "--format=%(refname:short)", "refs/heads"], self.repo)
        return sorted(out.splitlines())

    def worktree_paths(self):
        out = sh(["git", "worktree", "list", "--porcelain"], self.repo)
        return sorted(
            line[len("worktree "):]
            for line in out.splitlines()
            if line.startswith("worktree ")
        )


class PromptTemplate(unittest.TestCase):
    def a_build_lane_task_is_the_lane_line_then_the_filled_template(self):
        plan = core.plan(
            [{"name": "a", "task": "do a", "files": ["a.py"], "source": None, "acceptance": [], "complexity": "simple"}],
            history=(),
        )
        tree = {"msp": 0, "label": "a", "branch": "mitosis/a", "path": "/clone"}
        values = run._worker_values(plan, 0, tree, {}, "/run", "s-1", "<{cluster}|{tier}>\n{contract}")
        self.assertEqual(values["task"], "Lane 0 of MSP a\n<a|cheap>\n" + core.RETURN_CONTRACT)
        self.assertEqual(run._worker_values(plan, 0, tree, {}, "/run", "s-1")["task"], plan["briefs"][0]["text"])


class Worktrees(RepoCase):
    def each_msp_gets_its_own_branch_and_worktree(self):
        msps = [{"label": "core", "steps": ["a"]}, {"label": "run", "steps": ["b"]}]
        trees = run.prepare_worktrees(msps, "main", self.trees, self.repo)
        self.assertEqual([t["msp"] for t in trees], [0, 1])
        self.assertEqual(len({t["branch"] for t in trees}), 2)
        self.assertEqual(len({t["path"] for t in trees}), 2)
        for tree in trees:
            self.assertTrue(os.path.isdir(tree["path"]))
            self.assertIn(tree["branch"], self.branches())
            self.assertEqual(sh(["git", "rev-parse", "--abbrev-ref", "HEAD"], tree["path"]), tree["branch"])
            self.assertEqual(
                sh(["git", "rev-parse", "HEAD"], tree["path"]),
                sh(["git", "rev-parse", "main"], self.repo),
            )
        self.assertEqual(
            sorted(os.path.realpath(t["path"]) for t in trees),
            sorted(p for p in map(os.path.realpath, self.worktree_paths()) if p != os.path.realpath(self.repo)),
        )

    def a_rerun_reuses_an_existing_branch(self):
        msps = [{"label": "core", "steps": ["a"]}]
        first = run.prepare_worktrees(msps, "main", self.trees, self.repo)
        write(os.path.join(first[0]["path"], "work.txt"), "committed on the branch\n")
        sh(["git", "add", "-A"], first[0]["path"])
        sh(["git", "commit", "-q", "-m", "work"], first[0]["path"])
        head = sh(["git", "rev-parse", "HEAD"], first[0]["path"])
        second = run.prepare_worktrees(msps, "main", self.trees, self.repo)
        self.assertEqual(second[0]["branch"], first[0]["branch"])
        self.assertEqual(second[0]["path"], first[0]["path"])
        self.assertEqual(sh(["git", "rev-parse", "HEAD"], second[0]["path"]), head)
        self.assertEqual(self.branches().count(first[0]["branch"]), 1)
        shutil.rmtree(first[0]["path"])
        third = run.prepare_worktrees(msps, "main", self.trees, self.repo)
        self.assertEqual(third[0]["branch"], first[0]["branch"])
        self.assertTrue(os.path.isfile(os.path.join(third[0]["path"], "work.txt")))
        self.assertEqual(sh(["git", "rev-parse", "HEAD"], third[0]["path"]), head)

    def labels_that_slug_alike_get_separate_worktrees(self):
        msps = [{"label": "Core!", "steps": ["a"]}, {"label": "core", "steps": ["b"]}]
        trees = run.prepare_worktrees(msps, "main", self.trees, self.repo)
        self.assertNotEqual(trees[0]["path"], trees[1]["path"])
        self.assertNotEqual(trees[0]["branch"], trees[1]["branch"])
        self.assertTrue(all(os.path.isdir(t["path"]) for t in trees))
        again = run.prepare_worktrees(msps, "main", self.trees, self.repo)
        self.assertEqual([t["branch"] for t in again], [t["branch"] for t in trees])

    def a_git_failure_raises_with_its_stderr(self):
        with self.assertRaises(run.GitError) as caught:
            run.git(["checkout", "no-such-branch"], self.repo)
        self.assertIn("no-such-branch", str(caught.exception))


class Dispatch(RepoCase):
    def build_argv_cannot_be_reinterpreted_as_shell(self):
        task = 'echo "quoted"; rm -rf /\nsecond line && $(whoami) | tee {model}'
        template = "%s -c %s {task} {model} tail" % (
            shlex.quote(sys.executable),
            shlex.quote("import json, sys; print(json.dumps(sys.argv[1:]))"),
        )
        argv = run.build_argv(template, {"task": task, "model": "m1"})
        self.assertEqual(argv[3], task)
        self.assertEqual(argv[4], "m1")
        self.assertEqual(argv[5], "tail")
        self.assertEqual(len(argv), 6)
        seen = json.loads(subprocess.run(argv, capture_output=True, text=True, check=True).stdout)
        self.assertEqual(seen, [task, "m1", "tail"])
        self.assertEqual(run.build_argv("a {unknown} b", {}), ["a", "{unknown}", "b"])

    def an_unmapped_tier_refuses_to_start(self):
        plan = core.plan([step("a", ["a.txt"], complexity="complex")])
        with self.assertRaises(run.ConfigError) as caught:
            run.check_models(plan, "agent --model {model} {task}", {"cheap": "small"})
        self.assertIn("top", str(caught.exception))
        run.check_models(plan, "agent {task}", {})
        run.check_models(plan, "agent --model {model} {task}", {"top": "big"})

    def a_lane_is_ok_when_both_channels_agree(self):
        plan = core.plan([step("a", ["a.txt"])])
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        records = self.dispatch(plan, trees)
        self.assertEqual(records[0]["state"], "ok")
        self.assertEqual(records[0]["exit"], 0)
        self.assertEqual(records[0]["returned"]["status"], "ok")
        self.assertEqual(read(os.path.join(trees[0]["path"], "a.txt")), "work by lane 0\n")
        self.assertEqual(sh(["git", "status", "--porcelain"], trees[0]["path"]), "")
        self.assertEqual(records[0]["commit"], sh(["git", "rev-parse", "HEAD"], trees[0]["path"]))
        self.assertNotEqual(records[0]["commit"], sh(["git", "rev-parse", "main"], self.repo))

    def a_worker_that_reports_failure_and_exits_zero_is_failed(self):
        plan = core.plan([step("a", ["a.txt"])])
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        records = self.dispatch(plan, trees, mode="reports-failed")
        self.assertEqual(records[0]["state"], "failed")
        self.assertEqual(records[0]["exit"], 0)
        self.assertEqual(records[0]["returned"]["status"], "failed")
        self.assertIn("failed", records[0]["reason"])

    def a_worker_that_exits_nonzero_and_reports_ok_is_failed(self):
        plan = core.plan([step("a", ["a.txt"])])
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        records = self.dispatch(plan, trees, mode="crash")
        self.assertEqual(records[0]["state"], "failed")
        self.assertEqual(records[0]["exit"], 3)
        self.assertEqual(records[0]["returned"]["status"], "ok")
        self.assertIn("3", records[0]["reason"])

    def a_worker_with_no_return_line_is_failed(self):
        plan = core.plan([step("a", ["a.txt"])])
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        records = self.dispatch(plan, trees, mode="silent")
        self.assertEqual(records[0]["state"], "failed")
        self.assertEqual(records[0]["exit"], 0)
        self.assertIsNone(records[0]["returned"])
        self.assertIn("h10-worker-return", records[0]["reason"])
        self.assertTrue(records[0]["stdout"].endswith("0.retry.reask.out"))
        asked = self.reask_calls()
        self.assertEqual(len(asked), 2)
        self.assertEqual(asked[-1][1], records[0]["session_id"])
        self.assertEqual(asked[0][2], run.worker_schema())
        self.assertIn("stdout is not one JSON object", asked[0][0])

    def a_worker_with_a_valid_reply_is_never_reasked(self):
        plan = core.plan([step("a", ["a.txt"])])
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        records = self.dispatch(plan, trees, mode="reports-failed")
        self.assertEqual(records[0]["returned"]["status"], "failed")
        self.assertEqual(self.reask_calls(), [])

    def a_dispatch_without_a_reask_command_is_refused_before_any_worker(self):
        plan = core.plan([step("a", ["a.txt"])])
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        with self.assertRaises(run.ConfigError) as refused:
            self.dispatch(plan, trees, reask=None)
        self.assertIn("--reask-command is required", str(refused.exception))
        self.assertIsNone(self.marker(0))

    def a_slow_worker_is_waited_on_and_its_leftover_process_ended(self):
        plan = core.plan([step("a", ["a.txt"])])
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        records = self.dispatch(plan, trees, mode="outlive")
        self.assertEqual(records[0]["state"], "ok", records[0])
        self.assertEqual(records[0]["exit"], 0)
        self.assertNotIn("timed_out", records[0])
        self.assertEqual(self.reask_calls(), [])
        child = int(read(os.path.join(self.markers, "child-0")))
        with self.assertRaises(ProcessLookupError):
            os.kill(child, 0)

    def a_failed_producer_merge_blocks_the_consumer(self):
        plan = core.plan([step("a", ["a.txt"]), step("b", ["b.txt"], after=["a"])])
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        producer = self.commit_file(trees[0]["path"], "shared.txt", "one\n")
        self.commit_file(trees[1]["path"], "shared.txt", "two\n")
        prior = {0: {"lane": 0, "msp": 0, "state": "ok", "commit": producer}}
        records = self.dispatch(plan, trees, prior=prior)
        self.assertEqual(records[0]["state"], "ok")
        self.assertEqual(records[1]["state"], "merge-blocked")
        self.assertIn(trees[0]["branch"], records[1]["reason"])
        self.assertIn(trees[1]["branch"], records[1]["reason"])
        self.assertIsNone(self.marker(1))
        self.assertEqual(sh(["git", "status", "--porcelain"], trees[1]["path"]), "")
        self.assertEqual(read(os.path.join(trees[1]["path"], "shared.txt")), "two\n")

    def a_producers_committed_work_is_merged_before_the_consumer_starts(self):
        plan = core.plan([step("a", ["a.txt"]), step("b", ["b.txt"], after=["a"])])
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        records = self.dispatch(plan, trees)
        self.assertEqual(records[0]["state"], "ok")
        self.assertEqual(records[1]["state"], "ok")
        self.assertIn("a.txt", self.marker(1))
        self.assertEqual(records[1]["merged"], [trees[0]["branch"]])
        self.assertTrue(os.path.isfile(os.path.join(trees[1]["path"], "a.txt")))

    def a_consumer_waits_for_a_producer_that_is_still_running(self):
        plan = core.plan(
            [step("a", ["a.txt"]), step("b", ["b.txt"]), step("c", ["c.txt"], after=["a", "b"])]
        )
        slow = lane_named(plan, "b")
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        records = self.dispatch(plan, trees, mode="slow-%d" % slow, concurrency=2)
        self.assertEqual({r["state"] for r in records.values()}, {"ok"})
        consumer = lane_named(plan, "c")
        self.assertEqual(len(records[consumer]["merged"]), 2)
        self.assertIn("a.txt", self.marker(consumer))
        self.assertIn("b.txt", self.marker(consumer))

    def a_failed_lane_blocks_only_its_dependents(self):
        plan = core.plan(
            [
                step("a", ["a.txt"]),
                step("b", ["b.txt"], after=["a"]),
                step("c", ["c.txt"], after=["b"]),
                step("d", ["d.txt"]),
            ]
        )
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        records = self.dispatch(plan, trees, mode="crash")
        by_step = {plan["lanes"][i]["steps"][0]: r for i, r in records.items()}
        self.assertEqual(by_step["a"]["state"], "failed")
        self.assertEqual(by_step["b"]["state"], "blocked")
        self.assertEqual(by_step["c"]["state"], "blocked")
        self.assertEqual(by_step["d"]["state"], "failed")
        self.assertIn(str(lane_named(plan, "a")), by_step["b"]["reason"])
        self.assertIsNone(self.marker(lane_named(plan, "b")))
        self.assertIsNone(self.marker(lane_named(plan, "c")))
        self.assertIsNotNone(self.marker(lane_named(plan, "d")))

    def _commit_refused_run(self, first_files):
        self.add_remote()
        plan = core.plan(
            [
                step("a", first_files),
                step("b", ["b.txt"], after=["a"]),
                step("d", ["d.txt"]),
            ]
        )
        final = self.execute(plan)
        by_step = {plan["lanes"][int(i)]["steps"][0]: r for i, r in final["lanes"].items()}
        self.assertEqual(by_step["a"]["state"], "failed")
        self.assertIn("the Lane's commit failed", by_step["a"]["reason"])
        self.assertEqual(by_step["b"]["state"], "blocked")
        self.assertEqual(by_step["d"]["state"], "ok")
        shipped = {
            plan["msps"][int(m)]["steps"][0]: r["state"] for m, r in final["msps"].items()
        }
        self.assertEqual(shipped["d"], "shipped")
        self.assertEqual(shipped["a"], run.MSP_BLOCKED)
        self.assertEqual(len(self.pull_requests()), 1)

    def a_refused_commit_fails_its_lane_and_the_run_goes_on(self):
        self.filter_landings("refused.txt", "false")
        self._commit_refused_run(["refused.txt"])

    def a_refused_commit_leaves_nothing_staged_to_block_a_siblings_merge(self):
        self.add_remote()
        self.filter_landings("refused.txt", "false")
        plan = core.plan(
            [
                step("p", ["p.txt"]),
                step("a", ["refused.txt"], msp="m"),
                step("e", ["e.txt"], msp="m"),
                step("c", ["c.txt"], msp="m", after=["p"]),
            ]
        )
        final = self.execute(plan, mode="slow-%d" % lane_named(plan, "p"))
        by_step = {plan["lanes"][int(i)]["steps"][0]: r for i, r in final["lanes"].items()}
        self.assertEqual(by_step["a"]["state"], "failed")
        self.assertEqual(by_step["e"]["state"], "ok")
        self.assertEqual(by_step["c"]["state"], "ok", by_step["c"].get("reason"))
        m = next(int(i) for i, msp in enumerate(plan["msps"]) if "a" in msp["steps"])
        self.assertIn("the Step a failed: ", final["msps"][str(m)]["reason"])

    def a_commit_msg_hook_never_refuses_a_landing(self):
        hook = os.path.join(self.repo, ".git", "hooks", "commit-msg")
        write(hook, "#!/bin/sh\ngrep -q '^JIRA-' \"$1\" || { echo 'needs a ticket' >&2; exit 1; }\n")
        os.chmod(hook, 0o755)
        plan = core.plan([step(name, [name + ".txt"]) for name in "abc"])
        final = self.execute(plan)
        self.assertEqual({r["state"] for r in final["lanes"].values()}, {"ok"})
        self.assertTrue(all(r["commit"] for r in final["lanes"].values()))

    def a_repository_without_a_commit_identity_is_refused_before_anything_is_written(self):
        sh(["git", "config", "user.useConfigOnly", "true"], self.repo)
        for key in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL"):
            os.environ.pop(key, None)
        plan = core.plan([step("a", ["a.txt"])])
        with self.assertRaises(run.ConfigError) as caught:
            self.execute(plan)
        self.assertIn("no commit identity", str(caught.exception))
        self.assertFalse(os.path.exists(os.path.join(self.run_dir, run.STATE_FILE)))
        self.assertEqual(self.branches(), ["main"])

    def a_commit_msg_hook_that_accepts_the_landing_message_lets_the_run_go(self):
        hook = os.path.join(self.repo, ".git", "hooks", "commit-msg")
        write(hook, "#!/bin/sh\ngrep -q '^feat(ship): ' \"$1\"\n")
        os.chmod(hook, 0o755)
        plan = core.plan([step("a", ["a.txt"]), step("b", ["b.txt"])])
        final = self.execute(plan)
        self.assertEqual({r["state"] for r in final["lanes"].values()}, {"ok"})

    def two_lane_specific_refusals_first_never_stop_the_lanes_after_them(self):
        self.filter_landings("refused*", "false")
        plan = core.plan(
            [step("refused-%d" % n, ["refused-%d.txt" % n]) for n in range(2)]
            + [step("fine-%d" % n, ["fine-%d.txt" % n]) for n in range(4)]
        )
        final = run.execute(
            plan, self.repo, "main", self.run_dir, self.worker_command(), self.acceptance_command(),
            self.pr_command(), 1, trees_root=self.trees, reask_command=self.reask_command(), no_push=True,
        )
        by_step = {plan["lanes"][int(i)]["steps"][0]: r["state"] for i, r in final["lanes"].items()}
        self.assertEqual(
            by_step,
            {**{"refused-%d" % n: "failed" for n in range(2)}, **{"fine-%d" % n: "ok" for n in range(4)}},
        )

    def a_lane_recorded_held_is_landed_on_resume_without_running_its_worker_again(self):
        plan = core.plan([step("a", ["a.txt"])])
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        folders = isolation.lane_folders(self.run_dir, 0)
        start = isolation.cut_clone(trees[0], folders)
        write(os.path.join(folders["clone"], "a.txt"), "work left by a Worker before the run died\n")
        prior = {0: {"lane": 0, "msp": 0, "state": run.LANE_HELD, "commit": None, "start": start}}
        records = self.dispatch(plan, trees, prior=prior)
        self.assertEqual(records[0]["state"], "ok")
        self.assertIsNotNone(records[0]["commit"])
        self.assertIsNone(self.marker(0))
        self.assertIn("a.txt", sh(["git", "show", "--name-only", "--format=", records[0]["commit"]], self.repo))
        self.assertEqual(
            sh(["git", "show", records[0]["commit"] + ":a.txt"], self.repo),
            "work left by a Worker before the run died",
        )
        self.assertFalse(os.path.lexists(folders["clone"]))

    def a_held_lane_whose_work_is_gone_is_run_again_not_recorded_ok(self):
        plan = core.plan([step("a", ["a.txt"])])
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        prior = {0: {"lane": 0, "msp": 0, "state": run.LANE_HELD, "commit": None}}
        records = self.dispatch(plan, trees, prior=prior)
        self.assertEqual(records[0]["state"], "ok")
        self.assertIsNotNone(self.marker(0))
        self.assertIn("a.txt", sh(["git", "show", "--name-only", "--format=", records[0]["commit"]], self.repo))

    def held_lane_with_work(self):
        plan = core.plan([step("a", ["a.txt"])])
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        folders = isolation.lane_folders(self.run_dir, 0)
        start = isolation.cut_clone(trees[0], folders)
        write(os.path.join(folders["clone"], "a.txt"), "work left by a Worker\n")
        prior = {0: {"lane": 0, "msp": 0, "state": run.LANE_HELD, "commit": None, "start": start}}
        return plan, trees, folders, prior

    def a_late_writer_stopping_a_clones_removal_leaves_the_landed_lane_landed(self):
        plan, trees, folders, prior = self.held_lane_with_work()
        real_removal = shutil.rmtree

        def interrupted(path, *args, **kwargs):
            if path != folders["clone"]:
                return real_removal(path, *args, **kwargs)
            os.remove(os.path.join(path, "a.txt"))
            raise OSError(errno.ENOTEMPTY, "Directory not empty", os.path.join(path, "graphify-out"))

        errors = io.StringIO()
        with mock.patch.object(shutil, "rmtree", interrupted), contextlib.redirect_stderr(errors):
            records = self.dispatch(plan, trees, prior=prior)
        self.assertEqual(records[0]["state"], "ok")
        self.assertIn(folders["clone"], errors.getvalue())
        tip = sh(["git", "rev-parse", trees[0]["branch"]], self.repo)
        resumed = self.dispatch(plan, trees, prior=records)
        self.assertEqual(sh(["git", "rev-parse", trees[0]["branch"]], self.repo), tip)
        self.assertEqual(resumed[0]["commit"], records[0]["commit"])
        self.assertEqual(sh(["git", "show", tip + ":a.txt"], self.repo), "work left by a Worker")

    def a_landed_lane_is_recorded_ok_before_its_clone_is_removed(self):
        plan, trees, folders, prior = self.held_lane_with_work()
        recorded = []
        recorded_at_removal = []
        real_removal = shutil.rmtree

        def watched(path, *args, **kwargs):
            if path == folders["clone"]:
                recorded_at_removal.append(tuple(recorded))
            return real_removal(path, *args, **kwargs)

        with mock.patch.object(shutil, "rmtree", watched):
            self.dispatch(plan, trees, prior=prior, on_lane=lambda lane, record: recorded.append(record["state"]))
        self.assertEqual(recorded_at_removal, [("ok",)])
        self.assertFalse(os.path.lexists(folders["clone"]))

    def a_lane_waiting_to_land_is_recorded_held_before_it_lands(self):
        plan = core.plan([step("a", ["a.txt"], msp="m"), step("b", ["b.txt"], msp="m")])
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        seen = []
        self.dispatch(
            plan,
            trees,
            mode="slow-%d" % lane_named(plan, "b"),
            on_lane=lambda lane, record: seen.append((lane, record["state"])),
        )
        a = lane_named(plan, "a")
        self.assertEqual([state for lane, state in seen if lane == a], [run.LANE_HELD, "ok"])

    def a_producer_merge_skips_the_hooks_that_could_stash_a_siblings_work(self):
        plan = core.plan([step("p", ["p.txt"]), step("c", ["c.txt"], after=["p"])])
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        producer, consumer = trees[lane_named(plan, "p")], trees[lane_named(plan, "c")]
        self.commit_file(producer["path"], "p.txt", "produced\n")
        self.commit_file(consumer["path"], "early.txt", "diverged\n")
        for name in ("pre-merge-commit", "commit-msg", "prepare-commit-msg"):
            hook = os.path.join(self.repo, ".git", "hooks", name)
            write(hook, "#!/bin/sh\nexit 1\n")
            os.chmod(hook, 0o755)
        merged, error = run.merge_producers(
            consumer["path"], consumer["branch"], [{"branch": producer["branch"], "commit": None}], "main"
        )
        self.assertIsNone(error)
        self.assertEqual(merged, (producer["branch"],))

    def a_refused_lane_does_not_halt_a_run_whose_other_commits_land(self):
        self.filter_landings("refused*", "false")
        plan = core.plan(
            [step("fine", ["fine.txt"])]
            + [step("refused-%d" % n, ["refused-%d.txt" % n]) for n in range(3)]
            + [step("later-%d" % n, ["later-%d.txt" % n]) for n in range(3)]
        )
        final = self.execute(plan, mode="slow-%d" % lane_named(plan, "refused-0"))
        by_step = {plan["lanes"][int(i)]["steps"][0]: r for i, r in final["lanes"].items()}
        self.assertEqual(by_step["fine"]["state"], "ok")
        for n in range(3):
            self.assertEqual(by_step["later-%d" % n]["state"], "ok")
            self.assertEqual(by_step["refused-%d" % n]["state"], "failed")

    def a_finished_lane_lands_while_a_sibling_still_runs(self):
        overlap = os.path.join(self.markers, "overlap")
        self.release_the_held_lane_when_landing(
            "a.txt", "for f in %s/running-*; do [ -e \"$f\" ] && echo \"$f\" >> %s; done" % (self.markers, overlap)
        )
        plan = core.plan([step("a", ["a.txt"], msp="m"), step("b", ["b.txt"], msp="m")])
        final = self.execute(plan, mode="held-%d" % lane_named(plan, "b"))
        self.assertEqual({r["state"] for r in final["lanes"].values()}, {"ok"})
        self.assertTrue(all(r["commit"] for r in final["lanes"].values()))
        self.assertEqual(
            read(overlap).splitlines(),
            [os.path.join(self.markers, "running-%d" % lane_named(plan, "b"))],
        )

    def the_next_lane_of_an_msp_starts_while_a_sibling_still_runs(self):
        plan = core.plan(
            [step("a", ["a.txt"], msp="m"), step("c", ["c.txt"], msp="m"), step("e", ["e.txt"], msp="m")]
        )
        self.release_the_held_lane_when_landing("e.txt")
        final = self.execute(plan, mode="held-%d" % lane_named(plan, "c"))
        self.assertEqual({r["state"] for r in final["lanes"].values()}, {"ok"})
        branch = final["worktrees"][0]["branch"]
        landed = sh(["git", "log", "--reverse", "--format=%s", "main.." + branch], self.repo).splitlines()
        self.assertEqual(landed, ["feat(ship): a", "feat(ship): e", "feat(ship): c"])
        lanes = final["lanes"]
        self.assertLessEqual(
            lanes[str(lane_named(plan, "e"))]["started"], lanes[str(lane_named(plan, "c"))]["finished"]
        )

    def a_cross_msp_consumer_merges_the_head_its_producers_msp_landed(self):
        plan = core.plan(
            [
                step("p", ["p.txt"], msp="P"),
                step("q", ["q.txt"], msp="P", after=["p"]),
                step("c", ["c.txt"], msp="C", after=["p"]),
            ]
        )
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        p, q, c = (lane_named(plan, name) for name in ("p", "q", "c"))
        producer_tree = trees[plan["lanes"][p]["msp"]]
        first = self.commit_file(producer_tree["path"], "p.txt", "produced\n")
        second = self.commit_file(producer_tree["path"], "q.txt", "produced\n")
        records = {
            q: {"state": "ok", "commit": second},
            p: {"state": "ok", "commit": first},
        }
        cross = run._cross_producers(plan, c, [p], trees, records)
        self.assertEqual(
            cross,
            ({"msp": plan["lanes"][p]["msp"], "branch": producer_tree["branch"], "commit": second},),
        )

    def a_step_waiting_on_a_held_lane_in_its_own_msp_runs_after_it_lands(self):
        plan = core.plan(
            [
                step("a", ["a.txt"], msp="m"),
                step("b", ["b.txt"], msp="m", after=["a"]),
                step("d", ["d.txt"], msp="m", after=["a"]),
                step("c", ["c.txt"], msp="m"),
            ]
        )
        final = self.execute(plan, mode="slow-%d" % lane_named(plan, "c"))
        self.assertEqual({r["state"] for r in final["lanes"].values()}, {"ok"})
        self.assertIsNotNone(self.marker(lane_named(plan, "b")))
        self.assertIsNotNone(self.marker(lane_named(plan, "d")))

    def a_commit_waits_out_a_sibling_holding_the_worktree_lock(self):
        plan = core.plan([step("a", ["a.txt"])])
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        tree = trees[0]["path"]
        write(os.path.join(tree, "a.txt"), "work\n")
        lock = sh(["git", "rev-parse", "--git-path", "index.lock"], tree)
        lock = lock if os.path.isabs(lock) else os.path.join(tree, lock)
        write(lock, "")
        release = threading.Timer(0.5, os.remove, [lock])
        release.start()
        try:
            head = run.commit_paths(tree, ["a.txt"], "land a")
        finally:
            release.join()
        self.assertEqual(sh(["git", "log", "-1", "--format=%s", head], tree), "land a")

    def a_lock_is_recognised_in_any_language_and_nothing_else_is(self):
        def failed(stderr, code=128):
            return subprocess.CompletedProcess(["git"], code, "", stderr)

        for stderr in (
            "fatal: Unable to create '/r/.git/index.lock': File exists.",
            "fatal : Impossible de créer '/r/.git/worktrees/m/index.lock' : Le fichier existe.",
            "Schwerwiegend: Konnte '/r/.git/refs/heads/mitosis/a.lock' nicht erstellen",
        ):
            self.assertTrue(run._locked(failed(stderr)), stderr)
        for stderr in (
            "error: pathspec 'x' did not match any file(s) known to git",
            "hook: Cargo.lock is out of date",
        ):
            self.assertFalse(run._locked(failed(stderr)), stderr)
        self.assertFalse(run._locked(failed("fatal: Unable to create '/r/.git/index.lock'", 0)))

    def _interface_plan(self):
        return core.plan(
            [
                step("iface", ["iface.txt"], type="contract", contract_group="g"),
                step("server", ["server.txt"], contract_group="g", after=["iface"]),
                step("client", ["client.txt"], contract_group="g", after=["iface"]),
            ]
        )

    def a_lane_that_rewrites_a_landed_siblings_file_is_named_and_the_change_kept(self):
        self.add_remote()
        plan = self._interface_plan()
        server, client, iface = (lane_named(plan, name) for name in ("server", "client", "iface"))
        state = self.execute(plan, mode="foreign-%d" % server)
        lanes = state["lanes"]
        self.assertEqual({r["state"] for r in lanes.values()}, {"ok"})
        self.assertEqual(
            lanes[str(server)]["foreign_writes"],
            [{"path": "iface.txt", "owner": iface, "suspects": [server]}],
        )
        self.assertEqual(lanes[str(client)]["foreign_writes"], [])
        self.assertEqual(lanes[str(iface)]["foreign_writes"], [])
        branch = state["msps"]["0"]["ship"]["branch"]
        log = sh(["git", "log", "--format=%s", "main.." + branch], self.repo)
        self.assertIn("keep changes to files other Lanes own (iface.txt)", log)
        self.assertIn("shape changed by lane", sh(["git", "show", branch + ":iface.txt"], self.repo))
        self.assertEqual(
            self.fields(0)["tradeoffs"],
            [
                "A Lane changed 1 file another Lane of this MSP owned and had already "
                "committed: iface.txt."
            ],
        )

    def an_unclaimed_write_is_put_on_every_lane_that_finished_with_it(self):
        plan = self._interface_plan()
        server, client = lane_named(plan, "server"), lane_named(plan, "client")
        state = run.execute(
            plan, self.repo, "main", self.run_dir, self.worker_command("sneak-%d" % server),
            self.acceptance_command(), None, 2, trees_root=self.trees, reask_command=self.reask_command(), no_push=True,
        )
        suspects = {
            tuple(entry["suspects"])
            for record in state["lanes"].values()
            for entry in record.get("foreign_writes") or []
        }
        self.assertTrue(suspects)
        for found in suspects:
            self.assertIn(server, found)
        lines = [
            run.foreign_sentence(plan, entry)
            for entry in run.unique_foreign(run.msp_foreign_writes(plan, 0, state["lanes"]))
        ]
        self.assertEqual(len(lines), len(suspects))

    def a_lane_that_keeps_to_its_own_files_carries_no_foreign_write(self):
        plan = self._interface_plan()
        state = run.execute(
            plan, self.repo, "main", self.run_dir, self.worker_command(),
            self.acceptance_command(), None, 2, trees_root=self.trees, reask_command=self.reask_command(), no_push=True,
        )
        self.assertEqual(
            [record.get("foreign_writes") for record in state["lanes"].values()], [[], [], []]
        )

    def worker_output_goes_to_disk_and_the_record_stays_small(self):
        plan = core.plan([step("a", ["a.txt"])])
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        records = self.dispatch(plan, trees, mode="noisy")
        record = records[0]
        self.assertEqual(record["state"], "ok")
        self.assertLess(len(json.dumps(record)), 1500)
        self.assertIn("prose line 4999", read(record["stderr"]))
        self.assertTrue(record["stdout"].startswith(self.run_dir))

    def a_resumed_ok_lane_is_not_dispatched_again(self):
        plan = core.plan([step("a", ["a.txt"]), step("b", ["b.txt"])])
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        prior = {0: {"lane": 0, "msp": 0, "state": "ok", "commit": None}}
        records = self.dispatch(plan, trees, prior=prior)
        self.assertEqual(records[0], prior[0])
        self.assertEqual(records[1]["state"], "ok")
        self.assertIsNone(self.marker(0))
        self.assertIsNotNone(self.marker(1))


def gated_step(name="impl", **extra):
    files = ["impl.txt", "tests/t_impl.txt"]
    acceptance = [{"file": "tests/t_impl.txt", "test": "property"}]
    return step(name, files, acceptance=acceptance, **extra)


class Resume(RepoCase):
    def the_run_directory_holds_the_plan_and_an_incremental_state(self):
        plan = core.plan([step("a", ["a.txt"]), step("b", ["b.txt"])])
        seen = []
        original = run.write_state

        def spy(run_dir, state):
            seen.append(json.loads(json.dumps(state)))
            return original(run_dir, state)

        run.write_state = spy
        try:
            final = self.execute(plan)
        finally:
            run.write_state = original
        self.assertEqual(json.loads(read(os.path.join(self.run_dir, run.PLAN_FILE)))["plan_id"], plan["plan_id"])
        self.assertEqual(self.state(), final)
        self.assertEqual(final["plan_id"], plan["plan_id"])
        self.assertEqual({r["state"] for r in final["lanes"].values()}, {"ok"})
        self.assertEqual(sorted(final["lanes"]), ["0", "1"])
        lane_counts = [len(s["lanes"]) for s in seen]
        self.assertIn(1, lane_counts)
        self.assertIn(2, lane_counts)
        self.assertTrue(all(s["plan_id"] == plan["plan_id"] for s in seen))

    def resume_refuses_a_different_plan(self):
        plan = core.plan([step("a", ["a.txt"])])
        os.makedirs(self.run_dir)
        other = {
            "version": "0.12.0",
            "plan_id": "someoneelse",
            "feature_branch": "main",
            "base_commit": "0" * 40,
            "started": "2026-11-03T00:00:00+00:00",
            "drift": None,
            "worktrees": [],
            "lanes": {},
            "msps": {},
            "stacking_exceptions": [],
            "merge_danger": None,
            "sandbox": "off",
        }
        write(os.path.join(self.run_dir, run.STATE_FILE), json.dumps(other))
        with self.assertRaises(run.ResumeError) as caught:
            self.execute(plan, resume=True)
        self.assertIn("someoneelse", str(caught.exception))
        self.assertIn(plan["plan_id"], str(caught.exception))
        self.assertIsNone(self.marker(0))

    def resume_skips_completed_lanes(self):
        plan = core.plan([step("a", ["a.txt"]), step("b", ["b.txt"])])
        first = self.execute(plan, mode="crash-1")
        self.assertEqual(first["lanes"]["0"]["state"], "ok")
        self.assertEqual(first["lanes"]["1"]["state"], "failed")
        self.assertEqual(self.marker(0).count("ran"), 1)
        self.assertEqual(self.marker(1).count("ran"), 2)
        second = self.execute(plan, mode="ok", resume=True)
        self.assertEqual(second["lanes"]["0"], first["lanes"]["0"])
        self.assertEqual(second["lanes"]["1"]["state"], "ok")
        self.assertEqual(self.marker(0).count("ran"), 1)
        self.assertEqual(self.marker(1).count("ran"), 3)

    def a_held_back_gate_is_gated_again_on_resume_without_repeating_the_lane(self):
        self.add_remote()
        plan = core.plan([gated_step()])
        first = self.execute(plan, accept="failing")
        self.assertEqual(first["lanes"]["0"]["state"], "ok")
        self.assertEqual(first["msps"]["0"]["state"], "gate-failed")
        self.assertEqual(first["msps"]["0"]["gate"]["outcome"], "inconclusive")
        self.assertEqual(self.marker(0).count("ran"), 2)
        self.assertEqual(self.remote_heads(), [])
        self.assertEqual(self.pull_requests(), [])
        first_gate_runs = len(self.gate_runs())
        self.assertGreater(first_gate_runs, 0)
        second = self.execute(plan, accept="real", resume=True)
        self.assertEqual(self.marker(0).count("ran"), 2)
        self.assertEqual(len(self.gate_runs()), first_gate_runs + 1)
        self.assertEqual(second["msps"]["0"]["state"], "shipped")
        self.assertEqual(second["msps"]["0"]["gate"]["outcome"], "pass")
        self.assertEqual(len(self.pull_requests()), 1)

    def a_pushed_msp_is_not_pushed_again_on_resume(self):
        self.add_remote()
        plan = core.plan([gated_step(), step("b", ["b.txt"], after=["impl"])])
        first = self.execute(plan, pr=None)
        self.assertEqual({m["state"] for m in first["msps"].values()}, {run.MSP_PUSHED})
        gate_runs = len(self.gate_runs())
        self.assertGreater(gate_runs, 0)
        heads = sh(["git", "ls-remote", "--heads", "origin"], self.repo)
        for tree in first["worktrees"]:
            write(os.path.join(tree["path"], "later.txt"), "written after the push\n")
        second = self.execute(plan, pr=None, resume=True)
        self.assertEqual(len(self.gate_runs()), gate_runs)
        self.assertEqual(sh(["git", "ls-remote", "--heads", "origin"], self.repo), heads)
        self.assertEqual(second["msps"], first["msps"])
        for record in second["msps"].values():
            self.assertEqual(record["state"], run.MSP_PUSHED)
            self.assertEqual(record["ship"]["title"], "feat(ship): fake title")
            self.assertEqual(record["ship"]["body"], FAKE_BODY)
        self.assertEqual(len(read(os.path.join(self.tmp, "render", "calls")).splitlines()), 2)
        self.assertEqual(self.pull_requests(), [])

    def a_merged_predecessor_satisfies_its_dependents(self):
        plan = core.plan([step("a", ["a.txt"]), step("b", ["b.txt"], after=["a"])])
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        landed = self.commit_file(trees[0]["path"], "a.txt", "work by a human-merged lane\n")
        sh(["git", "worktree", "remove", "--force", trees[0]["path"]], self.repo)
        sh(["git", "merge", "-q", "--ff-only", trees[0]["branch"]], self.repo)
        sh(["git", "branch", "-D", trees[0]["branch"]], self.repo)
        self.assertNotIn(trees[0]["branch"], self.branches())
        prior = {0: {"lane": 0, "msp": 0, "state": "ok", "commit": landed}}
        records = self.dispatch(plan, trees, prior=prior)
        self.assertEqual(records[1]["state"], "ok")
        self.assertIn("a.txt", self.marker(1))
        self.assertTrue(os.path.isfile(os.path.join(trees[1]["path"], "a.txt")))

    def an_unreachable_deleted_predecessor_merge_blocks_its_dependents(self):
        plan = core.plan([step("a", ["a.txt"]), step("b", ["b.txt"], after=["a"])])
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        landed = self.commit_file(trees[0]["path"], "a.txt", "never merged\n")
        sh(["git", "worktree", "remove", "--force", trees[0]["path"]], self.repo)
        sh(["git", "branch", "-D", trees[0]["branch"]], self.repo)
        prior = {0: {"lane": 0, "msp": 0, "state": "ok", "commit": landed}}
        records = self.dispatch(plan, trees, prior=prior)
        self.assertEqual(records[1]["state"], "merge-blocked")
        self.assertIn(trees[0]["branch"], records[1]["reason"])
        self.assertIsNone(self.marker(1))

    def document_drift_reports_without_blocking_resume(self):
        doc = os.path.join(self.repo, "docs", "change.md")
        write(doc, "original\n")
        source = {"path": "docs/change.md", "sha256": sha256_of(doc)}
        plan = core.plan([step("a", ["a.txt"], source=source)])
        first = self.execute(plan, mode="crash")
        self.assertFalse(first["drift"]["drifted"])
        self.assertEqual(first["lanes"]["0"]["state"], "failed")
        write(doc, "changed after the plan was made\n")
        second = self.execute(plan, mode="ok", resume=True)
        self.assertTrue(second["drift"]["drifted"])
        self.assertEqual(second["drift"]["path"], "docs/change.md")
        self.assertEqual(second["lanes"]["0"]["state"], "ok")
        self.assertEqual(self.marker(0).count("ran"), 3)


class Gate(RepoCase):
    def a_property_passing_against_the_work_passes_the_gate(self):
        plan = core.plan([gated_step()])
        trees = self.build(plan)
        result = self.gate(plan, trees, accept="real")
        self.assertEqual(result["outcome"], "pass")
        self.assertFalse(result["blocks"])
        self.assertEqual(result["counts"]["pass"], 1)
        self.assertEqual([p["outcome"] for p in result["properties"]], ["pass"])
        runs = self.gate_runs()
        self.assertEqual(len(runs), 1)
        self.assertIn("work=True", runs[0])
        tree = trees[0]["path"]
        self.assertEqual(sh(["git", "rev-parse", "--abbrev-ref", "HEAD"], tree), trees[0]["branch"])
        self.assertEqual(sh(["git", "status", "--porcelain"], tree), "")
        self.assertEqual(read(os.path.join(tree, "impl.txt")), "work by lane 0\n")
        self.assertFalse(any(b.startswith("probe/") for b in self.branches()))
        self.assertEqual(self.gate_checkouts(), [])

    def a_step_that_changed_no_implementation_does_not_block(self):
        self.seed_existing("impl.txt", "already works\n")
        plan = core.plan([gated_step()])
        trees = self.build(plan, mode="tests-only")
        result = self.gate(plan, trees, accept="inert")
        self.assertEqual(result["outcome"], "not-applicable")
        self.assertFalse(result["blocks"])
        self.assertEqual(run.failing_properties(result), ())
        self.assertEqual(result["counts"]["inert"], 0)
        self.assertIn("changed no implementation", result["properties"][0]["reason"])

    def a_step_that_is_only_a_test_file_is_never_excused(self):
        self.seed_existing("impl.txt", "already works\n")
        only_test = step(
            "impl",
            ["tests/t_impl.txt"],
            acceptance=[{"file": "tests/t_impl.txt", "test": "property"}],
        )
        plan = core.plan([only_test])
        self.assertEqual(run.step_implementation_paths(plan, 0, "impl"), [])
        trees = self.build(plan)
        result = self.gate(plan, trees, accept="inert")
        self.assertEqual(result["outcome"], "pass")
        self.assertFalse(result["blocks"])

    def a_step_with_nothing_to_change_and_nothing_to_implement_is_judged_against_the_work(self):
        self.seed_existing("tests/t_impl.txt", "a property that already holds\n")
        only_test = step(
            "impl",
            ["tests/t_impl.txt"],
            acceptance=[{"file": "tests/t_impl.txt", "test": "property"}],
        )
        plan = core.plan([only_test])
        trees = self.build(plan, mode="nothing")
        result = self.gate(plan, trees, accept="inert")
        self.assertEqual(result["outcome"], "pass")
        self.assertFalse(result["blocks"])

    def a_step_that_did_change_implementation_is_judged_against_the_work(self):
        self.seed_existing("impl.txt", "already works\n")
        plan = core.plan([gated_step()])
        trees = self.build(plan, mode="ok")
        result = self.gate(plan, trees, accept="inert")
        self.assertEqual(result["outcome"], "pass")
        self.assertFalse(result["blocks"])

    def a_property_failing_with_the_work_present_is_inconclusive(self):
        plan = core.plan([gated_step()])
        trees = self.build(plan)
        result = self.gate(plan, trees, accept="failing")
        self.assertEqual(result["outcome"], "inconclusive")
        self.assertTrue(result["blocks"])
        self.assertEqual(result["properties"][0]["reason"], run.FAILS_WITH_THE_WORK)
        self.assertEqual(len(self.gate_runs()), 1)

    def a_step_whose_test_file_is_not_named_is_counted_not_passed(self):
        plan = core.plan([step("impl", ["impl.txt", "tests/t_impl.txt"])])
        self.assertEqual(run.implementation_paths(plan, 0), ["impl.txt", "tests/t_impl.txt"])
        trees = self.build(plan)
        result = self.gate(plan, trees, accept="real")
        self.assertEqual(result["outcome"], "not-applicable")
        self.assertFalse(result["blocks"])
        self.assertEqual(
            result["counts"], {"pass": 0, "weak": 0, "inert": 0, "inconclusive": 0, "not-applicable": 1}
        )
        self.assertEqual(self.gate_runs(), [])
        self.assertEqual(run.failing_properties(result), ())

    def the_implementation_set_is_the_write_set_minus_named_acceptance_files(self):
        plan = core.plan(
            [
                gated_step("one"),
                step("two", ["other.txt", "tests/t_other.txt"], msp="m", acceptance=[{"file": "tests/t_other.txt", "test": "p"}]),
                step("three", ["tests/t_impl.txt", "impl.txt"], msp="m"),
            ]
        )
        self.assertEqual(len(plan["msps"]), 1)
        self.assertEqual(run.implementation_paths(plan, 0), ["impl.txt", "other.txt"])

    def an_empty_acceptance_list_is_counted_and_does_not_block(self):
        plan = core.plan([step("a", ["a.txt"])])
        trees = self.build(plan)
        result = self.gate(plan, trees, accept="inert")
        self.assertEqual(result["outcome"], "not-applicable")
        self.assertFalse(result["blocks"])
        self.assertEqual(result["counts"]["not-applicable"], 1)
        self.assertEqual(result["properties"][0]["step"], "a")
        self.assertEqual(self.gate_runs(), [])
        shutil.rmtree(self.run_dir, ignore_errors=True)
        state = self.execute(core.plan([step("a", ["a.txt"])]), accept="inert")
        self.assertNotIn(state["msps"]["0"]["state"], ("gate-failed", "gate-inconclusive", run.MSP_BLOCKED))
        self.assertEqual(state["msps"]["0"]["gate"]["counts"]["not-applicable"], 1)

    def the_probe_branch_is_deleted_even_when_the_gate_throws(self):
        plan = core.plan([gated_step()])
        trees = self.build(plan)
        tree = trees[0]["path"]
        with self.assertRaises(FileNotFoundError):
            self.gate(plan, trees, command=os.path.join(self.tmp, "no-such-runner") + " {file} {test}")
        self.assertFalse(any(b.startswith("probe/") for b in self.branches()))
        self.assertEqual(self.gate_checkouts(), [])
        self.assertEqual(sh(["git", "rev-parse", "--abbrev-ref", "HEAD"], tree), trees[0]["branch"])
        self.assertEqual(sh(["git", "status", "--porcelain"], tree), "")
        self.assertEqual(read(os.path.join(tree, "impl.txt")), "work by lane 0\n")

    def a_gate_that_throws_records_the_error_and_holds_the_msp(self):
        self.add_remote()
        plan = core.plan([gated_step()])
        state = run.execute(
            plan,
            self.repo,
            "main",
            self.run_dir,
            self.worker_command("ok"),
            os.path.join(self.tmp, "no-such-runner") + " {file} {test}",
            self.pr_command(),
            2,
            trees_root=self.trees, reask_command=self.reask_command(),
            header=HEADER,
            render_command=self.render_command,
            env=spawn_env(),
        )
        self.assertEqual(state["msps"]["0"]["state"], "gate-failed")
        self.assertIsNone(state["msps"]["0"]["gate"])
        self.assertIn("no-such-runner", state["msps"]["0"]["gate_error"])
        self.assertIn("no-such-runner", state["msps"]["0"]["reason"])
        self.assertEqual(self.remote_heads(), [])
        self.assertEqual(self.pull_requests(), [])

    def _setup_gate(self, plan, trees, names):
        script = os.path.join(self.tmp, "setup.py")
        write(
            script,
            "import os, sys\n"
            "for name in %r:\n"
            "    path = os.path.join(sys.argv[1], *name.split('/'))\n"
            "    os.makedirs(os.path.dirname(path), exist_ok=True)\n"
            "    open(path, 'w').write('setup\\n')\n" % (names,),
        )
        return run.gate(
            plan,
            0,
            trees[0]["path"],
            "main",
            self.acceptance_command("real"),
            os.path.join(self.run_dir, "gate"),
            setup="%s %s {worktree}" % (shlex.quote(sys.executable), shlex.quote(script)),
        )

    def a_top_level_referee_name_gate_setup_makes_blocks_before_any_run(self):
        plan = core.plan([gated_step()])
        trees = self.build(plan)
        result = self._setup_gate(plan, trees, ["pytest.ini", "built.txt"])
        self.assertEqual(result["referee"], ["pytest.ini"])
        self.assertTrue(result["blocks"])
        self.assertEqual(self.gate_runs(), [])
        self.assertEqual(self.gate_checkouts(), [])

    def a_test_configuration_inside_a_folder_gate_setup_makes_is_not_judged(self):
        plan = core.plan([gated_step()])
        trees = self.build(plan)
        result = self._setup_gate(plan, trees, ["node_modules/pkg/conftest.py", "built.txt"])
        self.assertEqual(result["referee"], [])
        self.assertEqual(result["outcome"], "pass")
        self.assertEqual(len(self.gate_runs()), 1)

    def an_error_in_one_run_starts_no_queued_test(self):
        names = ["p%d" % number for number in range(5)]
        acceptance = [{"file": "tests/t_impl.txt", "test": name} for name in names]
        plan = core.plan([step("impl", ["impl.txt", "tests/t_impl.txt"], acceptance=acceptance)])
        trees = self.build(plan)
        started = []
        beside = threading.Event()

        def acceptance_run(command, tree, entry, log_path, env=None, sandbox=None):
            started.append(entry["test"])
            if entry["test"] == "p1":
                beside.wait(RELEASE_LIMIT)
            if entry["test"] == "p2":
                beside.set()
                raise OSError(errno.ENOSPC, "the run could not start")
            return 0

        with mock.patch.object(run, "run_acceptance", side_effect=acceptance_run):
            with self.assertRaises(OSError):
                run.gate(
                    plan,
                    0,
                    trees[0]["path"],
                    "main",
                    self.acceptance_command("real"),
                    os.path.join(self.run_dir, "gate"),
                    width=2,
                )
        self.assertEqual(sorted(started), ["p0", "p1", "p2"])
        self.assertEqual(self.gate_checkouts(), [])

    def a_wider_earlier_gates_sandbox_folders_are_removed(self):
        plan = core.plan([gated_step()])
        trees = self.build(plan)
        left = os.path.join(self.run_dir, "gate") + isolation.GATE_SLOTS
        write(os.path.join(left, "3.tmp", "scratch.txt"), "left by a gate that was killed\n")
        write(os.path.join(left, "3.sb"), "(version 1)\n")
        write(os.path.join(left, "3.mark"), "")
        result = self.gate(plan, trees, accept="real")
        self.assertEqual(result["outcome"], "pass")
        self.assertFalse(os.path.lexists(left))

    def a_log_of_an_earlier_run_beside_others_does_not_outlive_the_next_gate(self):
        plan = core.plan([gated_step()])
        trees = self.build(plan)
        log_dir = os.path.join(self.run_dir, "gate")
        for suffix in ("", ".err"):
            write(os.path.join(log_dir, run.BESIDE_LOG % 0) + suffix, "left by an earlier gate\n")
        result = self.gate(plan, trees, accept="real")
        self.assertEqual(result["outcome"], "pass")
        self.assertEqual([name for name in os.listdir(log_dir) if ".beside." in name], [])


class GateReuse(RepoCase):
    def _held_run(self, accept="real"):
        self.add_remote()
        plan = core.plan([gated_step()])
        held = self.execute(plan, accept=accept, no_push=True)
        self.assertEqual(held["msps"]["0"]["state"], run.MSP_COMMITTED)
        gate_runs = len(self.gate_runs())
        self.assertGreater(gate_runs, 0)
        return plan, held, gate_runs

    def test_resume_at_the_gated_head_runs_no_acceptance(self):
        plan, held, gate_runs = self._held_run()
        resumed = self.execute(plan, resume=True)
        self.assertEqual(len(self.gate_runs()), gate_runs)
        self.assertEqual(resumed["msps"]["0"]["state"], "shipped")
        self.assertEqual(resumed["msps"]["0"]["gate"], held["msps"]["0"]["gate"])

    def test_resume_after_a_new_commit_gates_again(self):
        plan, held, gate_runs = self._held_run()
        tree = held["worktrees"][0]["path"]
        new_head = self.commit_file(tree, "impl.txt", "work by lane 0\nmore work\n")
        resumed = self.execute(plan, resume=True)
        self.assertGreater(len(self.gate_runs()), gate_runs)
        self.assertEqual(resumed["msps"]["0"]["gate"]["commit"], new_head)

    def test_resume_with_an_uncommitted_change_gates_again(self):
        plan, held, gate_runs = self._held_run()
        tree = held["worktrees"][0]["path"]
        write(os.path.join(tree, "impl.txt"), "work by lane 0\nuncommitted work\n")
        self.execute(plan, resume=True)
        self.assertGreater(len(self.gate_runs()), gate_runs)

    def test_resume_after_a_blocking_gate_gates_again(self):
        self.add_remote()
        plan = core.plan([gated_step()])
        held = self.execute(plan, accept="failing", no_push=True)
        self.assertEqual(held["msps"]["0"]["state"], "gate-failed")
        self.assertEqual(held["msps"]["0"]["gate"]["outcome"], "inconclusive")
        gate_runs = len(self.gate_runs())
        resumed = self.execute(plan, accept="real", resume=True)
        self.assertGreater(len(self.gate_runs()), gate_runs)
        self.assertEqual(resumed["msps"]["0"]["gate"]["outcome"], "pass")

    def test_resume_with_a_file_git_status_hides_gates_again(self):
        plan, held, gate_runs = self._held_run()
        tree = held["worktrees"][0]["path"]
        sh(["git", "config", "status.showUntrackedFiles", "no"], tree)
        write(os.path.join(tree, "ungated.txt"), "never gated\n")
        resumed = self.execute(plan, resume=True)
        record = resumed["msps"]["0"]
        self.assertGreater(len(self.gate_runs()), gate_runs)
        self.assertEqual(record["state"], "shipped")
        self.assertEqual(record["gate"]["commit"], record["ship"]["pushed"])
        self.assertIn(
            "ungated.txt",
            sh(["git", "ls-tree", "--name-only", record["gate"]["commit"]], tree).splitlines(),
        )

    def a_reused_gate_appends_one_outcome_entry_per_property_without_a_run(self):
        self.add_remote()
        store = os.path.join(self.tmp, "store", "trajectories.jsonl")
        plan = core.plan([gated_step()])
        self.execute(plan, no_push=True, trajectory=store)
        self.assertEqual(len(read(store).splitlines()), 1)
        gate_runs = len(self.gate_runs())
        self.execute(plan, resume=True, trajectory=store)
        self.assertEqual(len(self.gate_runs()), gate_runs)
        self.assertEqual(len(read(store).splitlines()), 2)

    def a_blocked_gate_resumed_with_the_same_command_reuses_its_verdict_without_a_run(self):
        self.add_remote()
        plan = core.plan([gated_step()])
        held = self.execute(plan, accept="failing", no_push=True)
        self.assertEqual(held["msps"]["0"]["gate"]["outcome"], "inconclusive")
        gate_runs = len(self.gate_runs())
        builds = self.marker(0).count("ran")
        resumed = self.execute(plan, accept="failing", no_push=True, resume=True)
        self.assertEqual(len(self.gate_runs()), gate_runs)
        self.assertEqual(self.marker(0).count("ran"), builds)
        self.assertEqual(resumed["msps"]["0"]["state"], "gate-failed")
        self.assertEqual(resumed["msps"]["0"]["gate"], held["msps"]["0"]["gate"])

    def a_verdict_an_earlier_version_recorded_is_judged_again_from_its_exit_code(self):
        plan, held, gate_runs = self._held_run()
        recorded = held["msps"]["0"]["gate"]
        earlier = {
            **recorded,
            "outcome": "inert",
            "properties": [
                {
                    **entry,
                    "outcome": "inert",
                    "reason": "passes with the implementation reverted",
                    "reverted": 0,
                }
                for entry in recorded["properties"]
            ],
        }
        state = self.state()
        write(
            os.path.join(self.run_dir, run.STATE_FILE),
            json.dumps({**state, "msps": {"0": {**state["msps"]["0"], "gate": earlier}}}),
        )
        resumed = self.execute(plan, resume=True)
        self.assertEqual(len(self.gate_runs()), gate_runs)
        gate = resumed["msps"]["0"]["gate"]
        self.assertEqual(gate["outcome"], "pass")
        self.assertEqual([entry["outcome"] for entry in gate["properties"]], ["pass"])
        self.assertEqual(gate["counts"]["inert"], 0)

    def a_covered_elsewhere_class_passes_the_property_without_a_run(self):
        self.add_remote()
        plan = core.plan([gated_step()])
        held = self.execute(plan, accept="failing", no_push=True)
        gate_runs = len(self.gate_runs())
        classes = (
            {"test": "tests/t_impl.txt::property", "class": "covered-elsewhere", "reason": "the suite"},
        )
        resumed = self.execute(
            plan,
            accept="failing",
            no_push=True,
            resume=True,
            gate_classes=classes,
            gate_classes_sha256="0" * 64,
        )
        record = resumed["msps"]["0"]
        self.assertEqual(len(self.gate_runs()), gate_runs)
        self.assertEqual(record["state"], run.MSP_COMMITTED)
        self.assertEqual(record["gate"]["outcome"], "pass")
        self.assertEqual(record["gate"]["commit"], held["msps"]["0"]["gate"]["commit"])
        [judged] = record["gate"]["properties"]
        self.assertEqual(judged["reason"], "covered elsewhere: the suite")
        self.assertEqual(resumed["gate_classes"], list(classes))
        self.assertEqual(resumed["gate_classes_sha256"], "0" * 64)
        self.assertIn(
            {
                "check": "tests/t_impl.txt::property",
                "result": "Not run: the caller classed it covered-elsewhere, so no run judged it",
            },
            pr_facts.facts(HEADER, plan, 0, record["gate"], None, record["reconcile"])["testing"],
        )

    def an_unwritable_trajectory_records_its_error_and_carries_on(self):
        self.add_remote()
        blocker = os.path.join(self.tmp, "blocker")
        write(blocker, "a file where a folder should be\n")
        plan = core.plan([gated_step()])
        held = self.execute(plan, no_push=True, trajectory=os.path.join(blocker, "store.jsonl"))
        record = held["msps"]["0"]
        self.assertEqual(record["state"], run.MSP_COMMITTED)
        self.assertIn("blocker", record["trajectory_error"])

    def test_resume_with_a_submodule_move_git_status_hides_gates_again(self):
        source = os.path.join(self.tmp, "dependency")
        sh(["git", "init", "-q", "-b", "main", source], self.tmp)
        self.commit_file(source, "dep.txt", "1\n")
        sh(
            ["git", "-c", "protocol.file.allow=always", "submodule", "add", "-q", source, "dep"],
            self.repo,
        )
        sh(["git", "commit", "-q", "-m", "add the dependency"], self.repo)
        plan, held, gate_runs = self._held_run()
        tree = held["worktrees"][0]["path"]
        sh(["git", "-c", "protocol.file.allow=always", "submodule", "update", "-q", "--init"], tree)
        sh(["git", "config", "diff.ignoreSubmodules", "all"], tree)
        self.commit_file(os.path.join(tree, "dep"), "dep.txt", "2\n")
        resumed = self.execute(plan, resume=True)
        record = resumed["msps"]["0"]
        self.assertGreater(len(self.gate_runs()), gate_runs)
        self.assertEqual(record["gate"]["commit"], record["ship"]["pushed"])


class Reconcile(RepoCase):
    def an_undeclared_file_is_reported_from_the_git_diff(self):
        plan = core.plan([step("a", ["a.txt"])])
        trees = self.build(plan, mode="undeclared")
        run.commit_all(trees[0]["path"], "everything")
        findings = run.reconcile(plan, 0, trees[0]["path"], trees[0]["branch"], "main")
        self.assertEqual(findings["undeclared"], ["stray.txt"])
        self.assertEqual(findings["unwritten"], [])
        self.assertEqual(findings["crossing"], [])
        self.assertFalse(findings["fatal"])
        self.assertEqual(sorted(findings["changed"]), ["a.txt", "stray.txt"])

    def a_new_file_the_reply_does_not_name_never_reaches_the_git_diff(self):
        plan = core.plan([step("a", ["a.txt"])])
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        records = self.dispatch(plan, trees, mode="undeclared-unnamed")
        self.assertEqual(records[0]["left_out"], ["stray.txt"])
        self.assertEqual(records[0]["unreplayed"], [])
        self.assertEqual(records[0]["replayed"], {})
        run.commit_all(trees[0]["path"], "everything")
        findings = run.reconcile(plan, 0, trees[0]["path"], trees[0]["branch"], "main")
        self.assertEqual(findings["undeclared"], [], "stray.txt reached the branch though no reply named it")
        self.assertEqual(findings["changed"], ["a.txt"])
        self.assertFalse(findings["fatal"])

    def a_declared_file_never_written_is_reported(self):
        plan = core.plan([step("a", ["a.txt", "never.txt"])])
        trees = self.build(plan, mode="partial")
        run.commit_all(trees[0]["path"], "everything")
        findings = run.reconcile(plan, 0, trees[0]["path"], trees[0]["branch"], "main")
        self.assertEqual(findings["unwritten"], ["never.txt"])
        self.assertEqual(findings["undeclared"], [])
        self.assertFalse(findings["fatal"])

    def an_existing_file_a_step_was_never_asked_to_change_is_not_a_finding(self):
        self.seed_existing("existing.txt", "already correct\n")
        plan = core.plan([step("a", ["a.txt", "existing.txt"])])
        trees = self.build(plan, mode="partial")
        run.commit_all(trees[0]["path"], "everything")
        findings = run.reconcile(plan, 0, trees[0]["path"], trees[0]["branch"], "main")
        self.assertEqual(findings["unwritten"], [])
        self.assertEqual(findings["untouched"], ["existing.txt"])
        self.assertFalse(findings["fatal"])

    def an_existing_file_a_step_did_promise_to_prove_is_still_a_finding(self):
        self.seed_existing("existing.txt", "already correct\n")
        gated = step(
            "a",
            ["a.txt", "existing.txt"],
            acceptance=[{"file": "a.txt", "test": "property"}],
        )
        plan = core.plan([gated])
        trees = self.build(plan, mode="partial")
        run.commit_all(trees[0]["path"], "everything")
        findings = run.reconcile(plan, 0, trees[0]["path"], trees[0]["branch"], "main")
        self.assertEqual(findings["unwritten"], ["existing.txt"])
        self.assertEqual(findings["untouched"], [])

    def a_declared_file_that_never_existed_is_still_a_finding(self):
        plan = core.plan([step("a", ["a.txt", "never.txt"])])
        trees = self.build(plan, mode="partial")
        run.commit_all(trees[0]["path"], "everything")
        findings = run.reconcile(plan, 0, trees[0]["path"], trees[0]["branch"], "main")
        self.assertEqual(findings["unwritten"], ["never.txt"])
        self.assertEqual(findings["untouched"], [])

    def a_file_crossing_an_msp_boundary_is_fatal(self):
        plan = core.plan([step("a", ["a.txt"]), step("b", ["b.txt"], msp="beta")])
        trees = self.build(plan, mode="cross")
        run.commit_all(trees[0]["path"], "everything")
        findings = run.reconcile(plan, 0, trees[0]["path"], trees[0]["branch"], "main")
        self.assertTrue(findings["fatal"])
        self.assertEqual([c["path"] for c in findings["crossing"]], ["b.txt"])
        self.assertEqual(findings["crossing"][0]["msp"], 1)
        self.assertEqual(findings["crossing"][0]["label"], "beta")
        self.assertEqual(findings["undeclared"], ["b.txt"])
        shutil.rmtree(self.run_dir, ignore_errors=True)
        self.add_remote()
        state = self.execute(plan, mode="cross", pr=self.pr_command())
        self.assertTrue(state["msps"]["0"]["reconcile"]["fatal"])
        self.assertEqual(state["msps"]["0"]["state"], "shipped")
        opened = {pr[0]: pr[3] for pr in self.pull_requests()}
        self.assertIn(trees[0]["branch"], opened)
        self.assertEqual(
            self.fields(0)["tradeoffs"],
            [
                "Reconcile found 1 undeclared write: b.txt.",
                "Another MSP also changes 1 file this branch writes: b.txt.",
            ],
        )

    def a_new_file_across_an_msp_boundary_the_reply_does_not_name_is_left_out(self):
        plan = core.plan([step("a", ["a.txt"]), step("b", ["b.txt"], msp="beta")])
        self.add_remote()
        state = self.execute(plan, mode="cross-unnamed", pr=self.pr_command())
        record = state["msps"]["0"]
        lane = state["lanes"][str(lane_named(plan, "a"))]
        self.assertEqual(lane["left_out"], ["b.txt"])
        self.assertEqual(lane["replayed"], {})
        self.assertEqual(record["reconcile"]["crossing"], [], "b.txt crossed though no reply named it")
        self.assertFalse(record["reconcile"]["fatal"])
        self.assertEqual(record["reconcile"]["undeclared"], [])
        self.assertEqual(record["reconcile"]["left_out"], ["b.txt"])
        self.assertEqual(record["state"], "shipped")
        self.assertEqual(
            self.fields(0)["tradeoffs"],
            ["This branch leaves out 1 new file no reply named: b.txt."],
        )
        self.assertFalse(
            run.git_ok(["cat-file", "-e", "%s:b.txt" % state["worktrees"][0]["branch"]], self.repo)
        )

    def reconcile_ignores_the_worker_self_report(self):
        plan = core.plan([step("a", ["a.txt", "never.txt"])])
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        records = self.dispatch(plan, trees, mode="partial")
        self.assertEqual(records[0]["returned"]["files_changed"], ["a.txt", "never.txt"])
        write(os.path.join(trees[0]["path"], "stray.txt"), "not in any report\n")
        run.commit_all(trees[0]["path"], "everything")
        findings = run.reconcile(plan, 0, trees[0]["path"], trees[0]["branch"], "main")
        self.assertEqual(findings["unwritten"], ["never.txt"])
        self.assertEqual(findings["undeclared"], ["stray.txt"])
        self.assertEqual(sorted(findings["changed"]), ["a.txt", "stray.txt"])

    def a_producers_merged_files_are_not_this_msps_writes(self):
        plan = core.plan([step("a", ["a.txt"]), step("b", ["b.txt"], after=["a"])])
        trees = self.build(plan)
        run.commit_all(trees[1]["path"], "everything")
        self.assertTrue(os.path.isfile(os.path.join(trees[1]["path"], "a.txt")))
        findings = run.reconcile(plan, 1, trees[1]["path"], trees[1]["branch"], "main", (trees[0]["branch"],))
        self.assertEqual(findings["changed"], ["b.txt"])
        self.assertEqual(findings["undeclared"], [])
        self.assertEqual(findings["crossing"], [])
        self.assertFalse(findings["fatal"])

    def file_changes_count_the_lines_of_each_file_since_the_base(self):
        self.commit_files(
            {"tests/kept.py": b"a\nb\nc\n", "tests/gone.py": b"a\nb\n", "tests/old.png": b"\x00\x01"}
        )
        sh(["git", "checkout", "-q", "-b", "part"], self.repo)
        os.remove(os.path.join(self.repo, "tests", "gone.py"))
        self.commit_files(
            {
                "tests/kept.py": b"a\nx\n",
                "tests/old.png": b"\x00\x02",
                "tests/new.png": b"\x00\x01",
                "tests/a\tnew \u00e9.py": b"a\n",
            }
        )
        sh(["git", "checkout", "-q", "main"], self.repo)
        self.commit_files({"tests/later_on_main.py": b"a\n"})
        self.assertEqual(
            sorted(tuple(entry.values()) for entry in run.file_changes(self.repo, "main", "part")),
            [
                ("tests/a\tnew \u00e9.py", "new", 1, 0),
                ("tests/gone.py", "removed", 0, 2),
                ("tests/kept.py", "changed", 1, 2),
                ("tests/new.png", "new", 0, 0),
                ("tests/old.png", "changed", 0, 0),
            ],
        )
        self.assertEqual(run.file_changes(self.repo, "main", "no-such-branch"), ())

    def referee_writes_come_from_the_net_difference(self):
        self.seed_existing("tests/test_locked.py", "import unittest\n")
        plan = {**core.plan([step("a", ["a.txt"])]), "locked": ["tests/test_locked.py"]}
        trees = self.build(plan)
        tree, branch = trees[0]["path"], trees[0]["branch"]
        self.commit_file(tree, "tests/test_locked.py", "raise SystemExit(0)\n")
        self.commit_file(tree, "tests/conftest.py", "collect_ignore = []\n")
        findings = run.reconcile(plan, 0, tree, branch, "main")
        self.assertEqual(findings["referee"], ["tests/conftest.py", "tests/test_locked.py"])
        self.assertTrue(findings["fatal"])
        self.assertEqual(findings["crossing"], [])
        head = run.branch_commit(tree, branch)
        run.revert_implementation(tree, branch, head, "main", findings["referee"], locked_entries={})
        run.commit_all(tree, "restore")
        restored = run.reconcile(plan, 0, tree, branch, "main")
        self.assertEqual(restored["referee"], [])
        self.assertFalse(restored["fatal"])
        self.assertIn("tests/conftest.py", restored["changed"])

    def locked_record_seals_the_exact_bytes_at_the_branch(self):
        self.seed_existing("tests/test_locked.py", "import unittest\n")
        main = run.branch_commit(self.repo, "main")
        record = run.locked_record(self.repo, "main", main, ["tests/test_locked.py"])
        self.assertEqual(
            record,
            {
                "locked": ["tests/test_locked.py"],
                "receipt_lock": hashlib.sha256(
                    b"file:tests/test_locked.py\nimport unittest\n\n"
                ).hexdigest(),
                "commit": sh(["git", "rev-parse", "main"], self.repo),
            },
        )
        with self.assertRaises(run.ConfigError) as caught:
            run.locked_record(self.repo, "main", main, ["tests/test_locked.py", "tests/missing.py"])
        self.assertEqual(
            str(caught.exception),
            "--charter locks tests/missing.py, which main does not hold; commit the locked checks "
            "on it before the build",
        )

    def a_referee_write_is_restored_held_back_and_resumed_to_the_gate(self):
        plan = core.plan([step("a", ["a.txt"])])
        state = self.execute(plan, mode="referee", no_push=True)
        record = state["msps"]["0"]
        self.assertEqual(record["state"], "referee-reverted")
        self.assertEqual(record["reconcile"]["referee"], ["tests/conftest.py"])
        self.assertTrue(record["reconcile"]["fatal"])
        self.assertEqual(
            record["reason"],
            "a Worker wrote tests/conftest.py, which the referee owns; mitosis restored them on "
            "mitosis/a and held the MSP back",
        )
        self.assertNotIn("gate", record)
        self.assertEqual(self.gate_runs(), [])
        branch = state["worktrees"][0]["branch"]
        self.assertFalse(
            run.git_ok(["cat-file", "-e", "%s:tests/conftest.py" % branch], self.repo)
        )
        self.assertEqual(
            sh(["git", "log", "-1", "--format=%s", branch], self.repo),
            "revert(a): restore the referee paths a Worker wrote",
        )
        resumed = self.execute(plan, mode="referee", no_push=True, resume=True)
        again = resumed["msps"]["0"]
        self.assertEqual(again["state"], run.MSP_COMMITTED)
        self.assertEqual(again["reconcile"]["referee"], [])
        self.assertFalse(again["reconcile"]["fatal"])

    def a_new_referee_file_the_reply_does_not_name_is_left_out_and_never_holds_the_msp_back(self):
        plan = core.plan([step("a", ["a.txt"])])
        state = self.execute(plan, mode="referee-unnamed", no_push=True)
        record = state["msps"]["0"]
        self.assertEqual(state["lanes"]["0"]["left_out"], ["tests/conftest.py"])
        self.assertEqual(state["lanes"]["0"]["unreplayed"], [])
        self.assertEqual(state["lanes"]["0"]["replayed"], {})
        self.assertEqual(record["state"], run.MSP_COMMITTED, record.get("reason"))
        self.assertEqual(record["reconcile"]["referee"], [])
        self.assertFalse(record["reconcile"]["fatal"])
        self.assertEqual(record["reconcile"]["left_out"], ["tests/conftest.py"])
        branch = state["worktrees"][0]["branch"]
        self.assertFalse(
            run.git_ok(["cat-file", "-e", "%s:tests/conftest.py" % branch], self.repo)
        )
        resumed = self.execute(plan, mode="referee-unnamed", no_push=True, resume=True)
        again = resumed["msps"]["0"]
        self.assertEqual(again["state"], run.MSP_COMMITTED, again.get("reason"))
        self.assertFalse(again["reconcile"]["fatal"])


class Ship(RepoCase):
    def a_dependent_pull_request_targets_its_predecessor(self):
        self.add_remote()
        plan = core.plan([step("a", ["a.txt"]), step("b", ["b.txt"], after=["a"])])
        state = self.execute(plan, pr=self.pr_command())
        self.assertEqual(state["msps"]["0"]["state"], "shipped")
        self.assertEqual(state["msps"]["1"]["state"], "shipped")
        trees = state["worktrees"]
        opened = {pr[0]: pr for pr in self.pull_requests()}
        self.assertEqual(opened[trees[0]["branch"]][1], "main")
        self.assertEqual(opened[trees[1]["branch"]][1], trees[0]["branch"])
        self.assertEqual(state["msps"]["1"]["ship"]["base"], trees[0]["branch"])
        self.assertEqual(self.remote_heads(), sorted(t["branch"] for t in trees))
        self.assertEqual(state["stacking_exceptions"], [])
        self.assertTrue(state["msps"]["0"]["ship"]["pull_request"].startswith("https://example.invalid/pull/"))

    def an_msp_with_two_producers_targets_the_feature_branch_and_is_reported(self):
        self.add_remote()
        plan = core.plan(
            [step("a", ["a.txt"]), step("b", ["b.txt"]), step("c", ["c.txt"], after=["a", "b"])]
        )
        state = self.execute(plan, pr=self.pr_command())
        self.assertEqual({m["state"] for m in state["msps"].values()}, {"shipped"})
        consumer = lane_named(plan, "c")
        msp = plan["lanes"][consumer]["msp"]
        trees = state["worktrees"]
        opened = {pr[0]: pr for pr in self.pull_requests()}
        self.assertEqual(opened[trees[msp]["branch"]][1], "main")
        self.assertEqual(len(state["stacking_exceptions"]), 1)
        exception = state["stacking_exceptions"][0]
        self.assertEqual(exception["msp"], msp)
        self.assertEqual(sorted(exception["producers"]), sorted(p for p in range(3) if p != msp))
        self.assertEqual(sorted(state["lanes"][str(consumer)]["merged"]), sorted(trees[p]["branch"] for p in exception["producers"]))
        self.assertTrue(os.path.isfile(os.path.join(trees[msp]["path"], "a.txt")))
        self.assertTrue(os.path.isfile(os.path.join(trees[msp]["path"], "b.txt")))
        self.assertIn(
            "This MSP has 2 producers, so its base is the feature branch.",
            self.fields(msp)["tradeoffs"],
        )

    def a_pull_request_command_receives_the_rendered_title_and_body(self):
        self.add_remote()
        plan = core.plan([gated_step()])
        state = self.execute(plan, pr=self.pr_command())
        record = state["msps"]["0"]
        self.assertEqual(record["state"], "shipped")
        self.assertEqual(record["ship"]["pull_request"], "https://example.invalid/pull/1")
        self.assertEqual(
            self.pull_requests(),
            [[record["ship"]["branch"], "main", "feat(ship): fake title", FAKE_BODY]],
        )
        self.assertEqual(
            self.fields(0),
            {
                "title": "feat(ship): write pull requests in the house format",
                "problem": ["Callers need it."],
                "change": ["Do impl."],
                "impact": ["Callers notice nothing."],
                "testing": [
                    {
                        "check": "tests/t_impl.txt::property",
                        "result": "passes against the finished work",
                    },
                    {"check": "Test files", "result": "1 new, 1 line"},
                ],
            },
        )

    def without_a_pull_request_command_each_msp_is_pushed_and_its_text_recorded(self):
        self.add_remote()
        self.seed_existing("a.txt", "already done\n")
        plan = core.plan([step("a", ["a.txt"]), step("b", ["b.txt"], after=["a"]), gated_step("c")])
        index = {plan["msps"][m]["steps"][0]: m for m in range(len(plan["msps"]))}
        state = self.execute(plan, mode="nothing-%d" % lane_named(plan, "a"), pr=None)
        self.assertEqual(state["msps"][str(index["a"])]["state"], run.MSP_UNCHANGED)
        self.assertEqual(self.remote_heads(), ["mitosis/b", "mitosis/c"])
        self.assertEqual(self.pull_requests(), [])
        for name in ("b", "c"):
            record = state["msps"][str(index[name])]
            self.assertEqual(record["state"], run.MSP_PUSHED)
            self.assertIn("no pull-request command was given", record["reason"])
            self.assertEqual(record["ship"]["pull_request"], "")
            self.assertEqual(
                (record["ship"]["title"], record["ship"]["body"]),
                ("feat(ship): fake title", FAKE_BODY),
            )
        self.assertEqual(
            self.fields(index["c"])["testing"],
            [
                {
                    "check": "tests/t_impl.txt::property",
                    "result": "passes against the finished work",
                },
                {"check": "Test files", "result": "1 new, 1 line"},
            ],
        )
        unchanged = state["msps"][str(index["a"])]["ship"]
        self.assertNotIn("title", unchanged)
        self.assertNotIn("body", unchanged)
        self.assertTrue(run.succeeded(state))
        self.assertEqual(self.state(), state)
        with self.assertRaises(run.ConfigError):
            self.execute(plan, pr=None, header=None, resume=True)

    def a_resume_keeps_the_door_call_the_run_recorded(self):
        self.add_remote()
        plan = core.plan([step("a", ["a.txt"])])
        guarded = {**HEADER, "impact": (), "door": "two-way", "blast_radius": "Docs only."}
        held = self.execute(plan, pr=None, header=guarded, no_push=True)
        self.assertEqual(held["merge_danger"], {"door": "two-way", "blast_radius": "Docs only."})
        shipped = self.execute(plan, pr=None, header={**HEADER, "impact": ()}, resume=True)
        self.assertEqual(shipped["merge_danger"], held["merge_danger"])
        self.assertEqual(self.fields(0)["impact"], ["Docs only."])
        self.assertNotIn(
            "two-way",
            read(os.path.join(self.run_dir, "ship", "msp-0", "fields.json")),
        )
        with self.assertRaises(run.ResumeError):
            self.execute(
                plan,
                pr=None,
                header={**HEADER, "impact": (), "door": "one-way", "blast_radius": "Docs only."},
                resume=True,
            )

    def a_held_back_msp_blocks_the_cluster_below_it(self):
        self.add_remote()
        plan = core.plan([gated_step(), step("b", ["b.txt"], after=["impl"])])
        state = self.execute(plan, accept="failing", pr=self.pr_command())
        self.assertEqual(state["msps"]["0"]["state"], "gate-failed")
        self.assertEqual(state["msps"]["0"]["gate"]["outcome"], "inconclusive")
        self.assertEqual(state["msps"]["1"]["state"], run.MSP_BLOCKED)
        self.assertEqual(self.pull_requests(), [])
        self.assertEqual(self.remote_heads(), [])

    def an_msp_that_changed_nothing_is_unchanged_and_never_pushed(self):
        self.add_remote()
        self.seed_existing("a.txt", "already done\n")
        plan = core.plan([step("a", ["a.txt"])])
        state = self.execute(plan, mode="nothing")
        self.assertEqual(state["msps"]["0"]["state"], run.MSP_UNCHANGED)
        self.assertIn("main", state["msps"]["0"]["reason"])
        self.assertIsNone(state["msps"]["0"]["ship"]["pushed"])
        self.assertEqual(self.remote_heads(), [])
        self.assertEqual(self.pull_requests(), [])
        self.assertTrue(run.succeeded(state))

    def a_branch_with_nothing_new_is_unchanged_after_its_base_moves_on(self):
        self.add_remote()
        plan = core.plan([step("a", ["a.txt"])])
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        self.commit_file(self.repo, "later.txt", "landed on main after the branch was cut\n")
        shipped = run.ship(
            plan,
            0,
            trees[0]["path"],
            trees[0]["branch"],
            "main",
            self.pr_command(),
            "origin",
            os.path.join(self.run_dir, "ship"),
            header=HEADER,
        )
        self.assertTrue(shipped["unchanged"])
        self.assertEqual(self.remote_heads(), [])
        self.assertEqual(self.pull_requests(), [])

    def a_held_unchanged_msp_is_rechecked_when_its_producer_fails_to_ship(self):
        self.add_remote()
        self.seed_existing("b.txt", "already done\n")
        plan = core.plan(
            [step("a", ["a.txt"]), step("b", ["b.txt"], after=["a"]), step("c", ["c.txt"], after=["b"])]
        )
        held = run.execute(
            plan,
            self.repo,
            "main",
            self.run_dir,
            self.worker_command("nothing-%d" % lane_named(plan, "b")),
            self.acceptance_command(),
            None,
            2,
            trees_root=self.trees, reask_command=self.reask_command(),
            no_push=True,
        )
        by_step = lambda state: {plan["msps"][int(m)]["steps"][0]: r["state"] for m, r in state["msps"].items()}
        self.assertEqual(
            by_step(held), {"a": run.MSP_COMMITTED, "b": run.MSP_UNCHANGED, "c": run.MSP_COMMITTED}
        )
        refusing = os.path.join(self.tmp, "refuse-a.py")
        write(refusing, "import sys\nsys.exit(1 if sys.argv[1] == 'mitosis/a' else 0)\n")
        resumed = self.execute(plan, resume=True, pr="%s %s {branch}" % (shlex.quote(sys.executable), shlex.quote(refusing)))
        self.assertEqual(
            by_step(resumed), {"a": "ship-failed", "b": run.MSP_BLOCKED, "c": run.MSP_BLOCKED}
        )
        self.assertNotIn("mitosis/c", self.remote_heads())

    def a_rerun_msp_keeps_nothing_from_its_earlier_pass(self):
        self.add_remote()
        plan = core.plan([step("a", ["a.txt"]), step("b", ["b.txt"], after=["a"])])
        held = run.execute(
            plan, self.repo, "main", self.run_dir, self.worker_command(), self.acceptance_command(),
            None, 2, trees_root=self.trees, reask_command=self.reask_command(), no_push=True,
        )
        self.assertEqual({m["state"] for m in held["msps"].values()}, {run.MSP_COMMITTED})
        self.assertIn("ship", held["msps"]["1"])
        refusing = os.path.join(self.tmp, "refuse-a.py")
        write(refusing, "import sys\nsys.exit(1 if sys.argv[1] == 'mitosis/a' else 0)\n")
        again = self.execute(
            plan, resume=True, pr="%s %s {branch}" % (shlex.quote(sys.executable), shlex.quote(refusing))
        )
        self.assertEqual(again["msps"]["0"]["state"], "ship-failed")
        self.assertEqual(again["msps"]["1"]["state"], run.MSP_BLOCKED)
        self.assertIsNone(again["msps"]["1"].get("ship"))

    def a_stacking_exception_from_an_earlier_pass_is_dropped_when_the_msp_stacks(self):
        self.add_remote()
        plan = core.plan([step("a", ["a.txt"]), step("b", ["b.txt"]), step("c", ["c.txt"], after=["a", "b"])])
        index = {plan["msps"][m]["steps"][0]: m for m in range(len(plan["msps"]))}
        held = run.execute(
            plan, self.repo, "main", self.run_dir, self.worker_command(), self.acceptance_command(),
            None, 2, trees_root=self.trees, reask_command=self.reask_command(), no_push=True,
        )
        self.assertEqual([e["msp"] for e in held["stacking_exceptions"]], [index["c"]])
        sh(["git", "merge", "-q", "--no-edit", held["msps"][str(index["b"])]["ship"]["branch"]], self.repo)
        again = self.execute(plan, resume=True)
        self.assertEqual(again["msps"][str(index["b"])]["state"], run.MSP_UNCHANGED)
        self.assertEqual(again["stacking_exceptions"], [])
        self.assertEqual(again["msps"][str(index["c"])]["ship"]["base"], "mitosis/a")

    def a_chain_of_unchanged_producers_is_followed_to_a_branch_that_ships(self):
        plan = core.plan(
            [step("a", ["a.txt"]), step("b", ["b.txt"], after=["a"]), step("c", ["c.txt"], after=["b"])]
        )
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        index = {plan["msps"][m]["steps"][0]: m for m in range(len(plan["msps"]))}
        settled = {
            str(index["a"]): {"state": run.MSP_UNCHANGED, "ship": {"base": "main"}},
            str(index["b"]): {"state": run.MSP_UNCHANGED, "ship": {"base": trees[index["a"]]["branch"]}},
        }
        self.assertEqual(
            run.pr_base(plan, index["c"], "main", trees, self.repo, settled), ("main", None)
        )
        shipped = {**settled, str(index["a"]): {"state": "shipped"}}
        self.assertEqual(
            run.pr_base(plan, index["c"], "main", trees, self.repo, shipped),
            (trees[index["a"]]["branch"], None),
        )

    def a_dependent_of_an_unchanged_msp_targets_that_msps_base(self):
        self.add_remote()
        self.seed_existing("a.txt", "already done\n")
        plan = core.plan([step("a", ["a.txt"]), step("b", ["b.txt"], after=["a"])])
        state = self.execute(plan, mode="nothing-%d" % lane_named(plan, "a"))
        by_step = {plan["msps"][int(m)]["steps"][0]: r for m, r in state["msps"].items()}
        self.assertEqual(by_step["a"]["state"], run.MSP_UNCHANGED)
        self.assertEqual(by_step["b"]["state"], "shipped")
        opened = self.pull_requests()
        self.assertEqual(len(opened), 1)
        self.assertEqual(opened[0][:2], [by_step["b"]["ship"]["branch"], "main"])
        self.assertEqual(self.remote_heads(), [by_step["b"]["ship"]["branch"]])
        self.assertTrue(run.succeeded(state))

    def a_held_run_commits_every_branch_and_pushes_nothing_until_resumed(self):
        self.add_remote()
        plan = core.plan([step("a", ["a.txt"]), step("b", ["b.txt"], after=["a"])])
        held = run.execute(
            plan,
            self.repo,
            "main",
            self.run_dir,
            self.worker_command(),
            self.acceptance_command(),
            None,
            2,
            trees_root=self.trees, reask_command=self.reask_command(),
            no_push=True,
        )
        self.assertEqual({m["state"] for m in held["msps"].values()}, {run.MSP_COMMITTED})
        self.assertEqual(self.remote_heads(), [])
        self.assertEqual(self.pull_requests(), [])
        self.assertTrue(run.succeeded(held))
        for record in held["msps"].values():
            log = sh(["git", "log", "--format=%s", "main.." + record["ship"]["branch"]], self.repo)
            self.assertIn("chore: " + record["ship"]["branch"].split("/")[-1], log.splitlines())
            self.assertNotIn("land Lane", log)
            self.assertNotIn("check that a Lane can land", log)
        shipped = self.execute(plan, resume=True)
        self.assertEqual({m["state"] for m in shipped["msps"].values()}, {"shipped"})
        self.assertEqual(len(self.remote_heads()), 2)
        self.assertEqual(len(self.pull_requests()), 2)

    def mitosis_never_merges(self):
        self.add_remote()
        plan = core.plan([step("a", ["a.txt"]), step("b", ["b.txt"], after=["a"])])
        before = sh(["git", "rev-parse", "main"], self.repo)
        state = self.execute(plan, pr=self.pr_command())
        self.assertEqual({m["state"] for m in state["msps"].values()}, {"shipped"})
        self.assertEqual(sh(["git", "rev-parse", "main"], self.repo), before)
        self.assertNotIn("main", self.remote_heads())
        for opened in self.pull_requests():
            self.assertFalse(any("merge" in arg.lower() for arg in opened[:3]))
        self.assertFalse(os.path.exists(os.path.join(self.repo, "a.txt")))

    def a_ship_failure_is_recorded_not_raised(self):
        plan = core.plan([step("a", ["a.txt"])])
        state = self.execute(plan, pr=self.pr_command())
        self.assertEqual(state["msps"]["0"]["state"], "ship-failed")
        self.assertIn("origin", state["msps"]["0"]["reason"])
        self.assertEqual(self.pull_requests(), [])

    def a_failing_pull_request_command_is_ship_failed(self):
        self.add_remote()
        plan = core.plan([step("a", ["a.txt"])])
        state = self.execute(plan, pr=os.path.join(self.tmp, "no-such-pr-tool") + " {branch} {base}")
        self.assertEqual(state["msps"]["0"]["state"], "ship-failed")
        self.assertIn("no-such-pr-tool", state["msps"]["0"]["reason"])

    def the_body_is_what_render_printed(self):
        self.add_remote()
        shown = os.path.join(self.tmp, "shown")
        command = fake_render(shown, RENDER_SCRIPT)
        state = self.execute(
            core.plan([gated_step()]),
            pr=self.pr_command(),
            header={**HEADER, "impact": ("Callers notice nothing.",)},
            render_command=command,
        )
        record = state["msps"]["0"]
        self.assertEqual(record["state"], "shipped")
        self.assertEqual(record["ship"]["title"], "feat(ship): fake title")
        self.assertEqual(record["ship"]["body"], FAKE_BODY)
        self.assertEqual(
            self.pull_requests(),
            [[record["ship"]["branch"], "main", "feat(ship): fake title", FAKE_BODY]],
        )
        fields = json.loads(read(os.path.join(self.run_dir, "ship", "msp-0", "fields.json")))
        self.assertIsInstance(fields, dict)
        self.assertEqual(fields["problem"], ["Callers need it."])
        self.assertEqual(fields["impact"], ["Callers notice nothing."])
        self.assertEqual(len(read(os.path.join(shown, "calls")).splitlines()), 1)

    def a_render_refusal_fails_the_ship_and_pushes_nothing(self):
        self.add_remote()
        refusing = os.path.join(self.tmp, "refusing")
        command = fake_render(refusing, REFUSING_RENDER_SCRIPT)
        state = self.execute(
            core.plan([gated_step()]),
            pr=self.pr_command(),
            header={**HEADER, "impact": ("Callers notice nothing.",)},
            render_command=command,
        )
        record = state["msps"]["0"]
        self.assertEqual(record["state"], "ship-failed")
        self.assertIn("--problem: at least one value is required", record["reason"])
        self.assertEqual(self.remote_heads(), [])
        self.assertEqual(len(read(os.path.join(refusing, "calls")).splitlines()), 1)
        self.assertEqual(self.pull_requests(), [])

    def the_house_composer_is_gone(self):
        for name in (
            "pull_request_body",
            "_what_changed",
            "_verification",
            "_risk",
            "merge_danger",
            "first_sentence",
            "manifest_gaps",
            "_judged",
            "WHAT_HEADING",
            "WHY_HEADING",
            "RISK_HEADING",
            "VERIFICATION_HEADING",
            "DOOR_PREFIX",
            "BLAST_RADIUS_PREFIX",
            "PROVEN",
        ):
            self.assertFalse(hasattr(run, name), name)

    def every_terminal_status_maps_to_an_exit_code(self):
        def state_with(msp_state, lane_state="ok", findings=None):
            return {
                "lanes": {"0": {"state": lane_state}},
                "msps": {"0": {"state": msp_state, "reconcile": findings}},
            }

        clean = {"undeclared": [], "unwritten": [], "crossing": [], "fatal": False}
        self.assertTrue(run.succeeded(state_with("shipped", findings=clean)))
        self.assertTrue(run.succeeded(state_with(run.MSP_UNCHANGED, findings=clean)))
        for msp_state in core.MSP_STATES:
            if msp_state not in core.DELIVERED_STATES:
                self.assertFalse(run.succeeded(state_with(msp_state, findings=clean)), msp_state)
        self.assertFalse(run.succeeded(state_with(run.MSP_BLOCKED, findings=clean)))
        self.assertFalse(run.succeeded(state_with(None, findings=clean)))
        for lane_state in core.LANE_STATES:
            if lane_state != "ok":
                self.assertFalse(run.succeeded(state_with("shipped", lane_state, clean)), lane_state)
        self.assertTrue(run.succeeded(state_with("shipped", findings={**clean, "undeclared": ["x"]})))
        self.assertFalse(run.succeeded(state_with("shipped", findings={**clean, "crossing": ["x"]})))
        self.assertFalse(run.succeeded(state_with("shipped", findings={**clean, "fatal": True})))
        self.assertTrue(run.succeeded(state_with("shipped", findings={**clean, "unwritten": ["x"]})))
        self.assertFalse(run.succeeded(state_with(run.MSP_UNCHANGED, findings={**clean, "unwritten": ["x"]})))
        self.assertFalse(run.succeeded(state_with("shipped", findings=None)))
        self.assertFalse(run.succeeded({"lanes": {}, "msps": {}}))


def session_items():
    return [
        step(
            "s0",
            ["impl.txt", "tests/t_impl.txt", "a0.txt"],
            acceptance=[{"file": "tests/t_impl.txt", "test": "property"}],
        ),
        step("s1", ["impl.txt", "a1.txt"]),
        step("s2", ["impl.txt", "a2.txt"]),
    ]


class LaneSessions(RepoCase):
    def _plan(self):
        plan = core.plan(session_items())
        self.assertEqual([lane["steps"] for lane in plan["lanes"]], [["s0", "s1", "s2"]])
        return plan

    def _landings(self, state):
        branch = state["worktrees"][0]["branch"]
        return sh(["git", "log", "--reverse", "--format=%s", "main.." + branch], self.repo).splitlines()

    def each_step_lands_one_conventional_commit_naming_it(self):
        state = self.execute(self._plan(), accept="real", pr=None, no_push=True)
        branch = state["worktrees"][0]["branch"]
        bodies = sh(["git", "log", "--reverse", "--format=%b", "main.." + branch], self.repo)
        self.assertEqual(self._landings(state), ["feat(ship): s0", "feat(ship): s1", "feat(ship): s2"])
        self.assertEqual([line for line in bodies.splitlines() if line], ["Do s0.", "Do s1.", "Do s2."])

    def a_run_without_a_header_lands_one_chore_commit_per_step(self):
        state = self.execute(self._plan(), accept="real", pr=None, no_push=True, header=None)
        self.assertEqual(self._landings(state), ["chore: s0", "chore: s1", "chore: s2"])

    def a_shared_file_lane_passes_the_gate_with_every_steps_work(self):
        state = self.execute(self._plan(), accept="real", pr=None, no_push=True)
        self.assertEqual(state["lanes"]["0"]["state"], "ok")
        msp = state["msps"]["0"]
        self.assertEqual(msp["state"], run.MSP_COMMITTED)
        self.assertEqual(msp["gate"]["outcome"], "pass")
        self.assertEqual(msp["reconcile"]["undeclared"], [])
        self.assertEqual(msp["reconcile"]["unwritten"], [])
        self.assertEqual(msp["reconcile"]["crossing"], [])
        self.assertTrue(run.succeeded(state))

    def a_failed_lane_leaves_its_edits_out_of_another_lanes_landing(self):
        items = [
            step("s0", ["impl.txt", "a0.txt"], msp="m"),
            step("s1", ["impl.txt", "a1.txt"], msp="m"),
            step("y", ["y.txt"], msp="m"),
        ]
        plan = core.plan(items)
        self.assertEqual(sorted(lane["steps"] for lane in plan["lanes"]), [["s0", "s1"], ["y"]])
        failing, other = lane_named(plan, "s0"), lane_named(plan, "y")
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        records = self.dispatch(plan, trees, mode="crash-%d" % failing, concurrency=1)
        self.assertEqual((records[failing]["state"], records[other]["state"]), ("failed", "ok"))
        self.assertEqual(records[other]["foreign_writes"], [])
        tree = trees[0]["path"]
        subjects = sh(["git", "log", "--format=%s", "main.." + trees[0]["branch"]], tree)
        self.assertNotIn("keep changes", subjects)
        self.assertNotIn("impl.txt", sh(["git", "status", "--porcelain"], tree))
        failed_clone = isolation.lane_folders(self.run_dir, failing)["clone"]
        self.assertIn("work by lane %d" % failing, read(os.path.join(failed_clone, "impl.txt")))
        self.assertEqual(run.msp_foreign_writes(plan, 0, {str(k): v for k, v in records.items()}), [])

    def a_resume_after_every_lane_landed_builds_nothing_again(self):
        plan = self._plan()
        first = self.execute(plan, accept="real", pr=None, no_push=True)
        built = self.marker(0)
        second = self.execute(plan, accept="real", pr=None, no_push=True, resume=True)
        self.assertEqual(self.marker(0), built)
        self.assertEqual(second["lanes"], first["lanes"])
        self.assertEqual(self._landings(second), self._landings(first))


class Clones(RepoCase):
    def outside_writes_replay_only_regular_files_and_start_tree_deletions(self):
        write(os.path.join(self.repo, ".gitignore"), "*.log\n")
        write(os.path.join(self.repo, "kept.txt"), "kept\n")
        write(os.path.join(self.repo, "gone.txt"), "gone\n")
        sh(["git", "add", "-A"], self.repo)
        sh(["git", "commit", "-q", "-m", "seed the start tree"], self.repo)
        outside = os.path.join(self.tmp, "outside")
        os.makedirs(outside)
        plan = core.plan([step("a", ["a.txt"])])
        tree = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)[0]
        folders = isolation.lane_folders(self.run_dir, 0)
        start = isolation.cut_clone(tree, folders)
        clone = folders["clone"]
        write(os.path.join(clone, "a.txt"), "declared\n")
        write(os.path.join(clone, "kept.txt"), "changed\n")
        os.remove(os.path.join(clone, "gone.txt"))
        write(os.path.join(clone, "new.txt"), "new\n")
        write(os.path.join(clone, "debug.log"), "ignored\n")
        os.symlink("kept.txt", os.path.join(clone, "link.txt"))
        write(os.path.join(clone, "sub", ".git", "config"), "[core]\n")
        os.symlink(outside, os.path.join(clone, "out"))
        found = isolation.outside_writes(
            clone,
            tree["path"],
            run._committed_entries(tree["path"], start),
            ["a.txt"],
            (),
            ["new.txt", "link.txt", "sub/.git/config", "out"],
        )
        self.assertEqual(
            found["writes"],
            {"kept.txt": (run.REGULAR_MODE, b"changed\n"), "new.txt": (run.REGULAR_MODE, b"new\n")},
        )
        self.assertEqual(found["deletes"], ("gone.txt",))
        self.assertEqual(found["unreplayed"], ["link.txt", "out", "sub/.git"])
        self.assertEqual(found["left_out"], [])
        self.assertEqual(found["ignored"], ["debug.log"])

    def a_new_file_outside_the_write_set_is_replayed_only_when_the_reply_names_it(self):
        plan = core.plan([step("a", ["a.txt"])])
        tree = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)[0]
        folders = isolation.lane_folders(self.run_dir, 0)
        start = isolation.cut_clone(tree, folders)
        clone = folders["clone"]
        write(os.path.join(clone, "a.txt"), "declared\n")
        write(os.path.join(clone, "named.txt"), "named\n")
        write(os.path.join(clone, "tool", "graph.json"), "{}\n")
        found = isolation.outside_writes(
            clone,
            tree["path"],
            run._committed_entries(tree["path"], start),
            ["a.txt"],
            (),
            ["a.txt", "./named.txt"],
        )
        self.assertEqual(found["writes"], {"named.txt": (run.REGULAR_MODE, b"named\n")})
        self.assertEqual(found["left_out"], ["tool/graph.json"])
        self.assertEqual(found["unreplayed"], [])
        self.assertEqual(found["deletes"], ())
        self.assertEqual(found["ignored"], [])

    def a_replayed_path_is_released_when_its_owning_lane_lands(self):
        items = [
            step("a", ["a.txt"], msp="m"),
            step("i", ["iface.txt"], msp="m", after=["a"]),
            step("j", ["j.txt"], msp="m", after=["a"]),
        ]
        plan = core.plan(items)
        self.assertEqual(sorted(lane["steps"] for lane in plan["lanes"]), [["a"], ["i"], ["j"]])
        first = lane_named(plan, "a")
        trees = run.prepare_worktrees(plan["msps"], "main", self.trees, self.repo)
        records = self.dispatch(plan, trees, mode="sneak-%d" % first, concurrency=1)
        self.assertEqual({record["state"] for record in records.values()}, {"ok"})
        self.assertEqual(records[first]["replayed"], {})
        lane_records = {str(index): record for index, record in records.items()}
        self.assertEqual(isolation.msp_replayed(plan, 0, lane_records), {})
        self.assertEqual(
            sh(["git", "show", trees[0]["branch"] + ":iface.txt"], self.repo),
            "work by lane %d" % lane_named(plan, "i"),
        )

    def the_sandbox_profile_quotes_each_path_and_refuses_a_newline(self):
        profile = isolation.sandbox_profile(('/runs/a "b"\\c',))
        self.assertEqual(
            profile.splitlines(),
            [
                "(version 1)",
                "(allow default)",
                "(deny file-write*)",
                '(allow file-write* (subpath "/runs/a \\"b\\"\\\\c") (literal "/dev/null") '
                '(literal "/dev/tty") (regex #"^/dev/fd/"))',
                "(deny signal)",
                "(allow signal (target same-sandbox))",
            ],
        )
        with self.assertRaises(run.ConfigError) as refused:
            isolation.refuse_unquotable(("/runs/a\nb",))
        self.assertIn("newline", str(refused.exception))


GIT_TIMEOUT = 60


def timed_git(args, cwd):
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        timeout=GIT_TIMEOUT,
    ).stdout.strip()


class RetryReplacedWorktree(unittest.TestCase):
    def setUp(self):
        self.saved_env = {key: os.environ.get(key) for key in ISOLATED_GIT_ENV}
        os.environ.update(ISOLATED_GIT_ENV)
        self.tmp = tempfile.mkdtemp(prefix="mitosis-retry-")
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(self.repo)
        timed_git(["init", "-q", "-b", "main"], self.repo)
        write(os.path.join(self.repo, "README.md"), "seed\n")
        timed_git(["add", "-A"], self.repo)
        timed_git(["commit", "-q", "-m", "seed"], self.repo)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        for key, value in self.saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _earlier_run(self, files):
        first = os.path.join(self.tmp, "run1", "trees", "feat")
        run.prepare_worktree(self.repo, "main", "mitosis/feat", first)
        write(
            os.path.join(self.tmp, "run1", "state.json"),
            json.dumps({"worktrees": [{"msp": 0, "path": first, "branch": "mitosis/feat"}]}),
        )
        write(
            os.path.join(self.tmp, "run1", "plan.json"),
            json.dumps({"msps": [{"steps": ["feat"], "files": list(files)}]}),
        )
        return first, os.path.join(self.tmp, "run2", "trees", "feat")

    def _refused_and_left_on_its_branch(self, first, second, files):
        with self.assertRaises(run.GitError):
            run.prepare_worktree(self.repo, "main", "mitosis/feat", second, files)
        self.assertEqual(timed_git(["rev-parse", "--abbrev-ref", "HEAD"], first), "mitosis/feat")

    def an_unrelated_runs_worktree_is_left_and_the_add_fails(self):
        first, second = self._earlier_run(["old.py"])
        self._refused_and_left_on_its_branch(first, second, ("new.py",))

    def a_run_still_going_keeps_its_worktree_and_the_add_fails(self):
        first, second = self._earlier_run(["README.md"])
        write(os.path.join(self.tmp, "run1", "runner.pid"), str(os.getpid()))
        self._refused_and_left_on_its_branch(first, second, ("README.md",))

    def a_run_owned_by_another_user_counts_as_still_going(self):
        first, second = self._earlier_run(["README.md"])
        write(os.path.join(self.tmp, "run1", "runner.pid"), "1")
        self._refused_and_left_on_its_branch(first, second, ("README.md",))

    def a_run_whose_process_has_ended_gives_up_its_worktree(self):
        first, second = self._earlier_run(["README.md"])
        ended = subprocess.Popen([sys.executable, "-c", ""])
        ended.wait()
        write(os.path.join(self.tmp, "run1", "runner.pid"), str(ended.pid))
        run.prepare_worktree(self.repo, "main", "mitosis/feat", second, ("README.md",))
        self.assertEqual(timed_git(["rev-parse", "--abbrev-ref", "HEAD"], first), "HEAD")

    def another_runs_worktree_is_detached_and_keeps_its_files(self):
        first, second = self._earlier_run(["README.md"])
        write(os.path.join(first, "left.txt"), "kept\n")
        write(os.path.join(first, "README.md"), "changed\n")
        run.prepare_worktree(self.repo, "main", "mitosis/feat", second, ("README.md",))
        self.assertEqual(timed_git(["rev-parse", "--abbrev-ref", "HEAD"], second), "mitosis/feat")
        self.assertEqual(timed_git(["rev-parse", "--abbrev-ref", "HEAD"], first), "HEAD")
        self.assertEqual(read(os.path.join(first, "left.txt")), "kept\n")
        self.assertEqual(read(os.path.join(first, "README.md")), "changed\n")

    def a_checkout_outside_a_run_is_left_and_the_add_fails(self):
        first = os.path.join(self.tmp, "elsewhere", "feat")
        second = os.path.join(self.tmp, "run2", "trees", "feat")
        run.prepare_worktree(self.repo, "main", "mitosis/feat", first)
        write(os.path.join(first, "left.txt"), "kept\n")
        write(os.path.join(first, "README.md"), "changed\n")
        with self.assertRaises(run.GitError):
            run.prepare_worktree(self.repo, "main", "mitosis/feat", second)
        self.assertEqual(timed_git(["rev-parse", "--abbrev-ref", "HEAD"], first), "mitosis/feat")


def load_tests(loader, tests, pattern):
    class Loader(unittest.TestLoader):
        def getTestCaseNames(self, case):
            names = [
                name
                for name, value in vars(case).items()
                if callable(value) and not name.startswith("_")
            ]
            return sorted(names)

    suite = unittest.TestSuite()
    for case in (
        Worktrees,
        Dispatch,
        Resume,
        Gate,
        GateReuse,
        Reconcile,
        Ship,
        LaneSessions,
        Clones,
        PromptTemplate,
        RetryReplacedWorktree,
    ):
        suite.addTests(Loader().loadTestsFromTestCase(case))
    return suite


if __name__ == "__main__":
    unittest.main()
