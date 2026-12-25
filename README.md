# mitosis

mitosis takes work that one agent would grind through serially, splits it so
several agents run on it at once, and produces pull requests a human can
merge without discovering that the parallelism broke something. It validates
the input, schedules the split, prepares a worktree and branch per piece,
builds each Lane in its own clone of that branch, lands only the Lane's
write-set, gates the result, reconciles what was
actually written against the git log, and opens one pull request per
piece, stacked on its predecessor where one exists, or pushes each piece's
branch and hands back its pull request's title and body for the caller to
open.

## Inputs

mitosis takes exactly one of three inputs, and needs nothing else to run:

- `--items`, a JSON array of Steps, handed to it directly.
- `--spec`, a document in any format, which mitosis decomposes into that same
  Steps array, each Step with its task, in one structure call before
  scheduling.
- `--asks`, an asks file, one ask per line, each planned by its own call
  through `--decompose-command`.

All three converge on the same items format before anything downstream runs.
On `--spec` and `--asks` each Step writes its own acceptance tests: mitosis adds
every test file a Step's acceptance names to that Step's files, unless the
charter locks it, so a plan mitosis makes has a lock stage only for an MSP
whose Steps name a built-in referee path.

The file `--items` names is read through mitosis's own items schema,
`schemas/mitosis-items.schema.json`, which accepts every file h12 accepts and
the reference planner's Steps: a Step carries `name`, `files`, and `task` or
`text`; `source`, `acceptance` and `spec_ref` are optional. `source` names the
document by absolute path and SHA-256. A file that fails it is refused with
exit 3, each error named with its Step, before anything is planned. Two Steps
that build a validator and then its command-line flag:

```json
[
  {
    "name": "validate-manifest",
    "task": "Add validate_manifest(path) to app/manifest.py, returning one error per missing key.",
    "files": ["app/manifest.py", "tests/test_manifest.py"],
    "source": {
      "path": "/work/app/docs/specs/manifest.md",
      "sha256": "4bc2c86cd92744fbb47c8f13e04a42d78fec19f8c032ab091e4a8255720346c8"
    },
    "acceptance": [
      {"file": "tests/test_manifest.py", "test": "a_missing_key_is_reported_by_name"}
    ],
    "spec_ref": ["1.1"],
    "complexity": "simple"
  },
  {
    "name": "validate-flag",
    "task": "Add --validate to app/cli.py, printing those errors and exiting 1 if any.",
    "files": ["app/cli.py", "tests/test_cli.py"],
    "source": {
      "path": "/work/app/docs/specs/manifest.md",
      "sha256": "4bc2c86cd92744fbb47c8f13e04a42d78fec19f8c032ab091e4a8255720346c8"
    },
    "acceptance": [
      {"file": "tests/test_cli.py", "test": "validate_exits_one_on_a_bad_manifest"}
    ],
    "spec_ref": ["1.2"],
    "after": ["validate-manifest"],
    "complexity": "simple"
  }
]
```

## What it never does

mitosis does not merge. Merging is a judgment call — review passed, CI green,
blast radius acceptable — and that judgment stays with a human.

mitosis does not run the full test suite; continuous integration does that, on
the pull request it opens. With `--reach-command` it runs the existing tests
an MSP's change reaches before that MSP ships. It does not name a model, hold an API key, or link
an SDK — every model invocation is a subprocess spawned from a command
template the caller supplies. And it does not judge a document's quality: it
reports how cleanly a document decomposed, and never refuses one.

## Install

mitosis installs as a Claude Code plugin from this repository. Add the
repository as a plugin marketplace, install the plugin, then restart Claude
Code:

```bash
claude plugin marketplace add SatanshuMishra/mitosis
claude plugin install mitosis@mitosis
```

The plugin carries the skill and the eighteen modules it runs — `core.py`,
`shape.py`, `decompose.py`, `run.py`, `isolation.py`, `pr_facts.py`,
`mitosis.py`, `metrics.py`, `spend.py`, `metrics_writer.py`, `referee.py`,
`outcomes.py`, `handoff.py`, `recon_text.py`, `step_names.py`,
`asks.py`, `own_tests.py`, `joint.py` — the two data files they read,
`prices.json` and `catalogue.json`, the `contracts/` folder beside the
modules, which holds byte-identical copies of the program's
`contracts/validator.py` and of every owned schema mitosis writes or reads,
and the `schemas/` folder beside `contracts/`, which holds mitosis's own items
and recon schemas.
They need Python 3.9 or later. A run that names `--pr-type` and
`--pr-subject` also needs the pull-request command, 0.3.0 or later, on PATH
or named with `--render-command`, because mitosis writes no pull-request text
itself.

To update, refresh the marketplace, update the plugin, and restart:

```bash
claude plugin marketplace update mitosis
claude plugin update mitosis@mitosis
```

An installed copy only updates when the plugin's version changes, and every
release changes it; `CHANGELOG.md` lists them.

Without Claude Code, copy the nineteen modules, the `contracts/` folder and
the `schemas/` folder into one directory and invoke `mitosis.py` by path. The
modules import one another and `handoff.py` loads `contracts/validator.py` and
the schemas in both folders beside it, so they must stay side by side.

## A worked invocation

```
python3 mitosis.py \
  --items items.json \
  --charter CHARTER.md \
  --feature-branch main \
  --dispatch-command "claude -p {task} --model {model} --session-id {session_id} --output-format json --json-schema {schema} --permission-mode bypassPermissions" \
  --reask-command "claude -p {prompt} --resume {session_id} --model {model} --output-format json --json-schema {schema} --permission-mode bypassPermissions" \
  --acceptance-command "python3 -m unittest {test}" \
  --pr-command "open-pr --branch {branch} --base {base} --title {title} --body {body}" \
  --pr-type feat \
  --pr-scope manifest \
  --pr-subject "validate manifests from the command line" \
  --pr-why "A bad manifest should fail before it ships." \
  --pr-impact "A release with a bad manifest now stops at validation." \
  --tier-model top=model-a \
  --tier-model cheap=model-b
```

mitosis composes no pull-request title or body. At ship it writes each MSP's
facts to a facts file, runs pull-request render --fields on it, and uses the
title and body render printed unchanged; when render refuses the facts, that
MSP ends `ship-failed` with render's problem as its reason, and the facts are
never reworded and retried. The title is `<type>(<scope>): <subject>` from
`--pr-type`, `--pr-scope` and `--pr-subject`. Render writes the body from
mitosis's facts: Problem from the `--pr-why` lines; Change, one entry per
Step from its task's first sentence; Impact from the `--pr-impact` lines, or
the `--pr-blast-radius` sentence when none is given; Testing, one row per
acceptance test saying what the gate proved, with a Not run row and its
reason for each test left unproven; and Trade-offs and open problems, for
what reconcile, stacking or the build found. `--pr-door` is still accepted
and no longer reaches the body.

An MSP that changes a test file also gets a `Test files` row in Testing,
counted between its base and its head: `3 changed, 120 lines added and 480
removed; 2 new, 310 lines; 1 removed`. A clause that counts nothing is left
out, a binary file is counted with no lines, and a renamed file counts as one
new and one removed. A test file is one under a `test/`, `tests/`,
`__tests__/`, `spec/`, `specs/`, `e2e/`, `testdata/` or `integration_test/`
folder, or one named `test_*`, `*_test.*`, `*.test.*` or `*.spec.*`, in any
letter case. The row is told only where the table has room for it: a table
it would take past twelve rows or 250 words is left as it is, so no
acceptance result is ever folded away for it, and a count git cannot make
costs the row and never the pull request.

Every run that names `--pr-type` and `--pr-subject`, `--plan-only` and
`--no-push` included, needs `--pr-impact` or `--pr-blast-radius`, and runs
render on each MSP's facts before any Worker is dispatched, so a missing
pull-request command, one older than 0.3.0 or a refusal stops the run before
a build is paid for.

Every Lane is one Worker session that builds the Lane's Steps in Step order,
one turn per Step. When a Step's turn replies ok, mitosis runs that Step's own
acceptance tests against the work so far and lands one commit for it on the
MSP's branch, with the subject `<type>(<scope>): <step>`, from `--pr-type` and
`--pr-scope`, or `chore` with no scope when the run names none, and the first
sentence of the Step's task as the body. A Step without an acceptance test
lands on its ok reply. A Lane of one Step runs its tests at the gate alone.
Steps share a Lane exactly when they share a file other than a joint test
file, described under "Test files several Steps add to". When a Lane holds
Steps of several planned parts, which are Steps with different `msp` tags or
untagged ones, mitosis prints one line before the first Worker starts. It
names the parts and what joined them: each shared file with its Steps, an
`after` chain or a contract group. The report's Split shape section repeats it.

The next Step's turn continues the same session, through `--reask-command`, in
the same clone. It gets a new session, in a clone of the branch that holds the
committed Steps, only when the session can no longer continue well: its
transcript shows that it was summarised, its last prompt was larger than half
of the model's context window as the reply reports it, or it cannot be
continued at all. A Step whose Worker reports failure, or whose tests fail, is
asked for once more in the same session with the reason and the output. When it fails
again the Lane stops there: the commits of the Steps before it stay on the
branch, the later Steps are not started, and the MSP ends `partly-built`, with
exit 10. It is not gated, pushed or given a pull request, its reason names the
committed Steps with their commits, the failed Step and the Steps not started,
and `--resume` continues at the failed Step. An MSP whose failed Lane committed nothing
and that holds no other commit ends `blocked`. The state file and the JSON
result carry one row per Step, with its state, commit, session and reason.
`docs/adr` holds the reasons.

Leave out `--pr-command` and mitosis pushes each branch, opens nothing, ends each such MSP `pushed`, and records
the title and body in the run's state and in its JSON summary, so the caller
opens each pull request itself:

```
python3 mitosis.py \
  --items items.json \
  --charter CHARTER.md \
  --feature-branch main \
  --dispatch-command "claude -p {task} --model {model} --session-id {session_id} --output-format json --json-schema {schema} --permission-mode bypassPermissions" \
  --reask-command "claude -p {prompt} --resume {session_id} --model {model} --output-format json --json-schema {schema} --permission-mode bypassPermissions" \
  --acceptance-command "python3 -m unittest {test}" \
  --pr-type feat \
  --pr-subject "validate manifests from the command line" \
  --pr-why "A bad manifest should fail before it ships." \
  --pr-impact "A release with a bad manifest now stops at validation." \
  --tier-model top=model-a \
  --tier-model cheap=model-b
```

Run `python3 mitosis.py --help` for every flag; this is one path through it,
not the full surface. These flags shape how the plan splits the work, where a
run keeps its state, how Workers are confined and how the gate judges a
property:

| Flag | What it does |
|---|---|
| `--shared-files LIST` | comma-separated files that MSPs may each edit without being fused; an entry matches a path equal to it, a path ending in a slash and the entry, or a path it matches as a case-sensitive glob; an overlap only on such a file makes no MSP, Lane edge or scheduling conflict, is listed in the coupling review, and the plan records the order to integrate each file two MSPs edit; a Worker's write into a shared file another MSP declares is reported and is not fatal |
| `--worktree-root PATH` | places each MSP's worktree in a folder named after its slug under PATH, read against the repository root, in place of the run directory's trees folder; a second live run on the same branch is refused with exit 5, and a small record in the repository's git folder lets a later run take the branch from a stopped tree; a PATH that cannot be created, or a `--worker-write` path that is, holds or lies inside it, refuses the run with exit 3 before any Worker starts |
| `--no-run-dir` | keeps the plan, state, logs and clones in a private temp folder removed before mitosis exits, whether the run shipped, failed or was refused; `--run-dir` is ignored, `--resume` starts from nothing, each Worker's standard output is printed before the report, and the result line carries no run directory; the branches and worktrees stay, at `--worktree-root` or where a run of the same input keeps them |
| `--worker-sandbox` | runs every Worker under sandbox-exec, refusing file writes outside its clone, a private temp folder, its session transcript folder, /dev/null, /dev/tty, /dev/fd and each `--worker-write` path, and refusing a signal to any process outside its own sandbox; it also runs the gate's setup and acceptance runs and the lock stage's checks under sandbox-exec, refusing writes outside their clean checkout, a private temp folder and each `--worker-write` path, so a `--gate-setup` that needs another writable path names it with `--worker-write`; a host without sandbox-exec refuses the run with exit 3 before any Worker starts |
| `--worker-write PATH` | one more path a sandboxed Worker, gate run or lock-stage check may write under; repeatable; a path that is, holds or lies inside the run directory, the repository or its git directory refuses the run with exit 3 |
| `--reach-command TEMPLATE` | runs the existing tests an MSP's change reaches, once per MSP after its gate passes, in a clean checkout of the finished head; the placeholders are `{worktree}`, `{base}`, `{msp}` and `{run_dir}`; exit 1 holds the MSP back as `gate-failed`, and an exit other than 0 and 1 judges nothing and never holds it |
| `--gate-classes PATH` | a JSON list of `{test, class, reason}` objects classing a property `not-applicable`, covered-elsewhere or `removed`, judged without a run and kept out of the plan id |

## Model replies and owned hand-offs

Every model call is a command template, and each reply has an owned schema
in `contracts/`. `--dispatch-command` and `--decompose-command` must each
carry `{schema}`, the call schema the reply must
meet as structured output, as JSON text, and `{session_id}`, the session a
re-ask resumes; a template missing either is refused with exit 3 before
anything is built. Any run that calls a model also needs `--reask-command`,
offered `{prompt}`, `{session_id}`, `{schema}` and `{model}`, and refused
with exit 3 when it is absent or lacks one of the first three.

mitosis reads each reply only from the structured_output field of the JSON
object the command prints, never from prose. A reply that is missing or fails
its owned schema is asked again once, through `--reask-command`, in the same
session, with the schema errors as `{prompt}`. A reply that still fails ends
that Worker's Lane, or that structure call, as failed, naming the
errors; it is never defaulted, skipped, coerced or cut short. With Claude
Code, the two templates are:

```
claude -p {task} --model {model} --session-id {session_id} --output-format json --json-schema {schema} --permission-mode bypassPermissions
claude -p {prompt} --resume {session_id} --model {model} --output-format json --json-schema {schema} --permission-mode bypassPermissions
```

The structure template takes `{prompt}` in place of `{task}`, or reads the
prompt from stdin.

Every hand-off mitosis writes is checked against its owned schema in
`contracts/` immediately before it is written: h8 for the result line, h9 for
the run state, k2 for the lock record, h15 for each pull request's facts file
and k6 for each `--trajectory` outcome entry. Render's reply is read through
h16, and Worker and structure replies meet h10 and h10b. A run
state, result line or lock record that fails stops the run with exit 15, its
schema errors named and nothing written for it. A facts file that fails is a
render refusal, so its MSP ends `ship-failed` with the errors as its reason,
and outcome entries that fail are not appended; the MSP records the errors as
its trajectory error. A pull request is recorded only as
the http or https URL the pull-request command prints on its last line; any
other last line ends that MSP `ship-failed`.

## Workers build in their own clones

Each Lane's Worker builds in its own clone of its MSP branch, under the run
directory's `clones` folder, with its own git directory and object store and
no remote. The MSP worktree is mitosis's own checkout, where no Worker runs,
so no Worker can reach the refs, settings or objects mitosis reads. When the
Worker exits, mitosis reads the Lane's write-set from the clone's files,
without running git in the clone, writes those paths into its checkout and
commits them as the Lane's landing; a write-set path behind a symbolic-link
folder fails the Lane. A file changed outside the write-set is replayed into
mitosis's checkout as an uncommitted change and judged by reconcile alone, a foreign write aside:
an undeclared write is kept and reported and does not set the run's exit code, and a
referee write is reverted and exits 9. A file that is new and outside the
write-set is replayed only when the Worker's reply names it in
files_changed: one the reply does not name is left out of the branch and
listed under left_out in the Lane's record, the MSP's reconcile record
and the pull request's trade-offs. It is no finding and never holds an MSP
back, and a repair of that Lane is told which were left out. So a folder a tool drops into a Worker's clone never reaches
a pull request. The gate and every acceptance run see such a path as it stood when
the Lane started, a foreign write aside, so an uncommitted helper never makes
a test pass. A Lane
does not see a sibling's uncommitted writes.

Without `--worker-sandbox` the clone keeps git state apart, but a Worker can
still write any path the caller's account can; with it, the JSON result's
`sandbox` reads sandbox-exec instead of `off`. The sandbox also wraps every
later command that runs Worker-written code: the gate's `--gate-setup`
and acceptance runs, and the lock stage's checks.
Each may write only the clean checkout it runs in, `gate/msp-<n>/checkout-*`
or `lock/msp-<n>/checkout-*` under the run directory, a private temp folder beside
its log folder, `gate/msp-<n>.tmp` or `lock/msp-<n>.tmp`, passed as TMPDIR,
and each `--worker-write` path. Each clean checkout a gate makes after its
first has a temp folder of its own, `gate/msp-<n>.slots/<k>.tmp`, and the
gate removes `gate/msp-<n>.slots` when it ends. A
`--gate-setup` that writes anywhere else names that path with
`--worker-write`. mitosis's own logs and state stay outside every write
grant, and no sandboxed command may rename, remove or replace the clone,
checkout, temp or transcript folder it writes into, only fill it, so a
symbolic link it leaves never redirects a later write by mitosis. A
`--worker-write` path that is, holds or lies inside the run directory, the
repository's working tree, its git directory as `git rev-parse
--git-common-dir` reports it (the main checkout's, for a linked worktree), or
a folder mitosis places MSP worktrees in, compared by resolved real path,
refuses the run with exit 3 before any Worker or model call, naming the one it
overlaps. No sandboxed process may signal a process outside its own
sandbox, so a Worker, an acceptance test or a check cannot end another
run's processes or mitosis's own. When a Worker, gate or lock-stage command exits, mitosis ends
its process group and, under `--worker-sandbox`, every process left in that
run's sandbox before reading anything the run could change, and keeps ending
them until none is left. Every git call mitosis makes
drops the environment variables that shape a diff, widen a pathspec, locate
another repository or point at other objects.

## Warm Worker clones

A Worker's clone holds no gitignored file, so it starts cold: no virtual
environment, no build cache, no downloaded native library. A project opts in
by writing a `.worktreeinclude` at its repository root, in gitignore syntax,
the same file worktrunk and Claude Code read. mitosis copies each listed path
that the repository ignores and does not track into every Lane clone and the
check-author's clone, by copy-on-write only (`clonefile` on macOS APFS,
`cp --reflink=always` on Linux), never a plain copy, a hard link or a symbolic
link.

```
.dart_tool/
third_party/llamadart-native/
```

A Python virtual environment, a secret-looking name (`.env`, `.env.*`,
`*.pem`, `*.key`, `*.p12`, `*.pfx`, id_rsa, id_dsa, id_ecdsa,
id_ed25519, `.npmrc`, `.netrc`, `.pgpass`, `.envrc`, `.git-credentials`,
`*.jks`, `*.keystore`, `key.properties`) and a copy holding a symbolic link
that leaves the clone are refused, and so is any path inside a virtual
environment. A listed folder that holds a secret-looking name or a virtual
environment anywhere inside is copied without it, its other contents one by
one. A listed folder the repository ignores only through a pattern on its
contents, such as `objs/` under the rule `objs/*.o`, is copied as the
ignored paths inside it, and a file in it the repository does not ignore
stays out. A path that cannot be copied leaves the
Lane cold, as without the file; it never stops the Lane. Seeded paths never
land and never reach the gate's clean checkout. Each Lane record and the lock
record list `seeded`, seed_skipped and seed_seconds. With no
`.worktreeinclude`, nothing changes.

## Test files several Steps add to

A test file that two or more Steps each name in their acceptance and list in
their files, and that no Step lists as other work, is a joint test file. It
keeps its Steps in one MSP and is never what puts them in one Lane, so Steps
that share nothing else each build in their own Worker session, beside the
others when no `after` edge orders them, on the tier their own work calls
for. A Step that also changes the file as work its acceptance does not name
puts every Step that writes it back in one Lane, and a file named in
`--shared-files` is never a joint test file.

Each Lane's brief names the file and says to add tests there and leave every
line already in it as it is. When a Lane lands, mitosis joins the file three
ways, from the file at the commit the Lane started on, the file on the MSP's
branch and the file in the Lane's clone, and commits the joined file with
the rest of the Lane's work. Additions two Lanes made at the same place are
both kept, the landed Lane's first. Where both changed the same lines,
mitosis writes the file into the Lane's clone with each side marked and asks
that Lane's Worker once, in its own session through `--reask-command`, to
join them. The joined file lands only when it holds no mark and still holds,
in order, every line the branch held that the Lane had not itself changed
before it was asked; otherwise, or when the turn fails or the Lane has no
session on record, the Lane fails and none of its work lands. Nothing checks
a joined file before the gate runs its tests: where two Lanes each added a
different block at one place both blocks stay, so a line both blocks hold,
such as one import, is there twice until a repair removes it.

A Lane whose work had landed before a run stopped is not joined a second
time when the run is resumed. A join that the stop cut short is asked again
from the Lane's own tests, which mitosis keeps beside the clone before it
marks the file.

When the file is not on the base, two Lanes that each created it would have
no common start to join from. The first of its Steps in input order that
waits on none of the others creates it, and each other Step that waits on
none of them waits for that Step's Lane; a notice names them. When only one
Step waits, it waits for the last Step of that Lane and so builds in it, as
any Step does that is the only one waiting on another: measured on a
benchmark change, a session of its own that could start only once the
creator's Lane ended cost more and took longer than building it there. A
resumed run reads the base commit the run was pinned to, so its plan does not
change once the file reaches the branch. A saved plan given by `--plan-file`
is built as written and gains no such order. `docs/adr/0032` holds the
measurements and what a joined file is not checked for.

## Check-author Steps an items file declares

mitosis never writes a check-author Step itself, and a structure reply whose
Step carries a `role` is asked again in the same session. An `--items` file
may still declare one, and mitosis folds it: each Step whose acceptance names
a file the check-author writes writes that file with its work, the
check-author's `after` edges go, and no lock stage runs unless a Step's
files, or a check-author's file a Step takes, name a built-in referee path.
A file the
check-author writes that no Step's acceptance names, such as a helper its
tests import, goes to every Step that takes one of that check-author's test
files; Steps that then write the same file build in one MSP and one Lane, as
any Steps that share a file other than a joint test file do. Such a file
stays with a Step that already writes it. A file that matches a built-in
referee marker goes to the lock stage of the MSP of the Steps that take that
check-author's test files. It is dropped when no Step takes one of that
check-author's test files, when the charter locks it, which no Step may
write, and when sharing it would leave Lanes waiting on each other. Each
case prints a notice. Only a saved plan given by
`--plan-file` that was planned with check-authors keeps them, and they run as
the lock stage below. A plan made from folded items records the check-author
Steps it folded under `folded_check_authors`, and a saved plan has its items
folded the same way only when that record names exactly the items'
check-author Steps; one with neither that record nor check-authors is refused
as a plan that lost its check-authors.

A Step with `"role": "check-author"` writes the locked acceptance checks and
builds nothing. It never becomes a Lane, an MSP or a pull request, and its
name leaves every other Step's `after` list. A check-author named exactly
check-author is the unlabelled one whatever its `msp` says; earlier interphase
releases render it with no `msp` or with that name as its `msp`. It is split by
acceptance ownership, each locked file going to the MSP whose Steps' acceptance
entries name it. Any other check-author whose `msp` names an MSP belongs to
that MSP. The plan
refuses a label that names no MSP, two check-authors with one label, a locked
file two MSPs' acceptance entries name, a locked file no acceptance names, a
locked file two check-authors write, and a Step whose acceptance names a file
another MSP's check-author writes.

Each MSP's check-author locks only that MSP's tests, as the first commit of
that MSP's branch. Before any Lane is dispatched, each MSP whose locked files
the feature branch lacks runs its check-author in its own clone at the feature
base, up to `--concurrency` at once. mitosis judges each locked test against
the check-author's probe: it must exit 1 at the feature base plus the locked
files, and exit 0 once the check-author's probe writes are added, the clone's
writes inside the files of that MSP's Steps and of every MSP it merges. A test
that exits 0 at the feature base counts as a guard of behaviour that must stay
the same when another locked test of its Step exits 1 there. A test that fails
with the probe or cannot run refuses the lock, naming it, and so does every
test of a Step with no test that exits 1. The probe is never committed; mitosis commits the locked files
alone onto the feature base as `test: lock the acceptance checks`, cuts that
MSP's branch and worktree from that commit, and never moves the feature
branch or pushes at lock time, so the lock commit reaches the remote with the
MSP's branch at ship and its pull request carries its own tests. An MSP whose
locked files the feature branch already holds is locked there with no
check-author, so checks locked by hand keep working, unless its slice holds a
built-in referee path, which a Step's correct result changes.

Each MSP's lock record is its `lock` object in the JSON result's `msps` list,
which replaces the top-level `lock` of earlier releases. A failed lock holds
back only its MSP, which blocks the MSPs that merge it, directly or through
another, and every other MSP is built, gated and finished. The gate and reconcile of an MSP
judge against its own lock commit, and its referee covers the locked files of
its own lock and of every MSP it merges.

## Holding and resuming a run

`--no-push` builds, gates and reconciles every MSP and publishes nothing;
`--resume` with the same input and run directory continues a run, and
without `--no-push` ships what was held. A resume reuses an MSP's recorded
gate result, passing or failing, when the MSP's HEAD is the commit the gate ran
at and the gate's inputs are unchanged; otherwise the MSP is gated again, and a
failing test is owed one repair again. An MSP held back at an unchanged head
stays held from its recorded result. Files the worktree holds outside that
commit play no part, since the gate never reads them.

A run keeps the history its first planning read as `planning-history.jsonl` in
its run directory, and a resume plans from that copy, so an entry appended to
the `--trajectory` file since never changes the plan. A resume whose plan still
differs from the run's is refused with exit 3, naming the parts of the plan and
the Steps that differ.

A caller that proved a later head itself names it with
`--proven-head <MSP label>=<commit>`, once per MSP. mitosis ships that head
without gating again when the MSP's HEAD equals the commit, a gate result
that did not block is recorded and the MSP was not held back, and the pull
request's Testing section gets a Proven head row, marked Not run, naming both
commits. A head that differs, an MSP with no recorded gate result, one whose
recorded gate blocked and one held back `gate-failed` are gated as on any
resume; a malformed value or a label the plan does not hold exits 2 before
anything is built.

A proved head may hold repairs made after the gate. Where such a repair
changes a file that only an MSP stacked with this one declares, one this
MSP builds on or one built on it, reconcile reports the file as an overlap
with the order to merge the two, in place of a write into another MSP's
file, so the run ships both and the pull request names the order. For a
file of an MSP built on this one, that holds only while every MSP built on
this one is still to be finished in the run: each then merges the repair
before it is pushed, and a repair that will not merge blocks it. Once one
of them is settled as pushed, the repair is a write into another MSP's
file as before. A Worker's write into another MSP's file, a repair on a
head no caller proved, and a repair that reaches an MSP this one is not
stacked with are judged as before and exit 7.

An MSP already `pushed` or `shipped` stays as it is on a resume, unless a
resume that pushes names a `--proven-head` other than the commit mitosis
pushed. Then mitosis ships that MSP again: it pushes the branch to the new
head as a fast-forward and renders the title and body again for it, and an
MSP whose pull request mitosis opened keeps that pull request, with the
pull-request command not run again, so the caller applies the new body. A
head that does not descend from the pushed commit is never force-pushed: the
MSP ends `ship-failed`, with exit 22, and its record keeps the earlier push.

A gate that is interrupted leaves the MSP's worktree as it was, because
the gate never runs there; the next gate removes the gate folder left behind.

## Relocking a repaired check

A locked check can itself be wrong, and a review of the built work is where
that shows. A caller that had the check repaired on the MSP's branch asks
mitosis to prove the repair and keep it, by adding two flags to the run's own
invocation:

```
--relock <MSP label> --repairable tests/test_calc.py
```

`--relock` names the MSP by its label, and each `--repairable` names one
locked check that may have changed, as a path from the repository root. A
relock reads the plan and the state in the run directory. It plans nothing,
dispatches no Worker, pushes nothing and moves no branch, and it is a usage
error beside `--resume`, `--proven-head`, `--plan-only`, `--dry-run`,
`--revise` or `--no-run-dir`.

The locked checks of an MSP are the paths the charter locks, the checks its
lock stage wrote and, for a plan made from folded items, the files of the
folded check-author Steps. One has changed when its content at the head of the
MSP's branch is neither what its lock holds, nor what the MSP's Lanes landed
for a folded check, nor what an earlier relock of the MSP, or of an MSP it
merges, proved. A changed check that was not named is refused, and so is one
the fix removed, one that holds an acceptance test of another MSP's Steps,
and any change when no acceptance test of the MSP that the gate runs lives in
a locked check. mitosis then proves again what a lock proves: the acceptance
tests the change reaches must fail on the MSP's base without the work, and
must pass at the head. A test that passes on the base is accepted only when it
passed there before the repair too, and one that cannot run there only when
the check before the repair did not run and fail there.

The change reaches only the tests held by the locked files that differ from
the content last proved when every such file holds one, is written in Dart, Python, JavaScript or TypeScript (`.dart`,
`.py`, `.js`, `.jsx`, `.cjs`, `.mjs`, `.ts` or `.tsx`), is not named
`__init__` or `index`, and is named by no other source file with one of those
suffixes, on the base or at the head. A relock then leaves the MSP's other
acceptance tests to the caller. In every other case it runs every acceptance
test in a locked check on the base and every acceptance test of the MSP at the
head.

The last line of standard output is one JSON object, the paths relocked and
the reason for a refusal:

```json
{"relocked": ["tests/test_calc.py"], "refused": null}
```

The list is empty when no locked check changed. A relock exits 0 when it held
or had nothing to do, unjudged checks included, 1 when it refused, with the reason as one sentence and
nothing written, and 2 when its flags, its `--items` or the run directory
cannot be used or the proof could not be run, with nothing on standard
output. Exit 1 is only ever a verdict on the repair.

A build can fail before a Lane lands anything, and a caller may still commit
work on that MSP's branch. A folded check that no landed Lane's Steps write has
no built content to compare, so a relock does not judge it. When its content
differs from the MSP's base, the object lists its path under one more key,
which is absent when there is none:

```json
{"relocked": [], "refused": null, "unjudged": ["tests/test_calc.py"]}
```

The charter's and the lock stage's checks are judged as always, and so are the
folded checks of the Lanes that did land. The commits stay on the branch, and
`--resume` builds on them. The list also names a changed file in a test folder
that no Step lists, such as a helper, because a check may read it. The run
directory keeps the unjudged paths, on a refusal too and after the branch is
reset, until a later relock proves the file or finds it as the base holds it.
The gate of the later build refuses each unjudged check that passes on the
base, and each check that may read an unjudged file. A
branch that no longer holds a commit a Lane landed is still exit 2.

A relock that holds is recorded as the MSP's lock record at that head, and
from then on the gate and the ship keep the repaired check where they would
have restored the locked one. A check changed again after its relock is
restored to the repair, and a repair taken back to what was locked before
stands. An MSP stacked on another keeps the checks that MSP relocked.
mitosis holds a folded check neither before nor after a relock, so
there the relock is the proof and the record. A referee file a lock stage
wrote, on a run built from folded items too, is relocked as a check its lock
stage wrote, anchored at the lock commit. `docs/adr/0033` and
`docs/adr/0039` hold the reasons and what the proof cannot show.

## The referee and the gate

The referee is the set of files that decide whether the work is done, and no
Worker may write it. A charter names its locked checks one per line, as
`- Locked: tests/test_search.py`, and mitosis adds built-in referee markers
for test configuration such as `conftest.py` or `pytest.ini`, snapshots,
baselines, allowlists and skip lists. A built-in referee path that a Step's
files name goes to the lock stage of that Step's MSP, on every input, and a
check-author session writes it from the spec before any Lane. A path the
charter locks with a `- Locked:` line is still refused, with exit 3, before
anything is built. Such a lock holds no acceptance test unless a test file is
in its slice, so nothing runs at the lock and the gate judges the file
against the finished work; a Worker's write to it is restored to the lock
commit's content. A Worker that writes any other referee path has the file
restored from the feature branch. Either way its MSP is held back as
`referee-reverted` and never pushed, with exit 9. mitosis
finds such a write after the MSP's pre-gate commit, and also when that commit
fails, by comparing the feature branch's tree with the branch head's tree
through git's tree objects, with replace objects, system and global config,
attributes and filters kept out, so no Worker-written setting shapes what it
reads. The revert is a commit before the gate. The referee and the gate
judge one commit, the MSP branch's, so a worktree HEAD that is detached, on
another branch or at another commit is fatal too, with exit 9, and the gate
does not run. The JSON
result's `referee` object names the locked paths, their receipt lock and the
commit they were read at. A real run refuses, with exit 3, a charter whose
`- Locked:` path the feature branch does not hold, and a `- Locked:` line that
is empty, absolute or contains `..`.

The gate runs each acceptance property against the finished work. A property
that exits 1 there holds its MSP, and so does a folded check that proves
nothing, described below. mitosis first gives the
failing Step one repair, with the test's name and output, and judges again. A
test still failing after that ends the MSP `gate-failed`, with exit 21: its work
is committed on its branch and never pushed. A property the acceptance command
cannot run with the work present, exiting with neither 0 nor 1, gets the same
one repair, told that the command is given the test file and the test's name
separately; when it still cannot run, its MSP ships with it `inconclusive`.
A repair continues the Worker session that built the Step, through
`--reask-command`, in a new clone at the same path that holds every Lane's
landed work. It starts a new session, through `--dispatch-command`, only when
that session gives no valid reply or reports failed, or when the Step's record
names no session; `docs/adr/0040` holds the reasons.
A repair whose Worker reports failed is kept, with the Worker's notes, in the
MSP's reason when it is held back, in its `repair` list in the JSON result and
in an `attention` line.

Every other verdict ships and is named in the pull request's Testing table.
`pass` is a property that exits 0 against the finished work, and
`inconclusive` one the acceptance command could not judge. A gate that could
not run judged nothing, so its MSP is held back as `gate-failed`, with exit 21
and the error in its `gate.error`. The gate never alters the work to see
whether a test notices, and a test no check-author wrote never runs without the
work, so its `pass` says that the test passes, and not that it would fail
without the work; `docs/adr/0028` holds the measurements behind that.

A folded check, one a check-author Step lists and a Lane writes, runs once more
on the MSP's base, with the check files of the finished work laid over it. Exit
1 there is a failure without the work, and the check keeps its verdict. Exit 0
is a pass without the work: the check is `inert`, gets the one repair and then
holds its MSP, unless another folded check of its Step exits 1 on the base,
which makes it a guard that ships as a pass. Any other exit shows nothing, and
the reason says so. A check a relock left unjudged, or one that may read an unjudged file, is
never a guard, and is
`inconclusive` when it cannot run on the base. The gate reads only the exit
code, so an acceptance command that exits 1 for an import the base lacks
makes a check that asserts nothing look like one that failed.

The gate runs an MSP's properties several at a time, each in a clean checkout
of its own: up to as many at once as `--concurrency` allows, and never more
checkouts than its properties after the first. The first property runs
alone, and a node_modules folder it installs is cloned into every other
checkout before the rest start; on a filesystem without clones each checkout
installs for itself. A property that does not pass beside others runs again
alone before it is judged, in one more checkout the gate makes only then,
which no other property has written in, and the log of its first run is
kept as `<n>-with-work.beside.log` until the MSP's next gate. The run alone
decides only when it exits 0 or 1; otherwise the run beside others stands.
A gate with `--gate-setup`, a gate of two
properties and a build under a `--concurrency` of one keep one checkout and
run the properties one after another. MSPs finish one after another, so a
property run again alone is alone in the build. Two properties can now meet
through anything outside their checkouts, such as a port or a database;
`docs/adr/0031` holds the measurements and that cost.

`--gate-classes PATH` excuses a property without editing the Steps: each
`{test, class, reason}` entry names a property as `<file>::<name>` and
classes it `not-applicable`, covered-elsewhere or `removed`, with a
one-line reason. A classed property is judged by its class without a run.
The classes stay out of the plan id and are stored in the run state with
their SHA-256, so `--resume` keeps every built Lane and each unclassed
property reuses the verdict recorded at the MSP's unchanged commit. An entry
naming no property of the plan is refused.

Every acceptance run of the gate executes in a clean
checkout of the MSP's committed tree, a folder outside the MSP's worktree
written from git's tree objects and passed as `{worktree}`. The folder is
reset to its target tree before every run and removed after the gate. It is
not a git repository and holds the commit's raw blob bytes. Files the commit
does not carry never reach the gate: each MSP's `ignored` list in the JSON
result names them, and mitosis never restores, removes or judges them.

The folder is reset to the commit's raw blob bytes before every acceptance
run, while `--gate-setup` runs once per gate, so what setup writes
survives that reset only at top-level names the commit lacks, such as the
`.git` folder a setup's `git init` makes or a new top-level build folder. An
acceptance command or test that runs git needs `--gate-setup`, which can make
`.git` at the top level. A top-level file the setup makes at a referee path,
such as `conftest.py`, and a top-level folder whose name is a referee folder or
holds a `- Locked:` path, such as `__snapshots__` or `.receipts`, is a referee
write, fatal with exit 9; mitosis judges that top-level name and never walks
into a kept folder such as node_modules. A Git LFS file
arrives as its pointer text, and a committed eol attribute is not applied in
every run, whatever `--gate-setup` does. An acceptance test that reads the
real content fails, and holds the MSP back as `gate-failed`, with exit 21, when
the acceptance command exits 1. The gate cannot tell pointer text from real content, so a property
that holds on pointer text is judged on pointer text.

Dependency folders stay between a gate's runs. Without
`--gate-setup`, the gate links in each node_modules folder and each
virtual-environment folder, one holding `pyvenv.cfg`, that the repository
root holds and the commit lacks. A node_modules folder that an acceptance
run installs at the top level of the clean checkout, when the commit has
none, also stays for the gate's later runs, and mitosis never walks into it;
what a test writes into it, the test runner included, reaches those later
runs, as it does through a linked folder. Only a real folder under that
name stays: a symbolic link under it, and a folder an acceptance run makes
under any other name, whatever it holds, is deleted before the next run,
and a referee path in it is a referee write, fatal with exit 9;
`docs/adr/0029` holds the reasons. With `--gate-setup`, the gate links nothing
and runs that command once per gate in the clean checkout, with `{worktree}`
naming it; a project whose root folders point back
into the root checkout, such as an editable install, uses it. A gate setup
that exits non-zero runs no acceptance test, records a gate error naming the
gate setup, and holds the MSP back as `gate-failed`, with exit 21.
A pre-gate commit that git refuses holds the MSP back as `gate-failed`, with
exit 21, its work left uncommitted in the worktree and no gate run.

A Step commits without the repository's hooks, because a Step is a partial tree.
The pre-commit hook runs once per MSP, over the whole change as staged on its
base, in a throwaway checkout, so it never moves the branch and whatever it
edits or stages is discarded. Under `--worker-sandbox` it runs confined like the
gate and can write nothing under the repository's `.git`, and every other
repository hook and fsmonitor are off, because Worker-written code could sit
behind any of them. A clean or smudge filter the repository configures to a
tracked program still runs outside the sandbox. A hook that refuses the change
holds the MSP back as `gate-failed`, with exit 21.

With `--reach-command`, one more stage runs once per MSP, after the gate when
no acceptance test failed and after the hook when it refused nothing. mitosis
checks out the MSP's finished head, detached and holding only committed files,
prepares it as the gate prepares its checkouts, with the repository's
dependency folders linked in or `--gate-setup` run there, and runs the command
in it once. `{base}` is the commit the MSP's change is measured from. The
command, and not mitosis, decides which existing tests the change reaches and
compares them with the base: exit 0 says none fails at the head that passes on
the base, exit 1 says one does and prints its name, and any other exit says
nothing could be judged. Its output is kept as `reach.out` and `reach.err` in
the run directory's `gate/reach-msp-<n>` folder.

An exit of 1 gives one repair to the last Step of the Lane that landed last,
since its clone held the others' work. That repair is told the output and may change
an existing test that asserts behaviour the spec changes on purpose, even one
outside its write-set, naming it in its reply; it may loosen no other test and
write no snapshot, baseline, golden, allowlist or skip list. The gate and the
stage then judge the new head, and a second failure holds the MSP back as
`gate-failed`, with exit 21 and the end of the output in its reason. A stage
that judged nothing never holds the MSP: its sentence goes into the MSP's
`repair` list and an `attention` line. `--relock` does not run the stage.
`docs/adr/0041` and `docs/adr/0042` hold the reasons.

An acceptance run that leaves a referee path in the clean checkout differing
from the commit is caught the same way as a committed write: the gate lists
it under its `referee` list, and the MSP is held back as `referee-reverted`
and never pushed, with exit 9.

A Lane of one Step whose Worker fails is dispatched once more in a new session,
told why in the Worker's own notes. A failed reply can list its failing checks,
each with the measured value, the target and what was tried. Every second
attempt, in the same session or a new one, a repair's and a check-author's
included, is told that list and asked for a different approach. Every brief holds one write-set rule: a file outside the write-set
that stands in the way is named in the notes of a failed reply, and only the
second attempt may change it, a write mitosis keeps and shows to the gate;
the same rule says a new file outside the write-set is kept only when the
reply names it. A
Worker that reports failure twice on one Step leaves its Lane `failed` and its MSP
unshipped, its notes in both reasons, while every other MSP carries on. A
check-author whose lock is refused gets one retry too: the same session
continues in its clone, told what was refused, and it starts again only when
that session cannot continue. A lock refused twice holds its MSP back: the MSP
still builds from its base with its Steps' locked tests classed
`not-applicable`, and ends `gate-failed`, with exit 21 and a lock-failed
finding that carries the refusal and the check-author's notes.

A repair lands the way a first attempt does: a write to another Lane's file is
reported, a file a sibling had overwritten reaches the gate again, and an MSP
built on the repaired one merges the repair before its own gate. A repair that
stops at a usage limit, in the Lane's own session or a new one, parks the MSP
with exit 13, and `--resume` finishes it.

A foreign write, a Lane's change to a file another Lane of its MSP owns and had
already committed, lands on top of that Lane's commit in its own commit, and
the gate judges it as the branch holds it; the result and the pull request name
it, and it sets no exit code.

A base submodule whose gitlink the branch changed and whose commits cannot be
read holds the MSP back as `gate-failed`, with exit 21, and a gate error
saying the submodule cannot be judged. A committed referee write inside a base
submodule is reverted by resetting the submodule's gitlink to the base's, and
holds the MSP back as `referee-reverted`, with exit 9.

Ship refuses an MSP whose branch head is not the gated commit unless
`--proven-head` names that head; the refusal ends the MSP `ship-failed`, with
exit 22, and nothing is pushed.

`--trajectory PATH` reads prior outcomes to raise a surface's tier, and after
every gate also receives one outcome entry per acceptance test, appended to
that file.

## No wall-clock limit

`--timeout` is deprecated and ignored, mitosis has no wall-clock limit. A run
given it prints one stderr line saying so and runs as it would without it, so
a script written before this release keeps starting. A Worker, a
check-author, an acceptance run, a gate setup and a git command each run until
they exit, and a command's exit, not a timer, ends every wait; telling a hung
run from a slow one is the caller's, by watching for progress. Every process
mitosis starts reads the null device as its input, or a fixed input mitosis
writes in full and closes, and runs with `GIT_TERMINAL_PROMPT=0`,
`GH_PROMPT_DISABLED=1`, `GIT_PAGER=cat` and `PAGER=cat`. Its ssh is the
caller's own `GIT_SSH_COMMAND`, the repository's `core.sshCommand`, the
caller's `GIT_SSH` or ssh, followed by `-o BatchMode=yes -o
ServerAliveInterval=15 -o ServerAliveCountMax=4`, and `http.lowSpeedLimit=1`
with `http.lowSpeedTime=60` follow any git configuration the caller set, so
git's dead-peer detection ends a connection whose peer went away instead of
waiting on it.

A reply can also mark a check as an unreached target: a measured number, such as
memory, size, speed or coverage, that the Worker cannot bring to its required
target. mitosis never asks again after such a reply, in the same session or a new
one. The Lane ends `needs-decision` and lands nothing more, and the run exits 23
unless a finding listed as more severe, such as a held-back MSP, sets the code.
The JSON result then has a `decisions` list with one entry per check the reply
listed: the MSP, the Lane, the Steps that stopped, the check, its outcome, the
measured value, the target and what was tried. An `attention` line repeats each
one. Steps committed before it stay on the branch and their MSP ends
`partly-built`; otherwise the MSP ends `blocked`. Other MSPs carry on. A repair
that reports one leaves its Lane `ok`: its MSP keeps the gate's verdict and its
exit code, and the measurements are in its `repair` list. A check-author's are
in the reason of its failed lock. `--resume` builds the Lane again without being
told the measurements, so change the target or the brief first.

A Worker that stops at a usage limit leaves its Lane `parked-limit`; Lanes
not yet dispatched park with it, and their MSPs end `parked`, with exit 13.
After the limit resets, `--resume` runs every Lane that is not `ok`.

The JSON result's `findings` list carries one entry per problem the run
found, each naming its MSP, its Lane, its kind, its exit code and a detail,
and the exit code is the most severe finding's, an undeclared write and
a foreign write aside, which are reported with exit 6 and exit 8 and set no
exit code.

## Metrics

mitosis records metrics about its own work in the metrics store on this
machine, the folder `~/.plugin-metrics`, or the folder `PLUGIN_METRICS_DIR`
names when it is set. Each invocation of the mitosis command is one run, from
the moment its run directory is known to its exit, so a plan, a build, a
resume and a ship are four runs, joined by their `plan_id` and `run_dir`. A
run appends events at the boundaries of its work and replaces one run summary
holding how the work split, how parallel the Lanes ran, how the gates came
out, how each MSP ended and the run's own spend. The store holds run metadata
only, never a task, a brief, a Worker's output or file contents, and a
metrics write that fails prints one line on stderr without changing the exit
code or the last JSON line.

mitosis gives every Worker dispatch and structure call a fresh session id,
offered as the `{session_id}` placeholder on the dispatch and decompose
templates, each of which must carry it. The model
command names that call's transcript by it, and mitosis prices the call from
that transcript when the summary is written:

```
claude -p {task} --model {model} --session-id {session_id} --output-format json --json-schema {schema} --permission-mode bypassPermissions
```

mitosis gives `PLUGIN_METRICS_PARENT`,
set to `mitosis/<run id>`, to every command it starts, so a run another tool
records from inside one of them names its parent, is listed among the run's
children, and keeps its spend apart from mitosis's own.

`catalogue.json` describes every event and field mitosis writes and carries
named queries, and is copied into the store. The plugin's metrics skill,
`skills/metrics/SKILL.md`, answers how mitosis is performing from those
records through the duckdb command. `docs/metrics-format.md` describes the
record format.

## Tests

```
python3 -m unittest discover tests
```

The tests ship with the plugin, so an installed copy can verify itself
wherever it lands.

## Releasing

A pull request that changes the modules, the skill or the plugin manifest
must raise the version in `core.py` and `.claude-plugin/plugin.json` together
and add its heading to `CHANGELOG.md`; the tests and continuous integration
refuse it otherwise. Versions stay below 1.0.0 until mitosis is released.
Merging to `main` publishes the release, and continuous integration then tags
the merge `mitosis--v<version>`. Keep a branch up to date with `main` before
merging it, because a check that passed against an older `main` is not rerun.

Continuous integration also refuses published text, including a pull
request's title and body, that contains a term listed in the `DENY_TERMS`
repository secret. A pull request from a fork cannot read that secret, so its
check fails until the branch is pushed here.

## More

For when an agent should reach for mitosis and how to invoke it, read
`skills/mitosis/SKILL.md`.
