# referee-lock-stage: mitosis builds a spec whose correct result changes a built-in referee file
Status: parked
Updated: 2026-12-10T15:24:40.628Z
Next ids: c3 D3 R1 S1

## Goal

On every input (--items, --spec, --asks), a built-in referee path a Step's files name moves to a lock stage for that Step's MSP, where a check-author session writes it from the spec before any Lane and it is locked; a charter '- Locked:' path stays refused. Owner intent: J3, J5, R8 in /Users/Shared/pipeline-realclaude-2026-12/INTENT.md; evidence D1 in FINDINGS.md there.

## Done when

- [ ] c1 The run's MSP pull requests and FEATURE pull request are open with review green or their blockers listed
- [ ] c2 p03 and n03 rerun to their first merge pause with no park (D1 proof)

## Where things stand

interphase handed off the spec referee-lock-stage (docs/specs/referee-lock-stage.*): 5 Steps, 8 criteria, 13 assumptions, none unproven; ADR 0037 written, amending 0006, 0012, 0016, 0026 and 0033; glossary gained Built-in referee path. Stage 2 set-up next.

## Next step

The owner merges MSP pull request https://github.com/SatanshuMishra/mitosis/pull/66 (mitosis/referee-lock into feat/referee-lock-stage); then resume_thread referee-lock-stage, sync, and send pipeline drive event --repo /Users/satanshumishra/Documents/DevLabs/mitosis --slug referee-lock-stage --name merged.

## Decisions in force

- D1 hand-off: build referee-lock-stage unattended through mitosis and the drive: Hand the spec to pipeline setup and the drive unattended: setup cuts feat/referee-lock-stage, the drive builds, reviews and opens the MSP and FEATURE pull requests, and every later gap is filled from I1 to I4 as a recorded assumption.
- D2 lead: validate lead: review: the lead reason stays in the run home for a review-loop failure

## Open risks

## Settled, do not reopen

## Where the details live

- Intent: /Users/Shared/pipeline-realclaude-2026-12/INTENT.md (J3, J5, R8)
- Evidence: /Users/Shared/pipeline-realclaude-2026-12/FINDINGS.md (D1)
