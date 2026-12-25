# mitosis

mitosis splits a batch of changes or a document into parts built in parallel, runs each part's acceptance tests against the finished work, and opens one pull request per part. These terms name what it records about itself.

## Metrics

**Metrics store**:
The folder tree on this machine, ~/.plugin-metrics or PLUGIN_METRICS_DIR, where mitosis and the tools around it write their events, run summaries and catalogues in one shared format.
_Avoid_: metrics database, telemetry file

**Metrics run**:
One invocation of the mitosis command, from the moment its run directory is known to its exit, recorded under one run id; a resume or a ship of the same run directory is a new metrics run.
_Avoid_: build, run directory

**Run summary**:
The one line per metrics run holding its totals and its own spend, replaced whole each time it is written.

**Catalogue**:
The file describing every event and field mitosis writes, its purpose and the objectives each field measures, copied into the metrics store.

**Own spend**:
The tokens and dollars of the model sessions a metrics run started, plus the invoking session's messages inside the run's span, never a child run's.
_Avoid_: total cost, tree cost

**Session id**:
The id mitosis gives one Worker dispatch or one structure call, which names that call's transcript.

**Child run**:
A metrics run of any tool whose parent is a mitosis metrics run, because a command mitosis started ran it.

**Caller window**:
The invoking session's messages timed between a metrics run's start and its summary, counted in mitosis's own spend.

**Repository name**:
The name every record of a metrics run is filed under: the main checkout's folder name, the same from the main checkout, any linked worktree and any of their subfolders.
_Avoid_: repo folder, worktree name

**Partial summary**:
A run summary written before its metrics run returned its exit code: when the dispatch ends, at a stop signal, or by the close of an abandoned run.
_Avoid_: incomplete summary, crash summary

**Interrupted Lane**:
A Lane whose Worker was still running when its metrics run stopped, recorded as such in the metrics store and never in the run's state.
_Avoid_: killed Lane, cancelled Lane

**Run lock**:
The lock a metrics run holds on a file in its run directory for its whole life, which tells a run whose process is gone from one still running.
_Avoid_: pid file, run marker

**Abandoned run**:
A metrics run whose process died before it could record its end, closed by the next metrics run of the same repository name once no process holds its run lock.
_Avoid_: orphan run, zombie run

## Pull requests

**Facts file**:
The JSON file mitosis writes for one MSP at ship, holding the title, problem, change, impact, testing and trade-offs facts that pull-request render --fields turns into the pull request's title and body.
_Avoid_: body file, pull request template

**Render probe**:
The call of pull-request render --fields that mitosis makes at the start of a run that names a type and subject, with each MSP's worst-case facts, so a missing, old or refusing renderer stops the run before any Worker is dispatched.
_Avoid_: preflight check, dry run

**Step commit**:
The one commit mitosis lands on an MSP's branch for a Step once its Worker replied ok and the Step's own acceptance tests did not fail, with the subject `<type>(<scope>): <step name>`. A Lane of one Step leaves those tests to the gate.
_Avoid_: lane commit, landing commit

**Partly-built MSP**:
An MSP with at least one Step committed on its branch and one that failed twice or missed a measured target, kept unpushed in the state partly-built so a resume continues at the failed Step.
_Avoid_: half-built part, failed MSP

## Worker clones

**Seed file**:
The `.worktreeinclude` at the root of the user's checkout, in gitignore syntax, listing the gitignored paths a project lets every Worker clone start with; without it nothing is seeded.
_Avoid_: include file, copy list

**Seeded path**:
A path the seed file matches that the repository ignores and does not track, copied by copy-on-write from the user's checkout into a Lane clone or the check-author's clone before its Worker starts; it never lands and never reaches the gate folder.
_Avoid_: warm cache, copied folder

## Referee and gate

**Referee**:
The checks that judge a Worker's work and everything they read: the locked checks, test configuration, snapshots, baselines, allowlists and skip lists.
_Avoid_: judge, oracle

**Locked check**:
An acceptance test a check author writes before the build, locked only when it fails on the feature base and passes against the check author's probe, and committed as the first commit of the branch of the one MSP whose Steps name it; a path a `- Locked:` line of the charter names is a locked check every MSP holds.
_Avoid_: frozen test, pinned test

**Guard**:
An acceptance test that passes with and without the work while another test of its Step fails without it, so it proves the work left that behaviour alone and not that the work exists. The lock accepts it, and at the gate it must pass against the finished work like any other test. A check a relock left unjudged is never one.
_Avoid_: regression test, no-op test

**Probe files**:
The files a check author's probe may write for an MSP: the files of that MSP's Steps and of every MSP it merges. Only probe writes there are overlaid when mitosis judges a locked check, and no probe write is committed.
_Avoid_: scratch implementation, stub files

**Lock commit**:
The commit holding an MSP's locked checks on top of the feature base: the first commit of that MSP's branch.
_Avoid_: test commit, base commit

**Relock**:
The proof a built run makes, on a caller's `--relock`, for a locked check a fix changed after the build: the changed check must be named, must hold no acceptance test of another MSP, must still fail on the MSP's base without the work wherever the locked check failed there, must not pass there where the locked check did not, and must leave the acceptance tests the change reaches passing at the MSP's head. The change reaches only the tests held by the locked files that differ from the content last proved when each of those files holds one and no other source file names it, and every acceptance test of the MSP otherwise. A relock that holds becomes the MSP's lock record at that head; one that is refused changes nothing. For a plan made from folded items, the files of the folded check-author Steps are the MSP's locked checks for a relock, although mitosis holds them at no other time, except a built-in referee path a lock stage wrote, which is proved as a check its lock stage wrote. A folded check no landed Lane's Steps write is an unjudged check and takes no part in the proof.
_Avoid_: unlock, second lock stage

**Unjudged check**:
A folded check changed on an MSP's branch while no Lane that writes it had landed, so a relock had no built content to compare. The relock names it and keeps its path in the run dir until a later relock settles it, and the gate of the later build refuses it when it passes on the MSP's base. A changed test file no Step lists is kept beside it, and a check that may read one is treated the same.
_Avoid_: skipped check, unproven check

**Relock journal**:
The file in the run dir, one per MSP, listing the commits at which a relock held. A commit the MSP's branch no longer descends from counts for nothing, and an MSP that merges another reads that MSP's journal beside its own.

**Referee path**:
A path the charter locks, a test-configuration file or snapshot anywhere, or a baseline, allowlist or skip list inside a test location; a Step's own locked acceptance file is handed to its Worker read-only, a built-in referee path in a Step's files goes to the lock stage of that Step's MSP, a charter-locked one there refuses the plan, and a committed write to one is restored and holds its MSP back.

**Built-in referee path**:
A referee path that matches a built-in referee marker, test configuration or a snapshot anywhere or a baseline, allowlist or skip list inside a test location, and that no `- Locked:` line of the charter names. When a Step's files name one, a check-author session writes it in the lock stage of that Step's MSP before any Lane, and the lock commit locks it.
_Avoid_: marker path, soft lock

**Gate folder**:
A clean checkout the gate runs an acceptance test in: a folder outside the Worker's worktree, written from the MSP commit's tree objects with git's settings pinned, holding dependency folders from the repository root or the gate setup command, or a node_modules folder an acceptance run installs, and reset to its target tree before every acceptance run. A gate makes up to as many as the build runs at once, never more than its tests after the first, and one more when a test is run again alone; one test runs in each at a time. It is not a git repository.
_Avoid_: gate tree, normalized worktree

**Foreign write**:
A Lane's change to a file another Lane of its MSP owns that lands after that Lane's commit; mitosis keeps it in its own commit on top, judges it at the gate as the branch holds it and names it in the result and the pull request.
_Avoid_: stray write, cross-Lane write, sibling write

**Reached test**:
A test the project already had that an MSP's change can affect, as the caller's reach command decides; the command runs once at the MSP's finished head, and one that fails there and passes on the base gets one repair by the last Step of the Lane that landed last, then holds the MSP back.
_Avoid_: affected test, regression suite

**Repair**:
One more turn of the Worker session that built the Step whose test failed, told which test failed and its output, in a clone that holds every Lane's landed work; a new session takes it only when that one cannot answer.
_Avoid_: retry, fix round

**Ignored file**:
A file in the Worker's worktree that the MSP's commit does not carry; it never reaches the gate, is listed in the MSP's `ignored` list and is never restored.
_Avoid_: stray, uncommitted write

**Held-back MSP**:
An MSP with an acceptance test still failing against the finished work after its repair, one per fresh gate verdict, or with a folded check still passing without the work after it, or with an existing test its change reaches failing after its repair, or whose whole change a repository hook refused, whose gate could not run or whose lock failed, committed on its branch in the state gate-failed and never pushed.

**Parked Lane**:
A Lane whose Worker stopped at a usage limit, or that was not dispatched after one, recorded parked-limit so a resume runs it.
_Avoid_: paused Lane, failed Lane

**Unreached target**:
A check that compares a measured number with a required target, which the Worker measured and could not reach within its brief's rules; the Worker marks it unreached-target in its reply's checks.
_Avoid_: failed test, flaky check

**Undecided Lane**:
A Lane whose Worker reported an unreached target, recorded needs-decision and never asked again in that run, whose measurements come back in the result line's decisions list for whoever started the run to decide.
_Avoid_: failed Lane, parked Lane

**Finding**:
One entry of the run's findings list: a Lane or MSP result, with its kind and its exit code; every kind but an undeclared write and a foreign write keeps the run from exit 0.

**Outcome entry**:
The line the gate appends to the trajectory file for one acceptance test, in the K6 shape receipts' trajectory store holds.

## Hand-offs

**Hand-off**:
A file or value one tool writes and another reads, such as the result line, state.json, a Worker's reply or an items file, each with one owned schema.
_Avoid_: interface file, output format

**Result line**:
The one JSON object mitosis prints as stdout's last line at every exit, holding the exit and its meaning and, for an exit with no run summary, the reason as its only attention line.
_Avoid_: result JSON, summary line

**Owned schema**:
The program's JSON Schema that fixes one hand-off's format, carried byte for byte in the contracts folder and checked by whoever writes and whoever reads the hand-off.
_Avoid_: contract copy, format spec

**Call schema**:
The schema mitosis passes to a model command through the schema placeholder, derived from an owned schema and never wider than it.

**Structured reply**:
The value a model command returns as the structured_output of its JSON result, the only part of a model's output mitosis reads.
_Avoid_: return line, last JSON line

**Re-ask**:
A second turn of the same model session, sent through the re-ask command with the schema errors of a reply that failed, whose reply is judged once more and never re-asked again.
_Avoid_: retry, re-dispatch

## Inputs

**Ask**:
A plain-text request for work, from one line to a few paragraphs, given one per line; mitosis plans each ask on its own and in parallel.
_Avoid_: task, prompt, crude input

**Spec**:
A document with sections that describes work, written by any author in any format.
_Avoid_: design doc, plan

**Own test**:
An acceptance test the Step it checks writes in the same Worker session as the work, its file part of that Step's files; every Step of a plan mitosis makes from a spec or asks writes its own tests.
_Avoid_: unlocked test, worker test

**Joint test file**:
A test file two or more Steps each add their own tests to, that none edits as other work and that is not declared a shared file; it keeps those Steps in one MSP and is never what puts them in one Lane, and mitosis joins what each Lane added when that Lane lands.
_Avoid_: shared test file, merged test file

## Plans

**Departure**:
A behaviour in which mitosis differs from the reference planner, the planner mitosis is built from; it stays only when a measurement or a reproduction shows the reference planner's behaviour failing where mitosis's does not.
_Avoid_: improvement, divergence

**Coupled pair**:
Two Lanes a coupling signal links, which mitosis names in the result and never orders itself.
_Avoid_: ordered pair, conflict

**Saved plan**:
A plan file mitosis builds as written, with the charter's locks and its check authors' files merged back into its locked list.
_Avoid_: plan replay

**Shared file**:
A file a caller declares as edited by many MSPs in separate regions; an overlap on it alone fuses no MSP and orders none.
_Avoid_: hub file, common file

**Integration order**:
The order to merge the MSPs that edit one shared file, or one file a proved repair changes in an MSP stacked with its own: producers first, then the longest remaining chain, then input order.
_Avoid_: merge queue, shared order

**Output tail**:
The end of a Worker's last reply, kept in its Lane record when no valid reply came back.
_Avoid_: raw output, log tail
