# An MSP leaves the build when the existing tests its change reaches pass

Status: accepted. Amends 0025 and 0028. Amended by 0042.

Nothing in a build ran a test the project already had. The gate runs only the acceptance tests the Steps name, each alone by file and name. The case under 0018 is 29 recorded runs: in 18 of them, 23 parts left a passing gate with existing tests red, and only review round 1 found them. On six of those parts the caller's own picker of affected tests, run at the commit the gate passed, listed all 20 failing test files. On two of five parts read closely the Workers had named the red tests in their notes, returned ok, and the MSP shipped, because mitosis reads a reply's status and not its notes.

`--reach-command` gives the caller one command that runs once per MSP, after the gate has judged with no acceptance test failing and the pre-commit hook has refused nothing. It runs in a detached worktree of the finished head that holds only committed files, with dependencies prepared as the gate prepares them. Exit 0 means that no existing test the change reaches fails at the head that passes on the base. Exit 1 means that one does, with its name in the output, and holds the MSP back as `gate-failed`. Any other exit means that nothing could be judged.

The command, and not mitosis, decides which tests the change reaches and compares them with the base. Which test reads which file depends on the language and the project, and the caller already has that answer. The comparison is needed because suites are often red before the change: of the failures in recorded suites, 20 of 37, 3 of 5 and 4 of 5 also fail on the base, and a stage that held an MSP on those would hold work that broke nothing.

The stage runs once per MSP and never per Lane. An earlier per-Lane run of affected tests took 59 percent of a measured build's elapsed time, and a Lane is a partial tree, so a test can be red there only because its sibling has not landed.

A run that judged nothing never holds the MSP, as 0025 says of an acceptance test that could not be judged: a missing tool is no verdict on the code. Its sentence is kept in the MSP's repair list and in an attention line, so the caller knows the tests were not judged. The gate's inputs include the command only when one is given, so a gate recorded without it keeps its hash, and one recorded before the flag was added is judged again when the resumed run pushes. An MSP that a run without the flag left committed and unpushed is not judged again by a resume that also does not push: it is judged when a resume pushes it. Without the flag a run behaves as it did.

Three other shapes were turned down:

- Reached tests as gate properties. The property schema is closed and needs a test's name, and which tests are reached is known only once the command runs.
- A run in the gate's pinned folder. It is no git work tree, so the command could not ask git what changed, and it leaves out writes outside the write-set, so it would judge an existing test a Worker updated by its old text.
- mitosis reading imports to choose the tests itself. That needs a reader for each language, and 0039 records what a search by name misses.

The cost is one run of the reached tests for each MSP. At an MSP's size the picker often selects nearly the whole suite, which took 2 to 45 minutes on recorded projects. This reopens when recorded runs show the stage finding nothing over a run of builds, or its time outweighing the review round it saves.
