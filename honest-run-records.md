# honest-run-records: Mitosis records tell the truth: every gate kept, a summary at every stop, the main checkout's name, structured refusal reasons
Status: active
Updated: 2026-12-08T07:33:09.594Z
Next ids: c2 D2 R1 S1

## Goal

Implement mitosis's share of the owner's 2026-12-07 audit intent (M7, M1 for mitosis's own records, M3, P6) through the full lane of the request pipeline, unattended, ending in a FEATURE pull request the owner merges.

## Done when

- [ ] c1 The run's FEATURE pull request is open, with every confirmed review blocker fixed or listed, and pipeline drive wait has returned for the run

## Where things stand

Stage 2 under way: pipeline setup pushed FEATURE branch fix/honest-run-records and wrote the run home, the run's do-not-flag list keeps 6 entries and closes none, and the drive holds the run with one pipeline drive wait running in the background. Stage 1 done: interphase handed off (record status handed-off, 9 criteria, 38 locked rows in 5 test files, 5 Steps in MSP honest-records, 87 unaffected tests). The one spec review found nine issues, each fixed once: three relock and hand-off tests moved into result-every-exit, the abandoned close writes to the caller's store and keeps an existing summary, every exit closes open Lanes, summaries are written before the run end, and two signal-handler rows were added as criterion 5.9. Probes, lock feasibility, check_record, check_spec, check_items and tree_guard verify all pass. Lighthouse readiness had nothing open; receipts.config.json is committed; no do-not-flag entry closes.

## Next step

When pipeline drive wait returns, report its next sentence, the run's state and any pull request links; park the thread with that next sentence unless the run is in ready-pr after clean-up, which closes it.

Needs: D1.

## Decisions in force

- D1 hand-off: build honest-run-records as one MSP of five Steps through the drive: Hand off to the drive as MSP honest-records with Steps gate-history, main-checkout-name, result-every-exit, stop-records and abandoned-runs, after the check-author Step writes the 38 locked rows.

## Open risks

## Settled, do not reopen

## Where the details live

- Intent: /Users/Shared/pipeline-audit-2026-12/INTENT.md (I1-I11; mitosis row M7, M1, M3, P6)
- Defects: /Users/Shared/pipeline-audit-2026-12/METRICS-DEFECTS.md (N11, D9, N5, D11)
- Spec, decisions, record and items: docs/specs/honest-run-records.{md,decisions.md,record.json,items.json}
- Run home: ~/.mitosis/mitosis/honest-run-records/ (charter, run.zsh, items, facts, do-not-flag list, and the glossary and decision records setup moved out of the checkout)
