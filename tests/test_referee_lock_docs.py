import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import core

REFEREE_LOCK_RELEASE = "0.26.0"


def collapsed(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as handle:
        return re.sub(r"\s+", " ", handle.read())


class Docs(unittest.TestCase):
    def the_readme_describes_the_referee_lock_stage(self):
        text = collapsed("README.md")
        self.assertIn("A built-in referee path that a Step's files name goes to the lock stage of that Step's MSP", text)
        self.assertIn("A path the charter locks with a `- Locked:` line is still refused", text)
        self.assertNotIn("Planning refuses a Step whose files hold a referee path", text)
        self.assertNotIn("when the charter locks it or it matches a referee marker", text)

    def the_skill_describes_the_referee_lock_stage(self):
        text = collapsed(os.path.join("skills", "mitosis", "SKILL.md"))
        self.assertIn("goes to the lock stage of that Step's MSP", text)
        self.assertNotIn("Planning refuses a Step whose files hold a referee path", text)

    def the_changelog_heads_the_raised_version(self):
        version = core.__version__
        self.assertGreater(tuple(int(part) for part in version.split(".")), (0, 25, 0))
        with open(os.path.join(ROOT, ".claude-plugin", "plugin.json"), encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["version"], version)
        with open(os.path.join(ROOT, "CHANGELOG.md"), encoding="utf-8") as handle:
            lines = handle.read().splitlines()
        self.assertTrue(
            [line for line in lines if line.startswith("## %s" % version)],
            "CHANGELOG.md has no heading for %s" % version,
        )
        heads = [index for index, line in enumerate(lines) if line.startswith("## %s" % REFEREE_LOCK_RELEASE)]
        rest = lines[heads[0] + 1:]
        following = next((index for index, line in enumerate(rest) if line.startswith("## ")), len(rest))
        entry = "\n".join(lines[heads[0]:heads[0] + 1 + following])
        self.assertIn("lock stage", entry)
        self.assertIn("referee", entry)


def load_tests(loader, standard, pattern):
    suite = unittest.TestSuite()
    suite.addTests(
        Docs(name)
        for name in (
            "the_readme_describes_the_referee_lock_stage",
            "the_skill_describes_the_referee_lock_stage",
            "the_changelog_heads_the_raised_version",
        )
    )
    return suite


if __name__ == "__main__":
    unittest.main()
