# A reached test that fails returns to the Lane that landed last

Status: accepted. Amends 0027 and 0041.

Under 0041 alone, an MSP whose change breaks an existing test is held back at once, and a session that did not build the work fixes it. The case under 0018 is the 24 suite findings on the 23 parts 0041 counts. About 11 were existing tests the spec's change had made stale, about 9 were real defects, and 4 were goldens or baselines. The Workers often knew. In the fireplace run year-meadow-chooser, Lanes 5 and 6 named six of the eleven failing files in their notes, and the write-set rule kept them from changing those files.

An exit of 1 from the reach command now gives one repair before the MSP is held, under the rule an acceptance repair already follows: once per fresh verdict, and not for an unchanged head already held. The repair continues its Lane's session as 0040 says and lands as an acceptance repair does. The gate and the reach stage then judge the new head, and an MSP still failing is held back with 0041's reason and the repair's failure joined to it.

The repair goes to the Lane that landed last, the ok Lane whose record finished latest, or the highest-numbered on a tie. Its clone was cut from the others' landed work, so its session has seen the most of the finished build. mitosis is told no failing file names, only an exit code and some output, so it cannot ask the Lane whose file a test reads. When the same verdict also owes a repair to a Lane whose acceptance test could not run, that one goes first, and the last Lane is still the last to land in the build that was judged.

The repair may change an existing test that asserts behaviour the spec changes on purpose, even outside its write-set, and must name it in its reply. Without that, the largest class of these failures could not be repaired at all, and the write is kept and reported as undeclared, so a reviewer sees it. It may loosen no other assertion. It may not write a snapshot, baseline, golden, allowlist or skip list, because those are what judges the work: such a write is still reverted and holds the MSP back. Test files that other MSPs' Steps list are named in the note to be left alone, since a write to one is a crossing.

The limits:

- A part whose only fix is a new golden is still held, and goes to the caller.
- An MSP whose acceptance repair landed first gets no second repair when its reached tests then fail: one verdict gives one round of repairs.
- A Lane that landed last may not own the defect, and repairs it from the finished build alone.

This reopens when a reach command prints the failing files in a form mitosis can read, so the repair can go to the Lane that owns each, or when recorded runs show the last Lane's repairs failing where the owner's would not.
