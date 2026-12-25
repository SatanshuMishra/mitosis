# A Lane is one Worker session, asked for one Step a turn

Status: accepted. Amends 0026, 0028, 0040 and 0042.

Under 0026 one session built every Step of a Lane before mitosis looked at any of them. In a recorded run that upgraded a Flutter app one Lane held twelve Steps. Its session worked for 3 hours and 7 minutes, was summarised by Claude Code during that time, and read 83 million cached tokens. When two checks failed at the end, nothing landed, and no record of the run showed how far the Lane had come.

A Lane is still one Worker session, and mitosis now asks it for one Step a turn. The first turn carries the Lane's whole brief and names the first Step. When that turn replies ok, mitosis runs the Step's own acceptance tests with the gate's code, against a commit made from the clone, and lands one commit for the Step on the MSP's branch. The next Step is a further turn of the same session in the same clone, sent through the re-ask command. A Step with no acceptance test lands on its ok reply. A Lane of one Step is unchanged: its prompt and its number of calls are as before, and its tests run at the gate alone.

A new session for every Step was refused. 0026 measured that a session per Step, together with two other stages, doubled the cost of a small task. A further turn keeps the context and the prompt cache the session already has.

A Step whose Worker reports failure, or whose tests exit 1, is asked for once more in the same session with the reason and the output. If it fails again the Lane stops. The commits of the Steps before it stay on the branch, later Steps are not started, and a resume continues at the failed Step. An MSP with a committed Step and a failed one ends `partly-built`, with exit 10. It is not gated or pushed, and its consumers stay blocked. A test that cannot run is asked about once and then left to the gate, which already ships it as inconclusive.

A new session takes the next Step, in a clone of the branch, only when the old one can no longer continue well. No number of Steps or minutes decides it. There are three signs:

- The session's transcript holds a compact boundary line, so Claude Code summarised it.
- The last request of the last turn was larger than half of the model's context window.
- The session cannot be continued at all.

The first two were chosen from recorded files, with no new model call. In all 103 recorded Worker replies that were read, `usage.iterations` held only the last request, so its input and cache tokens are the size of the last prompt, and `modelUsage` gave the context window. No reply said whether the session was summarised; only the transcript does. The transcript of the twelve-Step session holds five such lines, each at between 367,000 and 378,000 tokens of a window of 1,000,000. The size alone would therefore never have fired there, which is why both signs are read.

A repair at the gate follows the Step. A failing acceptance test goes to the session that built the Step naming it, and Steps that share a session are asked about in one turn. A failing reached test goes to the last Step of the Lane that landed last. The rule of one repair for each fresh verdict stays.

A Step may write any file of its Lane's write-set, not only its own files. One session owns them all, and a later Step often has to correct an earlier one. A narrower set would have kept that correction out of the gate.

What was measured is the recorded evidence above, and the behaviour of the new code with stand-in Workers. What was not measured is the cost, the time and the quality of real Lanes built one Step a turn. No real model was run.

The limits:

- In a Lane of several Steps an acceptance test runs once at its Step and once more at the gate, where 0028 had one run.
- An acceptance test whose file only a later Step writes is left to the gate.
- The transcript is found at the path Claude Code uses today. If it moves, or the Worker is not Claude Code, only the size and the failed continuation are read.
- The Step's check that cannot be made, because git or the gate setup failed, lands the Step with that reason in its record and leaves the verdict to the gate.

This reopens when recorded runs show that Lanes of several Steps cost more than they did under one turn, or that sessions fail Steps late in a Lane without any of the three signs.
