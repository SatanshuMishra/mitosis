# A folded check is run on the base, and a relock names the checks no Lane built

Status: accepted. Amends 0024, 0028 and 0033.

A relock compared every folded check with the commit the MSP's Lanes landed. In a recorded run that upgraded a Flutter app the one Lane failed and landed nothing. A lead session committed its work and a changed test on the branch, and the relock exited 2, which its caller read as a failed session and discarded the lead's decision. The next lead put the branch back at the lock commit to get past it.

Leaving those checks out of the relock was not safe alone. Under 0028 the gate ran each acceptance test once, against the finished work, so a rebuild with `--resume` accepted a folded check a lead had emptied to an assertion that always passes. A reproduction on 0.28.0 shipped that check.

A relock now judges a folded check only when a Lane whose Step writes it recorded a commit. The others have no built content. One whose content differs from the MSP's base is unjudged: the reply lists it under the key unjudged, which is absent when there is none, and the exit stays 0 when nothing else is refused, whether or not the caller named the path with `--repairable`. The lock stage's and the charter's checks are judged as before, and a Lane commit the branch no longer reaches is still exit 2. While some Lanes have not landed, the relock leaves their acceptance tests out of its run at the head, unless the test is in a locked check. The branch never moves.

The unjudged paths are kept in the run directory, in `relock/unjudged-msp-<n>.json`, and are saved when the relock is refused too. They count whatever happens to the branch, because the lead of the recorded run reset it and a change can be put back from a bundle. Only a later relock clears one, by proving the file or finding it as the MSP's base or a producer holds it. They are not in `state.json`, for the reason 0033 gave for its journal: callers hold byte copies of the state schema, and a new key there would stop an older caller from reading the run.

The gate now runs a folded or unjudged check a second time, on the MSP's base with the acceptance files, the check-author's files and the locked files as the finished head holds them. The exit code is recorded in the property's reverted field, which the schemas already hold, and a resume at the same head uses it again.

- Exit 1 is a failure without the work, and the verdict against the finished work stands.
- Exit 0 is `inert`, a class the schemas already hold. It gets the Lane's one repair and then holds the MSP as `gate-failed`.
- Any other exit shows nothing. The property keeps its verdict with that reason, or is `inconclusive` when a relock recorded it as unjudged, which ships and is reported.

A check its own Lane wrote that passes on the base stays a guard, as 0024 says of the lock, when another folded check of its Step exits 1 there. It passes, and the pull request says it passes with and without the work. A check a relock recorded as unjudged gets no such allowance.

A check can also be emptied through a file it reads. A relock therefore records, beside the folded checks, a changed file in a test location that no Step lists. The gate lays the recorded files on the base too, and uses the rule 0039 gave the relock to say which checks may read them: when a recorded file holds no acceptance test, or another source names it, every folded check of the part is treated as unjudged. One changed helper, or one unrelated test a lead repaired, so ends the guard allowance for the whole part.

Refusing every folded check that passes on the base was turned down. Specs list behaviour that must stay the same, and 0024 records a build that lost all 7 of its Lanes to 17 such rows out of 68.

The limits:

- mitosis reads an exit code and nothing a runner prints. An acceptance command that exits 1 when an import is missing makes an emptied check that still imports the new module look like one that failed. Only a command that keeps exit 1 for a failed assertion lets the gate tell them apart. The caller's review still reads every path under `unjudged`.
- A helper outside every test location, or one a Step lists as its own work, is not recorded. The second cannot be told from the builder's work a lead commits.
- A Lane that empties one check beside a sound one of the same Step ships it as a visible guard.
- Every folded check the failed Lane itself wrote counts as unjudged once a lead commits it: on a copy of the recorded run the relock listed 23, and two more test files no Step lists. One that rightly guards unchanged behaviour is refused by the next build, and the caller classes it through `--gate-classes`.

The cost is one more run of each folded check for each fresh gate, several at a time as the gate runs them, with the unjudged ones last and alone. On the build 0039 measured, 69 checks at about 32 seconds each and four at a time, that is about 10 minutes, computed and not run. A collision between base runs can only turn a pass into a failure, so it can hide a check that proves nothing and never refuse a sound one.

This reopens when the base runs find nothing over a run of builds, when a sound check is refused, or when acceptance commands can report a failed assertion apart from a failed import.
