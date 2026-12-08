# any-input-decompose: Mitosis takes any input fanout takes (asks, specs, items)
Status: parked
Updated: 2026-12-08T06:27:00.331Z
Next ids: c2 D3 R2 S1

## Goal

Mitosis plans an asks file, a spec of any kind or an items file as fanout does, writes its own lock stage and refuses a plan naming a test nothing writes, built from docs/specs/any-input-decompose.md after fanout-parity merges.

## Done when

- [x] c1 The any-input-decompose MSP pull request is open with review green or its blockers listed evidence: pull request 46 merged with all confirmed review findings fixed; main CI at 6790f89 passed

## Where things stand

Not started.

## Next step

<<<<<<< local
Decide the lock rule for tests that describe unchanged behaviour, then build the inputs, oracles and harness of the preregistered go/no-go eval and run it. Spec 2 for the pipeline and spec 3 for interphase wait for the eval.
=======
The drive entered build and runs it next.
>>>>>>> origin

## Decisions in force

- D1 hand-off: build any-input-decompose unattended after fanout-parity merges: Hand off any-input-decompose once fanout-parity merges, from the merged main.
- D2 hand-off: build the handed-off any-input spec unattended from a clean clone: Build from a clean clone at ~/.mitosis/mitosis/checkouts/any-input-decompose/mitosis, the drive carrying every stage unattended.

## Open risks

- R1 The lock stage refuses any named test that passes before the build (run.py PASSES_WITHOUT_BUILD), so a spec with tests of unchanged behaviour blocks every Lane of its MSP, as the denied-terms run did.

## Settled, do not reopen

## Where the details live

- Spec: docs/specs/any-input-decompose.md
- Decisions: docs/specs/any-input-decompose.decisions.md
- Record: docs/specs/any-input-decompose.record.json
- Program thread: spec-only-any-input in the pipeline repository's logbook
