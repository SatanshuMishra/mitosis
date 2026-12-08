import contextlib
import glob
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

from test_metrics_run import (
    briefed,
    build,
    gated_alpha,
    git,
    git_repo,
    invoke,
    isolated,
    items_document,
    read_lines,
    store_files,
    worker,
    write,
)

WORKTREE = "lucid-greider-c75bb9"


@contextlib.contextmanager
def checkout_with_worktree(made=None):
    with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryDirectory() as elsewhere:
        main = os.path.join(folder, "main-repo")
        if made is None:
            git("git", "init", "-q", main)
            git("git", "-C", main, "commit", "-q", "--allow-empty", "-m", "root")
        else:
            made(main)
        tree = os.path.join(folder, WORKTREE)
        git("git", "-C", main, "worktree", "add", "-q", tree, "-b", "side")
        yield folder, main, tree, elsewhere


def kind_folders(store, kind):
    return sorted(
        os.path.basename(path) for path in glob.glob(os.path.join(store, "plugin=mitosis", "kind=" + kind, "*"))
    )


class RepositoryName(unittest.TestCase):
    def a_linked_worktree_is_named_after_its_main_checkout(self):
        import run

        with checkout_with_worktree() as (folder, main, tree, elsewhere):
            self.assertEqual(run.repository_name(tree), "main-repo")

    def the_main_checkout_is_named_after_its_folder(self):
        import run

        self.assertTrue(hasattr(run, "repository_name"), "run has no repository_name")
        with checkout_with_worktree() as (folder, main, tree, elsewhere):
            self.assertEqual(run.repository_name(main), "main-repo")

    def a_subfolder_of_a_worktree_is_named_after_the_main_checkout(self):
        import run

        with checkout_with_worktree() as (folder, main, tree, elsewhere):
            deeper = os.path.join(tree, "deep", "er")
            os.makedirs(deeper)
            self.assertEqual(run.repository_name(deeper), "main-repo")

    def a_folder_outside_git_keeps_its_own_name(self):
        import run

        with tempfile.TemporaryDirectory() as folder:
            loose = os.path.join(folder, "loose-items")
            os.makedirs(loose)
            self.assertEqual(run.repository_name(loose), "loose-items")

    def a_separate_git_dir_is_named_after_its_top_level(self):
        import run

        with tempfile.TemporaryDirectory() as folder:
            work = os.path.join(folder, "work-tree")
            git("git", "init", "-q", "--separate-git-dir", os.path.join(folder, "gitdata"), work)
            self.assertEqual(run.repository_name(work), "work-tree")


class FiledUnderMainCheckout(unittest.TestCase):
    def a_plan_only_run_from_a_worktree_files_under_the_main_checkout(self):
        with isolated() as (home, store), checkout_with_worktree() as (folder, main, tree, elsewhere):
            write(tree, "items.json", items_document(tree, [briefed("alpha")]))
            code, out, err = invoke(
                tree, ["--items", "items.json", "--run-dir", os.path.join(elsewhere, "run"), "--plan-only"]
            )
            self.assertEqual(code, 0, out + err)
            event_folders = kind_folders(store, "event")
            summary_folders = kind_folders(store, "summary")
            lines = [line for path in store_files(store, "event") for line in read_lines(path)]
            summaries = [read_lines(path)[0] for path in store_files(store, "summary")]
        self.assertEqual(event_folders, ["repo=main-repo"])
        self.assertEqual(summary_folders, ["repo=main-repo"])
        self.assertTrue(lines)
        self.assertEqual({line["repo"] for line in lines}, {"main-repo"})
        self.assertEqual([summary["repo"] for summary in summaries], ["main-repo"])

    def a_build_from_a_worktree_appends_outcomes_named_for_the_main_checkout(self):
        with isolated() as (home, store), checkout_with_worktree(git_repo) as (folder, main, tree, elsewhere):
            trajectory = os.path.join(elsewhere, "trajectories.jsonl")
            code, out, err = build(
                tree, elsewhere, [gated_alpha()], worker(elsewhere), "--no-push", "--trajectory", trajectory
            )
            self.assertEqual(code, 0, out + err)
            outcomes = read_lines(trajectory)
            event_folders = kind_folders(store, "event")
        self.assertTrue(outcomes)
        self.assertEqual({line["repo"] for line in outcomes}, {"main-repo"})
        self.assertEqual(event_folders, ["repo=main-repo"])


def load_tests(loader, standard, pattern):
    suite = unittest.TestSuite()
    for case, names in (
        (
            RepositoryName,
            (
                "a_linked_worktree_is_named_after_its_main_checkout",
                "the_main_checkout_is_named_after_its_folder",
                "a_subfolder_of_a_worktree_is_named_after_the_main_checkout",
                "a_folder_outside_git_keeps_its_own_name",
                "a_separate_git_dir_is_named_after_its_top_level",
            ),
        ),
        (
            FiledUnderMainCheckout,
            (
                "a_plan_only_run_from_a_worktree_files_under_the_main_checkout",
                "a_build_from_a_worktree_appends_outcomes_named_for_the_main_checkout",
            ),
        ),
    ):
        suite.addTests(case(name) for name in names)
    return suite


if __name__ == "__main__":
    unittest.main()
