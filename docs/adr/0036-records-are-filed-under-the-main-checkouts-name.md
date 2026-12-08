# Records are filed under the main checkout's name

Status: accepted.

mitosis filed its metrics records and its trajectory outcome entries under the name of the folder it ran in, so a run in a linked worktree landed under a throwaway worktree name and one repository's history split across many keys. The owner's audit of 2026-12-07 found the store's keys unstable for exactly this reason and directed every plugin to use the rule lighthouse already uses.

One function now names the repository: the folder that holds the git common directory when that directory's path ends in .git, otherwise the repository's top-level folder, and outside git the folder itself. The metrics store's repository folder, every envelope's repo and the repo of every outcome entry mitosis appends use it, so the main checkout, any linked worktree and any of their subfolders file under one name, the same name lighthouse files under. A checkout whose git directory lives elsewhere keeps its top-level folder's name, as lighthouse's rule gives it.

The default run directory keeps the folder mitosis ran in as its name, so two worktrees running the same input never share one run directory; the store's key and the run directory's name differ on purpose. Records already in the store stay where they were filed. Calling lighthouse to name the repository was rejected, because mitosis does not depend on it; reading the remote's URL was rejected, because a repository with no remote, or a fork, would change its key.

This reopens when lighthouse changes its rule, or when two clones of one repository on the same machine need records kept apart.
