# lane-foreign-write: A Lane's write to a file its MSP's committed Lane owns lands on top instead of ending the build (D11)
Status: active
Updated: 2026-12-11T00:02:48.293Z
Next ids: c4 D6 R1 S1

## Goal

mitosis recovers itself when a Lane writes a file another Lane of its MSP owns and has already committed: the work lands as a commit on top, named for review, and a run already stopped that way completes on --resume; a write to a file another MSP owns, or one whose owner has not committed, stays refused. Owner intent J1, J5, J7 in /Users/Shared/pipeline-realclaude-2026-12/INTENT.md; evidence D11 in FINDINGS.md there.

## Done when

- [ ] c1 The run's MSP pull requests and FEATURE pull request are open with review green or their blockers listed
- [ ] c2 A real-Claude mitosis build whose Step needs a file another Lane's Step owns finishes (D11 proof 1)
- [ ] c3 A scratch copy of the stopped real-claude-tests mitosis run state completes on --resume, the original untouched (D11 proof 2)

## Where things stand

The pipeline drive holds the run in review round 2 of MSP kept-write (validate), after the run lead fixed confirmed finding S1 (a resume re-judges a delivered MSP whose recorded pinned map no longer matches its Lane records). FEATURE branch fix/lane-foreign-write, run home ~/.mitosis/mitosis/lane-foreign-write. The session's drive wait stopped at its two-hour background limit; the drive and its supervisor carry on without it. Cause confirmed by probes: the foreign finding sets exit 8, the gate's pinned map judges the foreign-written file as the owner's copy, and a same-batch owner is not counted. With the fix, only the six old tests that assert exit 8 move, and they belong to Step kept-write-exit.

## Next step

The drive entered awaiting-merge: pull requests are ready to merge; it resumes on pipeline drive event --name merged.

## Decisions in force

- D1 hand-off: build the lane-foreign-write spec as one MSP of four Steps through the drive: Hand the spec to the pipeline drive. One MSP kept-write with Steps kept-write-exit, kept-write-gate, same-batch-owner and docs-and-release; criterion 5.8, the real-Claude build and the scratch-copy resume, is proven by this session after the build.
- D2 lead: validate lead: review: the lead reason stays in the run home for a review-loop failure
- D3 lead: validate lead: review: the lead reason stays in the run home for a review-loop failure
- D4 lead: validate lead: review: the lead reason stays in the run home for a review-loop failure
- D5 lead: validate lead: review: the lead reason stays in the run home for a review-loop failure

## Open risks

## Settled, do not reopen

## Where the details live

- Intent: /Users/Shared/pipeline-realclaude-2026-12/INTENT.md (J1, J5, J7)
- Evidence: /Users/Shared/pipeline-realclaude-2026-12/FINDINGS.md (D11)
- Stopped run state: ~/.mitosis/runs/pipeline/real-claude-tests (read only), Lane 1 repair at 6ef25f05 on mitosis/real-claude in the pipeline repository
- Spec package: docs/specs/lane-foreign-write.{md,record.json,decisions.md,repro.py,absent.py} in the mitosis checkout
- Decision record: docs/adr/0038-a-foreign-write-lands-on-top-and-the-gate-judges-it.md (amends 0010)
- Run facts: ~/.mitosis/mitosis/lane-foreign-write/facts.json
