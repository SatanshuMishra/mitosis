# lane-foreign-write: A Lane's write to a file its MSP's committed Lane owns lands on top instead of ending the build (D11)
Status: active
Updated: 2026-12-10T18:51:06.750Z
Next ids: c4 D1 R1 S1

## Goal

mitosis recovers itself when a Lane writes a file another Lane of its MSP owns and has already committed: the work lands as a commit on top, named for review, and a run already stopped that way completes on --resume; a write to a file another MSP owns, or one whose owner has not committed, stays refused. Owner intent J1, J5, J7 in /Users/Shared/pipeline-realclaude-2026-12/INTENT.md; evidence D11 in FINDINGS.md there.

## Done when

- [ ] c1 The run's MSP pull requests and FEATURE pull request are open with review green or their blockers listed
- [ ] c2 A real-Claude mitosis build whose Step needs a file another Lane's Step owns finishes (D11 proof 1)
- [ ] c3 A scratch copy of the stopped real-claude-tests mitosis run state completes on --resume, the original untouched (D11 proof 2)

## Where things stand

Not started.

## Next step

Run the full-lane readiness gate and interphase (interview waived by the owner) to spec the D11 fix.

## Decisions in force

## Open risks

## Settled, do not reopen

## Where the details live

- Intent: /Users/Shared/pipeline-realclaude-2026-12/INTENT.md (J1, J5, J7)
- Evidence: /Users/Shared/pipeline-realclaude-2026-12/FINDINGS.md (D11)
- Stopped run state: ~/.mitosis/runs/pipeline/real-claude-tests (read only), Lane 1 repair at 6ef25f05 on mitosis/real-claude in the pipeline repository
