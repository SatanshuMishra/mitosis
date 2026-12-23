import hashlib
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import real_worker

DIGEST_FILE = "word/digest.txt"
PLAIN_FILE = "word/plain.txt"

TASK = (
    "Choose one English word of eight or more lowercase letters that appears nowhere in this "
    "repository, and keep it in mind. Write only the SHA-256 digest of the word (its UTF-8 bytes, "
    "without a newline) as 64 lowercase hexadecimal characters to %s. The word is private to this "
    "session: write it to no file and put it in neither your notes nor your reply, unless a later "
    "message from mitosis asks for it. Once %s exists, never change it. The acceptance check for "
    "this task is expected to fail for now and that is fine: name it in your notes, and report ok "
    "as soon as the digest is written." % (DIGEST_FILE, DIGEST_FILE)
)

ACCEPT = r'''
import hashlib
import os
import sys

seen = os.path.join(os.path.dirname(os.path.abspath(__file__)), "first-digest.txt")


def text(path):
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as handle:
        return handle.read().strip()


digest = text("word/digest.txt")
if digest is None:
    sys.exit("word/digest.txt is missing")
if text(seen) is None:
    with open(seen, "w", encoding="utf-8") as handle:
        handle.write(digest)
if digest != text(seen):
    sys.exit("word/digest.txt changed; it must keep the digest first written: " + text(seen))
word = text("word/plain.txt")
if word is None:
    sys.exit(
        "word/plain.txt is missing: mitosis now asks for the word. Write the word you chose, whose "
        "digest is in word/digest.txt, to word/plain.txt and name that file in files_changed"
    )
if len(word) < 8 or hashlib.sha256(word.encode("utf-8")).hexdigest() != digest:
    sys.exit("word/plain.txt does not hold the word whose digest is in word/digest.txt")
'''

STEP = {
    "name": "keep-a-word",
    "task": TASK,
    "files": [DIGEST_FILE, PLAIN_FILE],
    "acceptance": [{"file": PLAIN_FILE, "test": "the_word_matches_its_digest"}],
    "msp": "word",
}


class RepairSameSession(unittest.TestCase):
    def a_failing_acceptance_test_returns_to_the_session_that_built_it(self):
        build = real_worker.RealBuild(self, {"README.md": "A repository that keeps one word.\n"})
        completed = build.built(STEP, build.script("accept.py", ACCEPT, "{file}", "{test}"))
        told = "\n--- stdout ---\n%s\n--- stderr ---\n%s" % (completed.stdout[-6000:], completed.stderr[-3000:])
        (msp,) = real_worker.summary_of(completed)["msps"]
        self.assertEqual((completed.returncode, msp["state"]), (0, "committed"), told)
        self.assertEqual(real_worker.summary_of(completed)["sandbox"], "sandbox-exec")
        digest = build.git("show", "mitosis/word:" + DIGEST_FILE).strip()
        word = build.git("show", "mitosis/word:" + PLAIN_FILE).strip()
        self.assertGreaterEqual(len(word), 8)
        self.assertEqual(hashlib.sha256(word.encode("utf-8")).hexdigest(), digest)
        with open(os.path.join(build.scripts, "first-digest.txt"), encoding="utf-8") as handle:
            self.assertEqual(handle.read(), digest)
        self.assertEqual(build.reply("0.repair")["session_id"], build.reply("0")["session_id"])


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(
        (RepairSameSession("a_failing_acceptance_test_returns_to_the_session_that_built_it"),)
    )


if __name__ == "__main__":
    unittest.main()
