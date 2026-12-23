import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import core

RELEASED = (0, 26, 0)
FOREIGN_WRITE_RELEASE = "0.26.1"


def read_text(relative):
    with open(os.path.join(ROOT, relative), encoding="utf-8") as handle:
        return handle.read()


def collapsed(relative):
    return re.sub(r"\s+", " ", read_text(relative))


def release_section(text, version):
    lines = text.splitlines()
    heads = [index for index, line in enumerate(lines) if line.startswith("## %s" % version)]
    if not heads:
        return ""
    rest = lines[heads[0] + 1:]
    following = next((index for index, line in enumerate(rest) if line.startswith("## ")), len(rest))
    return "\n".join(lines[heads[0]:heads[0] + 1 + following])


class Docs(unittest.TestCase):
    def the_readme_describes_the_foreign_write(self):
        text = collapsed("README.md")
        self.assertIn(
            "A foreign write, a Lane's change to a file another Lane of its MSP owns and had already "
            "committed, lands on top of that Lane's commit in its own commit, and the gate judges it as "
            "the branch holds it; the result and the pull request name it, and it sets no exit code.",
            text,
        )
        self.assertIn(
            "an undeclared write and a foreign write aside, which are reported with exit 6 and exit 8 "
            "and set no exit code",
            text,
        )
        self.assertIn("judged by reconcile alone, a foreign write aside:", text)
        self.assertIn(
            "see such a path as it stood when the Lane started, a foreign write aside, so an "
            "uncommitted helper never makes a test pass",
            text,
        )
        self.assertNotIn(
            "an undeclared write aside, which is reported with exit 6 and sets no exit code", text
        )

    def the_skill_describes_the_foreign_write(self):
        text = collapsed(os.path.join("skills", "mitosis", "SKILL.md"))
        self.assertIn(
            "A foreign write, a later change to a file whose Lane already committed, lands in its own "
            "commit; the gate judges it",
            text,
        )
        self.assertIn("it sets no exit code", text)
        self.assertIn("exit 9; the gate never sees it unless it is a foreign write", text)
        self.assertNotIn("named in the pull request, `attention` and the exit code", text)

    def the_changelog_heads_the_raised_version(self):
        version = core.__version__
        self.assertGreater(tuple(int(part) for part in version.split(".")), RELEASED)
        self.assertEqual(
            json.loads(read_text(os.path.join(".claude-plugin", "plugin.json")))["version"], version
        )
        changelog = read_text("CHANGELOG.md")
        self.assertTrue(release_section(changelog, version), "CHANGELOG.md has no heading for %s" % version)
        section = " ".join(release_section(changelog, FOREIGN_WRITE_RELEASE).split())
        self.assertIn("foreign write", section)
        self.assertIn("no exit code", section)


def load_tests(loader, standard, pattern):
    suite = unittest.TestSuite()
    suite.addTests(
        Docs(name)
        for name in (
            "the_readme_describes_the_foreign_write",
            "the_skill_describes_the_foreign_write",
            "the_changelog_heads_the_raised_version",
        )
    )
    return suite


if __name__ == "__main__":
    unittest.main()
