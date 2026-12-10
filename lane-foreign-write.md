# lane-foreign-write: A Lane's write to a file its MSP's committed Lane owns lands on top instead of ending the build (D11)
Status: active
Updated: 2026-12-10T19:37:51.925Z
Next ids: c4 D2 R1 S1

## Goal

mitosis recovers itself when a Lane writes a file another Lane of its MSP owns and has already committed: the work lands as a commit on top, named for review, and a run already stopped that way completes on --resume; a write to a file another MSP owns, or one whose owner has not committed, stays refused. Owner intent J1, J5, J7 in /Users/Shared/pipeline-realclaude-2026-12/INTENT.md; evidence D11 in FINDINGS.md there.

## Done when

- [ ] c1 The run's MSP pull requests and FEATURE pull request are open with review green or their blockers listed
- [ ] c2 A real-Claude mitosis build whose Step needs a file another Lane's Step owns finishes (D11 proof 1)
- [ ] c3 A scratch copy of the stopped real-claude-tests mitosis run state completes on --resume, the original untouched (D11 proof 2)

## Where things stand

interphase is writing the spec docs/specs/lane-foreign-write.md (bug pathway, interview waived). Cause confirmed by probes: the foreign finding sets exit 8, and the gate's pinned map judges the foreign-written file as the owner's copy; a same-batch owner is not counted. Record, repro, absent rows, Step tasks, ADR 0038 and the run's facts file are written; the existing suite is running against the fix to settle which old tests stay unaffected.

## Next step

Finish interphase for lane-foreign-write: once the existing suite run with the fix ends, list the existing tests that refer to changed files as unaffected, render and check the spec, run the spec review, then hand off to pipeline setup.

## Decisions in force

- D1 hand-off: build the lane-foreign-write spec as one MSP of four Steps through the drive: Hand the spec to the pipeline drive. One MSP kept-write with Steps kept-write-exit, kept-write-gate, same-batch-owner and docs-and-release; criterion 5.8, the real-Claude build and the scratch-copy resume, is proven by this session after the build.

## Open risks

## Settled, do not reopen

## Where the details live

- Intent: /Users/Shared/pipeline-realclaude-2026-12/INTENT.md (J1, J5, J7)
- Evidence: /Users/Shared/pipeline-realclaude-2026-12/FINDINGS.md (D11)
- Stopped run state: ~/.mitosis/runs/pipeline/real-claude-tests (read only), Lane 1 repair at 6ef25f05 on mitosis/real-claude in the pipeline repository
- Spec package: docs/specs/lane-foreign-write.{md,record.json,decisions.md,repro.py,absent.py} in the mitosis checkout
- Decision record: docs/adr/0038-a-foreign-write-lands-on-top-and-the-gate-judges-it.md (amends 0010)
- Run facts: ~/.mitosis/mitosis/lane-foreign-write/facts.json
