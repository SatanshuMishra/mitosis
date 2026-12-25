# A target the Worker measured and cannot reach goes back to the caller

Status: accepted. Amends 0026 and 0040, and 0043.

In a recorded run, one Lane had to bring a drawing engine's memory use down to half of what it was. Its Worker built for 3 hours and 7 minutes and reported 30 of 32 checks passing, with two memory checks over their limits. mitosis then built the Lane a second time in a fresh clone. The second brief held one sentence about the first attempt and none of its measurements. After 72 more minutes the same two checks failed, at 65.7 MB against a target of 37.5 MB at one screen size. The run parked for the owner after it had been going for hours, with a question the first attempt could already have raised: is half the right target? The lead session that finally raised it needed 17 minutes of measuring and arithmetic.

Two things were missing. A reply had no place for what was measured, and mitosis treated a target that cannot be reached like a mistake that a second attempt might fix.

A Worker's reply may now list its failing checks in checks. Each entry names the check, what was measured, the target and what was tried, and has an outcome. `failed` is any check that still fails. unreached-target is only for a measured number, such as memory, size, speed or coverage, that the Worker measured and cannot bring to its target within the brief's rules. The values are plain text that mitosis never parses, so the rule holds for any language or test runner.

Every second attempt is told that list and asked for a different approach. This covers a Step asked again in its session, a Step whose session was lost, a Lane of one Step built again in a new session, a repair that moves to a new session, and a check-author that starts again.

A reply with any unreached-target entry is never asked again and never given to a new session in that run. This holds for a first attempt, a second attempt and a reply that also lists `failed` checks. It holds for a reply that says ok, because a Worker that names a missed target has not done the work. The Lane ends `needs-decision`, the run exits 23, and the result line's decisions list carries every check the reply listed.

How this meets `partly-built`: the Steps committed before the missed target stay on the branch, and the MSP still ends `partly-built`, because that state is what tells a reader the branch holds work and lets a resume continue there. The Lane and the Step are `needs-decision`. Exit 23 ranks above the 10 of `partly-built` and the 11 of `blocked`, so the exit code asks for the decision first. The more severe findings, a referee write, a crossing, a held-back MSP and a failed ship, still set the exit code. decisions is in the result whatever the exit, so a caller reads the list and not only the code.

A usage-limit stop still wins, because its Worker did not finish. A Worker that exited 0 with a valid reply did finish, so a check that merely mentions a usage limit does not park it.

A repair that misses a target does not go to a new session. Its Lane is already built and stays `ok`, the MSP keeps the gate's verdict and exit 21, and the measurements are in the MSP's `repair` list and reason. A check-author that misses one is not started again, and the measurements are in the reason of its failed lock.

A reply is text from a model, so what it can do to the next prompt is limited. A reply holds at most 50 checks of at most 1000 characters a field, a prompt shows about 4000 characters of them and counts the rest, and NUL bytes are dropped where a command's arguments are filled. A Worker command that cannot be started now fails its Lane, where it used to stop the run with exit 4.

Rejected:

- A time limit on a Lane. It would have stopped the recorded Lane without saying why, and would stop slow work that is going well.
- Reading measurements out of test output. Every runner prints them differently, and a parser would tie mitosis to a stack.
- One more attempt with the measurements before asking. The recorded second attempt spent 72 minutes on the same two failures.
- Ending the MSP in a new state. The branch is as partly built as after any other failure, and callers already know that state.
- Always sending an empty decisions list. Callers check the result against strict copies of its schema, and a key present only when needed leaves every other run readable by a caller not yet updated.

The limits:

- mitosis takes the Worker's word that a target cannot be reached. A Worker that gives up too early costs the caller a question where it used to cost a second attempt.
- `--resume` builds an undecided Lane again without telling it the measurements. The caller is expected to change the target or the brief first, which makes a new plan.
- Exit 23 had an older meaning, the lane-cycle finding, that an earlier release removed. A caller that still holds that meaning would misread it.
- No real model was run. The behaviour was shown with stand-in Workers, so how often real Workers use unreached-target, and how well, is not measured.

This reopens when recorded runs show Workers reporting unreached-target for targets a second attempt would have reached, or decisions that a caller always answers the same way.
