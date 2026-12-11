# lane-foreign-write: A Lane's write to a file its MSP's committed Lane owns lands on top instead of ending the build (D11)
Status: active
Updated: 2026-12-11T06:44:50.013Z
Next ids: c4 D7 R1 S1

## Goal

mitosis recovers itself when a Lane writes a file another Lane of its MSP owns and has already committed: the work lands as a commit on top, named for review, and a run already stopped that way completes on --resume; a write to a file another MSP owns, or one whose owner has not committed, stays refused. Owner intent J1, J5, J7 in /Users/Shared/pipeline-realclaude-2026-12/INTENT.md; evidence D11 in FINDINGS.md there.

## Done when

- [x] c1 The run's MSP pull requests and FEATURE pull request are open with review green or their blockers listed evidence: SatanshuMishra/mitosis#68 open into fix/lane-foreign-write, review round 2 green, CI green on c95a46c, mergeable
- [x] c2 A real-Claude mitosis build whose Step needs a file another Lane's Step owns finishes (D11 proof 1) evidence: a real build from the built head c95a46c with claude-sonnet-5-5 Workers exited 0, MSP committed, gate pass 2 of 2, helper.py kept on top and named as a foreign write; evidence/d11-proofs/build in /Users/Shared/pipeline-realclaude-2026-12
- [x] c3 A scratch copy of the stopped real-claude-tests mitosis run state completes on --resume, the original untouched (D11 proof 2) evidence: --resume of a scratch copy of real-claude-tests from the built head exited 0, MSP committed at 6ef25f05, gate 32 pass 0 inconclusive, no Worker dispatched; original run home's 100 files hash the same; evidence/d11-proofs/resume

## Where things stand

The run rests in awaiting-merge with SatanshuMishra/mitosis#68 (mitosis/kept-write into fix/lane-foreign-write). Both D11 proofs passed with real Claude and are recorded under D11 in FINDINGS.md and in RESULTS.md. FEATURE branch fix/lane-foreign-write, run home ~/.mitosis/mitosis/lane-foreign-write.

## Next step

The drive entered awaiting-feature-merge: the feature pull request is ready to merge; it resumes on pipeline drive event --name feature-merged.

## Decisions in force

- D1 hand-off: build the lane-foreign-write spec as one MSP of four Steps through the drive: Hand the spec to the pipeline drive. One MSP kept-write with Steps kept-write-exit, kept-write-gate, same-batch-owner and docs-and-release; criterion 5.8, the real-Claude build and the scratch-copy resume, is proven by this session after the build.
- D2 lead: validate lead: review: the lead reason stays in the run home for a review-loop failure
- D3 lead: validate lead: review: the lead reason stays in the run home for a review-loop failure
- D4 lead: validate lead: review: the lead reason stays in the run home for a review-loop failure
- D5 lead: validate lead: review: the lead reason stays in the run home for a review-loop failure
- D6 lead: integrate unproven: validate: The one unproven lighthouse path is criterion 5.8. The spec assigns that real-Claude proof, with the installed new version, to the driving session after merge, so it is outside the run and nothing changed.

## Open risks

## Settled, do not reopen

## Where the details live

- Intent: /Users/Shared/pipeline-realclaude-2026-12/INTENT.md (J1, J5, J7)
- Evidence: /Users/Shared/pipeline-realclaude-2026-12/FINDINGS.md (D11)
- Stopped run state: ~/.mitosis/runs/pipeline/real-claude-tests (read only), Lane 1 repair at 6ef25f05 on mitosis/real-claude in the pipeline repository
- Spec package: docs/specs/lane-foreign-write.{md,record.json,decisions.md,repro.py,absent.py} in the mitosis checkout
- Decision record: docs/adr/0038-a-foreign-write-lands-on-top-and-the-gate-judges-it.md (amends 0010)
- Run facts: ~/.mitosis/mitosis/lane-foreign-write/facts.json
