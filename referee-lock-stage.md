# referee-lock-stage: mitosis builds a spec whose correct result changes a built-in referee file
Status: active
Updated: 2026-12-10T13:28:52.027Z
Next ids: c3 D1 R1 S1

## Goal

On every input (--items, --spec, --asks), a built-in referee path a Step's files name moves to a lock stage for that Step's MSP, where a check-author session writes it from the spec before any Lane and it is locked; a charter '- Locked:' path stays refused. Owner intent: J3, J5, R8 in /Users/Shared/pipeline-realclaude-2026-12/INTENT.md; evidence D1 in FINDINGS.md there.

## Done when

- [ ] c1 The run's MSP pull requests and FEATURE pull request are open with review green or their blockers listed
- [ ] c2 p03 and n03 rerun to their first merge pause with no park (D1 proof)

## Where things stand

interphase is writing the spec referee-lock-stage, unattended with the owner's intent J3, J5, R8 as I1 to I3: grounding done, record being filled.

## Next step

Finish interphase's spec for slug referee-lock-stage in docs/specs/ (record, criteria, Steps, render, review, ADR 0037, glossary), then pipeline setup and drive start.

## Decisions in force

## Open risks

## Settled, do not reopen

## Where the details live

- Intent: /Users/Shared/pipeline-realclaude-2026-12/INTENT.md (J3, J5, R8)
- Evidence: /Users/Shared/pipeline-realclaude-2026-12/FINDINGS.md (D1)
