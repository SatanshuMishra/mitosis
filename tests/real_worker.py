import json
import os
import pwd
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MITOSIS = os.path.join(ROOT, "mitosis.py")
PLUGIN_CACHE_PART = "/.claude/plugins/cache/"
MODEL = "claude-sonnet-5-5"
EFFORT = "low"
MISSING_CLAUDE = "no executable named claude is on PATH outside plugin cache folders"
SKIPPED_UNDER_CI = "a test that starts a real Worker runs on the owner's machine, not where CI is set"
OWNER_CONFIGURATION_OFF = {"CLAUDE_CODE_SAFE_MODE": "1", "ENABLE_CLAUDEAI_MCP_SERVERS": "false"}
KEPT_VARIABLES = ("PATH", "LANG", "LC_ALL", "TMPDIR", "USER", "LOGNAME", "SHELL")
RUN_LIMIT = 1800

CALL = """#!/bin/sh
session="$1"
schema="$2"
prompt="$3"
export CLAUDE_CODE_EFFORT_LEVEL={effort}
exec {claude} -p --model {model} --effort {effort} {session_flag} "$session" --output-format json \\
  --json-schema "$schema" --permission-mode bypassPermissions <<REAL_WORKER_PROMPT
$prompt
REAL_WORKER_PROMPT
"""


def claude_program():
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        candidate = os.path.join(folder, "claude")
        if (
            folder
            and PLUGIN_CACHE_PART not in folder.rstrip("/") + "/"
            and os.path.isfile(candidate)
            and os.access(candidate, os.X_OK)
        ):
            return candidate
    return None


def required_claude():
    if os.environ.get("CI"):
        raise unittest.SkipTest(SKIPPED_UNDER_CI)
    program = claude_program()
    if program is None:
        raise AssertionError(MISSING_CLAUDE)
    return program


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


def signed_in_home(root):
    home = os.path.join(root, "home")
    os.makedirs(os.path.join(home, "Library"))
    os.symlink(
        os.path.join(pwd.getpwuid(os.getuid()).pw_dir, "Library", "Keychains"),
        os.path.join(home, "Library", "Keychains"),
    )
    return home


def called_script(path, program, session_flag):
    text = CALL.format(claude=shlex.quote(program), model=MODEL, effort=EFFORT, session_flag=session_flag)
    os.chmod(put(path, text), 0o755)
    return path


class RealBuild:
    def __init__(self, case, seeded):
        program = required_claude()
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="mitosis-real-worker-"))
        case.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo = os.path.join(self.tmp, "repo")
        self.run_dir = os.path.join(self.tmp, "run")
        self.scripts = os.path.join(self.tmp, "scripts")
        home = signed_in_home(self.tmp)
        self.env = {
            **{key: os.environ[key] for key in KEPT_VARIABLES if key in os.environ},
            **OWNER_CONFIGURATION_OFF,
            "HOME": home,
            "CLAUDE_CODE_TMPDIR": os.path.join(home, "tmp"),
            "PLUGIN_METRICS_DIR": os.path.join(self.tmp, "metrics"),
        }
        os.makedirs(self.env["CLAUDE_CODE_TMPDIR"])
        self.dispatch = called_script(os.path.join(self.tmp, "dispatch.sh"), program, "--session-id")
        self.reask = called_script(os.path.join(self.tmp, "reask.sh"), program, "--resume")
        os.makedirs(self.repo)
        self.git("init", "-q", "-b", "feature")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        for path, text in {".gitignore": "__pycache__/\n", **seeded}.items():
            put(os.path.join(self.repo, path), text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "seed")

    def git(self, *args):
        completed = subprocess.run(
            ["git", *args], cwd=self.repo, env=self.env, capture_output=True, text=True
        )
        if completed.returncode != 0:
            raise RuntimeError("git %s failed: %s" % (" ".join(args), completed.stderr))
        return completed.stdout

    def script(self, name, text, *words):
        path = put(os.path.join(self.scripts, name), text)
        return " ".join([shlex.quote(sys.executable), shlex.quote(path), *words])

    def built(self, step, acceptance_command, *flags):
        items = put(os.path.join(self.tmp, "items.json"), json.dumps([step]))
        return subprocess.run(
            [
                sys.executable,
                MITOSIS,
                "--items",
                items,
                "--run-dir",
                self.run_dir,
                "--feature-branch",
                "feature",
                "--no-push",
                "--worker-sandbox",
                "--worker-write",
                self.env["HOME"],
                "--worker-write",
                self.scripts,
                "--dispatch-command",
                "%s {session_id} {schema} {task}" % shlex.quote(self.dispatch),
                "--reask-command",
                "%s {session_id} {schema} {prompt}" % shlex.quote(self.reask),
                "--acceptance-command",
                acceptance_command,
                *flags,
            ],
            cwd=self.repo,
            env=self.env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=RUN_LIMIT,
        )

    def reply(self, stem):
        with open(os.path.join(self.run_dir, "lanes", stem + ".out"), encoding="utf-8") as handle:
            return json.loads(handle.read())


def summary_of(completed):
    return json.loads(completed.stdout.splitlines()[-1])
