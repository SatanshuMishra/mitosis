# A repair continues the session that built the Lane

Status: accepted. Amends 0027 and 0028.

A Lane whose acceptance test failed at the gate was repaired by a new Worker session. That session had the Lane's brief and a note naming the test, and nothing the builder had learned: which files it read, what it tried, why the work has the shape it has. The case under 0018 is 29 recorded runs. Review found 177 real defects in the work those builds handed over, each was fixed by a session that had not built it, and the fixes drew 78 more. Those were review's fixes and not the gate's, but they start from the same place as a gate repair does: a brief and a complaint. The lock stage already continues a check-author's session when a lock is refused, so mitosis has the means.

A repair now continues the session recorded for the Lane. mitosis cuts the Lane's clone again at the same path, from the branch that holds every Lane's landed work, and calls the re-ask command with that session's id and the repair note as the prompt. The prompt leaves the task text out, because the session has it, and opens with one sentence saying that mitosis judged the finished build and that the clone now holds every Lane's work. The Lane's record keeps its session id.

A new session takes the repair, exactly as before, in these cases:

- The run has no re-ask command, or the Lane's record holds no session id or no reply that reported ok.
- The continued call gives no valid reply, or reports failed. The clone is cut again first, so nothing the first call left behind lands. Its call files carry `.repair.retry` in their names, beside the first call's.

A usage limit in the continued call parks the MSP and starts no new session. One fresh gate verdict still gives one repair, whichever session takes it, and every note keeps its wording.

The limits are the session's own. One near its context limit has little room to work in, and one resumed more than an hour after it ended reads its history again at full price, because the prompt cache has gone cold. A session that reports failed for a good reason costs one more session before the MSP is held.

One other shape was turned down: handing a new session a summary of the old one. The summary is written before anyone knows what failed, so it leaves out what the repair turns out to need, and it costs a call of its own.

Whether a continued session repairs better than a new one is not measured here. This reopens when recorded runs show continued repairs held back as often as new ones were, or at a higher cost.
