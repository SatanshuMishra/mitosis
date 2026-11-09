# any-input-decompose: Mitosis takes any input fanout takes (asks, specs, items)
Status: parked
Updated: 2026-11-09T00:59:24.014Z
Next ids: c2 D2 R1 S1

## Goal

Mitosis plans an asks file, a spec of any kind or an items file as fanout does, writes its own lock stage and refuses a plan naming a test nothing writes, built from docs/specs/any-input-decompose.md after fanout-parity merges.

## Done when

- [ ] c1 The any-input-decompose MSP pull request is open with review green or its blockers listed

## Where things stand

Not started.

## Next step

Pull request 46 of the mitosis repository holds the whole build and its review fixes, and CI on it decides whether it is green. After it merges, run the go or no-go eval against the reference planner, then write spec 2 for the pipeline and spec 3 for interphase.

## Decisions in force

- D1 hand-off: build any-input-decompose unattended after fanout-parity merges: Hand off any-input-decompose once fanout-parity merges, from the merged main.

## Open risks

## Settled, do not reopen

## Where the details live

- Spec: docs/specs/any-input-decompose.md
- Decisions: docs/specs/any-input-decompose.decisions.md
- Record: docs/specs/any-input-decompose.record.json
- Program thread: spec-only-any-input in the pipeline repository's logbook
