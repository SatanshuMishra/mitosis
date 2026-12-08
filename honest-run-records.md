# honest-run-records: Mitosis records tell the truth: every gate kept, a summary at every stop, the main checkout's name, structured refusal reasons
Status: active
Updated: 2026-12-08T07:32:36.416Z
Next ids: c2 D2 R1 S1

## Goal

Implement mitosis's share of the owner's 2026-12-07 audit intent (M7, M1 for mitosis's own records, M3, P6) through the full lane of the request pipeline, unattended, ending in a FEATURE pull request the owner merges.

## Done when

- [ ] c1 The run's FEATURE pull request is open, with every confirmed review blocker fixed or listed, and pipeline drive wait has returned for the run

## Where things stand

Stage 1, interphase feature pathway, unattended: record complete (8 criteria, 31 locked rows in 5 test files, 5 Steps in MSP honest-records, 88 unaffected tests), probes and lock feasibility all pass, spec and items rendered and checked; glossary terms and ADRs 0034 to 0036 written; the one spec review is running. Lighthouse readiness had nothing open; receipts.config.json is committed; no do-not-flag entry closes.

## Next step

When the spec review reports, fix each issue once, re-render and re-run check_spec and check_items, run tree_guard verify --unattended, set the record handed-off, then record the hand-off decision and run pipeline setup with ~/.mitosis/mitosis/honest-run-records/facts.json.

## Decisions in force

- D1 hand-off: build honest-run-records as one MSP of five Steps through the drive: Hand off to the drive as MSP honest-records with Steps gate-history, main-checkout-name, result-every-exit, stop-records and abandoned-runs, after the check-author Step writes the 38 locked rows.

## Open risks

## Settled, do not reopen

## Where the details live

- Intent: /Users/Shared/pipeline-audit-2026-12/INTENT.md (I1-I11; mitosis row M7, M1, M3, P6)
- Defects: /Users/Shared/pipeline-audit-2026-12/METRICS-DEFECTS.md (N11, D9, N5, D11)
- Spec, decisions, record and items: docs/specs/honest-run-records.{md,decisions.md,record.json,items.json}
- Run home: ~/.mitosis/mitosis/honest-run-records/ (facts.json now; the rest once pipeline setup writes it)
