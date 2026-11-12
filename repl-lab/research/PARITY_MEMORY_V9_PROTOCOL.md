# Parity and memory study v9: protocol (pre-registration)

**Status: DESIGN. Not frozen. No plan hash. No inference, no Docker, no held-out read was
used to write it.** Written 2026-11-12 on branch `claude/parity-memory-v9` (from `ed8407b`).
Every number below comes from recorded runs through `benchmark/parity.py`; outputs are in
`research/parity-v9-offline/`. A paid run needs a frozen plan and the owner's approval of
its exact hash, as before.

Two questions, kept apart:

- **Q-PARITY** (H1, H2, H5): does stateless Aljure match native Prime on quality, at lower cost?
- **Q-MEMORY** (H3, H4): does persistent, validated skill memory improve repeated work, and does it transfer?

## 1. What is fixed and what changes

Fixed, reused unchanged: the paired driver (`benchmark/headtohead.py`), gateway and
accounting, official scorers, the estimator and decision rule of
`STATISTICAL_EVALUATION_PROTOCOL.md` section 5, δ = 0.05, the seeded order, the host
policy. The scorer is not modified. δ was set on 2026-10-28, before any held-out data,
and stays the primary margin.

New in v9:

1. A mechanical failure class per arm (`benchmark/parity.py`, `classify`):
   `infrastructure`, `budget-policy`, `harness-contract`, `model`, plus a `degraded` flag
   for an arm that completed after a refused provider call.
2. One receipt per planned arm, schema `aljure-run-receipt-v1` (section 6).
3. An explicit TOST p-value beside the bootstrap rule, and a pre-specified sensitivity
   analysis that removes infrastructure and budget-policy pairs.
4. A sample size derived from the recorded paired variance (section 3).
5. Three memory arms under one design (section 5).

## 2. Q-PARITY design

- **Arms:** Aljure (stateless, contract and SCI surface as in Phase B) and Prime (`c4c238ca`),
  same model, settings, budgets, context bytes and scorer. `benchmark.equivalence` must
  report zero mismatches.
- **Unit:** one question per independent held-out context. The context is the cluster.
- **Primary metric:** context-weighted mean paired deadline-aware score difference,
  Aljure − Prime. Every failure scores 0 and stays in the primary analysis.
- **Margin:** δ = 0.05. *Equivalent* only when the 90% cluster-bootstrap interval lies
  within ±0.05. The normal-approximation TOST p-value is reported beside it. A
  non-significant difference is never reported as parity.
- **Sensitivity (pre-specified):** the same analysis with every pair removed in which either
  arm is `infrastructure`, `budget-policy` or `degraded`. If the two analyses disagree, the
  result is INCONCLUSIVE.
- **Order and drift:** arms of one task run back to back, with a seeded, balanced arm order
  (existing `sequence`). Tasks from all strata run in one seeded interleaved order, so
  provider drift affects both arms of a pair equally. The report gives the paired
  difference per quarter of the run. A quarter-to-quarter range above 0.15 is reported as
  suspected drift and blocks an equivalence claim. The threshold is for the full study
  (about 108 pairs per quarter, standard error about 0.04). Phase B (15 pairs per quarter)
  shows a range of 0.20, which its own noise explains.
- **Budget policy:** `concurrent_requests` 4 and `usd_per_arm` $17.81 (four $4.32768
  reservations plus $0.50), so Prime subagents are admitted. No reservation refusal may
  occur by design. Any `budget-policy` receipt is a plan defect and is reported.
- **Validity gate:** more than 10% `infrastructure` plus `budget-policy` arms in either
  harness voids the claim (existing rule, now applied to both classes).
- **Tracked per arm (receipts):** score and success at 0.9, cost, input, output and cache
  tokens, agent and driver latency, tool calls and errors, command rejections, provider
  retries, refused intents, failure class, recovery (a fault followed by a score ≥ 0.9),
  and peak input tokens per call as the context-consumption measure.

## 3. Sample size

Source: Phase B run-1 (49 held-out contexts, 20% of tasks repeated).
`python3 -m benchmark.parity power --run <phase B run>`.

- Context-level paired difference: mean +0.040, **SD 0.324**. 35 of 49 contexts are ties.
- Run-to-run noise from the repeated tasks (10 per harness): variance 0.178 for one paired
  trial, as large as the whole single-trial difference variance (0.162). The paired noise
  is mostly the model's run-to-run variation, not context difficulty. Ten tasks is a weak
  basis; treat the split as a planning range.

Contexts needed for the TOST at α = 0.05, same design as Phase B:

| Margin δ | True difference | Power 0.80 | Power 0.90 |
| --- | --- | --- | --- |
| **0.05 (primary)** | 0.00 | **360** | 455 |
| 0.05 | 0.02 | 722 | 1,000 |
| 0.10 (secondary, coarse) | 0.00 | 90 | 114 |
| 0.10 | 0.02 | 102 | 141 |

Phase B had 49 contexts. Its 90% interval half-width was about 0.076, so it could not
have shown equivalence at δ = 0.05 even with a true difference of zero.

**Planned n: 360 held-out contexts, one question each, 20% repeated** (864 arms). The
planning SD comes from OOLONG-synth. It must be re-estimated on the benchmark that
supplies the contexts (section 4) before the freeze. The δ = 0.10 row may be reported as a
labelled secondary analysis; it never replaces the primary.

Projected cost at Phase B rates ($0.0167 Aljure + $0.0519 Prime per pair):

| Plan | Arms | Expected | High (1.8×) | Reservation ceiling needed |
| --- | --- | --- | --- | --- |
| δ 0.05, power 0.80 | 864 | $29.64 | $53.36 | **$71.17** |
| δ 0.05, power 0.90 | 1,092 | $37.47 | $67.44 | $85.25 |
| δ 0.10, power 0.80 (secondary only) | 216 | $7.41 | $13.34 | $31.15 |

The ceiling is reservation capacity (high estimate plus one $17.81 per-arm cap), not
expected spend.

## 4. Held-out supply

- OOLONG-synth: 49 windows were consumed by Phase B. 23 unread windows remain
  (`coverage-dev` build, pinned reserve). OOLONG cannot supply 360.
- LongBench Pro (English, without T4): 484 independent contexts; 10 are development,
  60 are prepared as `longbench-pro-heldout`. The importer and scorer exist and pass a
  behavioural test; neither harness has run this suite.
- **Primary source for the full study: LongBench Pro held-out contexts**, stratified by
  length, selected by the seeded rule of `BENCHMARK_SUITE_MATRIX.md`. The 23 OOLONG
  windows form a second, separately reported stratum (a replication of Phase B, not pooled
  into the LongBench Pro primary).
- A held-out context is used once. No configuration, prompt or helper is tuned on held-out
  results. Development and held-out lists are fixed in the manifest before the first run.

## 5. Q-MEMORY design

Aljure only. Same model, tools, budgets and presentation in all arms.

| Arm | Cross-task state | Existing mechanism |
| --- | --- | --- |
| **A stateless** | none | trajectory arm A |
| **B retrieval** | read-only library collected in an earlier acquisition pass; no proposal, no promotion | `inspect-v1` with a frozen pin, acquisition off |
| **C evolving** | proposals after each task; validation on an independent panel; promotion into the persistent library | acquisition arm E, `promote!` |

- **Families:** six rule families (routing rules of different shape, a parser family, a
  tally family). Each family appears in two **strata**: *rule-in-text* (the task restates
  the rule) and *necessity* (the rule is withheld after the first task, so only memory
  carries it). Three earlier studies found 0 of 18 reuses in the rule-in-text stratum and
  reuse only under necessity; both strata are kept so that result can replicate or fail.
- **Trajectory per family:** four repetitions on new records (learning curve), then, with
  the library frozen and a new process: two **transfer** tasks from an unseen family
  variant, one **incompatible** task (the skill must be refused), one **changed-rule** task
  (a stale skill gives a wrong answer).
- **Replicates:** three seeded task orders per arm. Libraries never cross arms, families'
  replicates or strata.
- **Lifecycle instrumentation (all recorded per task):** library pin before and after;
  proposals; validation outcome and panel gain; promotions and rejections with reasons;
  retrieval events; `artifact_inspect` and `artifact_call` with code hash, arguments hash
  and result hash; whether the invoked result reaches the final answer (answer-dependence
  check: the answer equals the skill's output or a recorded function of it).
- **Attribution rule:** a correct task counts as *learning evidence* only when a promoted
  (C) or retrieved (B) skill was invoked by code hash in that task and the answer depends
  on its result. A correct answer that reimplements the rule counts as stateless work.
- **Measures:** score and cost by repetition index (learning curves, per arm); reuse rate on
  eligible tasks; promotions per proposal; token and cost difference against A at the
  same position, with acquisition, validation and proposal turns charged to B and C;
  **negative transfer** (C − A on transfer and incompatible tasks); **contamination**
  (share of changed-rule tasks where a stale skill was invoked and the answer is wrong;
  share of incompatible tasks where a skill was invoked); transfer score on unseen tasks.
- **Analysis unit:** the family-replicate block. Paired difference C − A (and B − A, C − B)
  per block, cluster bootstrap over family-replicate blocks, same δ and decision rule.
- **Size:** 6 families × 2 strata × 8 tasks × 3 arms × 3 replicates = 864 tasks, 36 blocks
  per arm. Recorded cost is $0.011 to $0.028 per task; expected about $17.28, high $31.10,
  ceiling $35.93 (high plus one $4.83 single-reservation cap). The pilot fixes the block
  variance; the block count is then recomputed with `contexts_needed`.

## 6. Receipts

`python3 -m benchmark.parity receipts --run <run dir> --out <file>` writes one JSON line
per planned arm: `configuration` (plan, config and protocol hashes, model, settings,
limits), `versions` (source commit, Prime commit, images), `task` (suite, task and context
identity, trial, order), `outcome`, `cost` (USD, calls, tokens), `latency_ms`, `tools`,
`retries`, `context`, `failure` (class, code, recorded code, degraded, detail). An arm the
run never reached gets a `not-attempted` receipt. The command refuses to write inside the
run directory. The trajectory runner must emit the same schema with a `memory` section
(section 5 lifecycle fields) before the Q-MEMORY freeze.

## 7. Execution order and budget gates

1. **Pilot P1 (parity instrumentation):** `longbench-pro-dev`, 10 contexts, both harnesses,
   every task repeated once: 40 arms. Purpose: scorer on real answers, receipts, pairing,
   SD and cost on this benchmark. Expected about $2.74 (Phase B pair cost doubled for
   longer contexts), high $4.94, ceiling $22.75.
2. **Pilot P2 (memory lifecycle):** two families, both strata, three arms, one replicate:
   96 tasks. Expected about $1.92, high $3.46, ceiling $8.29. Purpose: prove every
   lifecycle event is recorded and the attribution rule is computable.
3. Recompute n and cost from the pilots. Freeze the full plans. The full study runs only
   if an approved budget covers its ceiling. Otherwise report the required ceiling and stop.
4. Pilots are development data. They never enter a held-out estimate.

## 8. Hypotheses and decision criteria (fixed here, before any v9 run)

| | SUPPORTED | REJECTED | otherwise |
| --- | --- | --- | --- |
| **H1** parity | primary decision *equivalent* at δ 0.05 on ≥ 360 held-out contexts; sensitivity agrees; validity gate passes | primary decision *inferior*, or *superior* (reported as "not parity: Aljure higher") | INCONCLUSIVE |
| **H2** cheaper without material loss | 90% lower bound of the score difference > −0.05 **and** paired cost ratio ≤ 0.70 with the 95% upper bound of the paired cost difference < 0 | score *inferior*, or 95% lower bound of the paired cost difference > 0 | INCONCLUSIVE |
| **H3** evolving > stateless | on repetitions 2 to 4: C − A ≥ 0.05 with 95% lower bound > 0, **or** C equivalent to A with total cost (acquisition included) lower, 95% upper bound < 0; **and** attributed reuse on ≥ 50% of eligible tasks | C − A *inferior*; or the full planned sample ran and attributed reuse is < 10% of eligible tasks | INCONCLUSIVE |
| **H4** transfer | on transfer tasks, frozen library: C − A ≥ 0.05 with 95% lower bound > 0, attributed reuse on ≥ 50%, and contamination ≤ 10% | C − A *inferior* on transfer tasks, or contamination > 25% | INCONCLUSIVE |
| **H5** advantage holds on long trajectories | on a suite whose tasks need ≥ 20 model calls for Prime at the median: H2 criteria hold, and the score difference is not lower than on the short suite by more than 0.05 (95% upper bound) | on that suite Aljure is *inferior* or its cost ratio exceeds 1.0 | INCONCLUSIVE |

Strata are defined by the task (suite, length, family), never by an outcome such as the
observed call count. H5 needs a long-trajectory suite; none is implemented. Recorded arms
use 3.4 (Aljure) and 4.2 (Prime) model calls on average.

## 9. Not allowed

No tuning on held-out results. No scorer change. No silent retry: a retried provider turn,
a correction and a refused call are each recorded and counted. No exclusion of a failed
arm from the primary analysis. No equivalence claim from a non-significant difference. No
learning claim from task success without the attribution rule.
