# A relock runs the checks the fix reaches

Status: accepted. Amends 0033.

A relock under 0033 ran every acceptance test in every locked file of the MSP on the base, one at a time, and then the MSP's whole gate at the head, whatever the fix had changed. The case on record is a Flutter build the pipeline drove, relocked five times. Its MSP has 69 acceptance tests in 18 locked files, and four of the five fixes changed one locked file, which holds 13 of them. Each relock made 138 runs and took about 47 minutes, 3 hours 57 minutes over the five. The last one's logs show 69 base runs of about 32 seconds each, 36.5 minutes one at a time, and 69 runs at the head, 10.9 minutes four at a time.

A relock now runs only the acceptance tests held by the locked files whose content at the head differs from the content last proved, on the base and at the head, when all of this is true of every such file:

- It holds an acceptance test of the MSP that the gate runs. A changed helper or snapshot holds none.
- Its suffix is `.cjs`, `.dart`, `.js`, `.jsx`, `.mjs`, `.py`, `.ts` or `.tsx`. In these languages one file reaches another by naming it. In Go, Swift, Kotlin or C# files share code without naming each other.
- It is not `__init__` or `index`, which other files reach through the folder's name.
- `git grep` finds its name without the suffix, as a whole word in any letter case, in no other file with one of those suffixes, on the MSP's base and at the head. Only the exit code that means nothing was found counts, so a search that could not run is read as a file found.

In every other case the relock runs every test, as before. A name that is also an ordinary word, or that only a comment mentions, costs the full run and never the proof.

On the base side an unreached test could never have been refused. The base side compares two runs of a test, one with the locked checks as the head holds them and one with the content proved before, and refuses only when their results differ in a way that shows the check was loosened or broken. A test that reads no file differing from the content last proved has the same inputs in both, so its runs could cost time and decide nothing. The files are compared with the content last proved, not with every content proved before: a check put back to an earlier, weaker content beside a repair differs between the two runs, so its tests run and the relock refuses it.

The work side does give something up. The gate at the head is told that every other acceptance test of the MSP is `not-applicable`, unless the caller's `--gate-classes` already classes it, so a relock no longer refuses because an unreached test fails at the head. That failure is about the product and not about the repaired check, and a fix that changes only the product gets no relock at all. The caller proves those tests at the head it ships, as it does for such a fix.

The flags, the reply, the exit codes, the wording of every refusal, the lock record, the relock journal and the state and lock schemas are unchanged. The checkout that the lock stage and the base side each made, reset, set up and removed with their own copy of the same code is now made in one place.

The limit is a dependency the search cannot see: an import whose name is computed, a test that scans a folder, a TypeScript global declaration, a symbolic link to the changed file under another name, or a reader whose suffix is not listed, such as `.mts` or `.vue`. A check loosened through one of those is missed for the tests that read it that way. The changed file's own tests are still proved on both sides.

Three other shapes were turned down:

- Selecting single tests inside the changed file needs a parser for each language, and without one it misses a shared `setUp`, a helper or state at the top of the file. Two of the five fixes changed such helpers.
- One process per file would be the fastest, but an exit code for a whole file shows neither that a named test still exists and was not skipped nor that each test failed on the base. It needs a new command, a result format for each test and an adapter for each runner.
- Running the base side several at a time lets a test that collides with its neighbour exit 1, which the base side reads as failing without the work, so a loosened check could pass as proved. The gate's answer to a collision, a second run alone, would repeat every base run, because there a failure is the expected result. The base side stays one run at a time.

Replayed over the recorded plan, branch and five fixes, the rule selects 13, 16, 13, 13 and 13 of the 69 tests. From the recorded time of each run, that is 9.4 minutes for a relock of 13 and 11.7 for the one of 16, about 49 minutes over the five in place of 237. These times are computed: no whole relock of that build was run again.

This reopens when a check loosened through a dependency the search cannot see is relocked, when a project in an unlisted language shows what its full runs cost, or when the reached tests alone still take too long for a fix round.
