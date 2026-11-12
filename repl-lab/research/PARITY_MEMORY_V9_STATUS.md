# Parity and memory study v9: inspection, design status and blockers

**2026-11-12. OFFLINE ONLY. No model call, no container, no held-out read, $0 spent.**
Branch `claude/parity-memory-v9` (from `ed8407b`). The frozen evidence-coverage plan
`949300ae…` in the main checkout is untouched and still valid. Nothing in
`research/evidence/` or `var/` was changed. Protocol: `PARITY_MEMORY_V9_PROTOCOL.md`.
Derived outputs: `research/parity-v9-offline/`.

**No v9 experiment has run.** The pilot and the full study are blocked (section 6). Every
result below is a re-analysis of recorded runs.

## 1. What was inspected and whether it reproduces

| Item | Check | Result |
| --- | --- | --- |
| Lot 1 (pilot 1, plan `bdb21429`, 68 arms) | 1,566 archived files against `MANIFEST.json` hashes | all match |
| | `report.json` recomputed from `results.jsonl` with current code | identical, except a `campaign` key the current code adds |
| Phase B (plan `62ac8890`, 118 arms) | 2,684 archived files against hashes | all match |
| | `report.json` recomputed from `results.jsonl` | identical |
| | `var/` run copy against the archive | `results.jsonl` byte-identical |
| Verification ablation (plan `135230e4`, 144 arms) | 3,225 archived files against hashes | all match |
| Reuse causal, reuse economics, Q-SUBSTRATE A | 459, 545, 915 files against hashes | all match |
| Equivalence of inputs and settings | recorded `equivalence.json` | Lot 1 34 of 34 pairs, Phase B 59 of 59 pairs identical inputs and per-request settings |
| Memory and reuse studies | result documents against the scorecard | consistent (section 5) |

Disclosed, unchanged differences between the harnesses: streaming (Prime) against
non-streaming (Aljure); prompts and tool schemas; Prime's per-call output truncation
against Aljure's bounded surface; the Aljure controller runs on the host.

## 2. Discrepancies between recorded results and artifacts

1. **Phase B, "five arms failed on the cap".** The raw rows show **four** failed arms
   (Prime 9, 47, 95; Aljure 67). Prime arm 66 met the same refusal and a 429, but it
   **completed** with an answer file and scored 0.75. `HEAD_TO_HEAD_V8_PHASE_B_RESULTS.md`
   section 4 lists arm 66 as "provider error and no answer file". The headline table
   (Prime 56 completed, 3 errors) is correct. The primary estimate is unaffected.
2. **"No infrastructure failure" in Phase B.** `report.json` gives an infrastructure failure
   rate of 0.0 for both arms. The four cap failures carry `failure: null`, so the report
   counts them as ordinary errors. They are plan-caused. The gateway ledger shows
   **15 refused Prime request intents** in Phase B and **12** in the verification ablation
   (intent with no reservation; the relay answered 429). Lot 1: none.
3. **Relay 429s in the verification ablation.** Two Prime arms (21, 56) died after
   `rlm.spawn` children were refused. These are also recorded with `failure: null`.
4. **Worker-output truncation.** I found no arm in Lot 1, Phase B or the verification
   ablation that failed because of worker-output truncation. Truncated tool results:
   2 in Lot 1 (both arms completed), 0 in Phase B, 0 in the verification ablation. The
   recorded truncation defects are older: Prime `NativeCompletionMissing` with reason
   `output-limit` (fixed at `178bfc3`) and one truncated provider turn in 557 responses
   (`PROVIDER_TRUNCATION_RECOVERY.md`; the retry is off, 0 retries, in all three plans, and
   its live rate is unmeasured). If a different truncation failure is meant, I did not find
   its record.
5. **Diagnostic context count.** The recorded cap-unaffected diagnostic removes four
   (task, trial) items and keeps 47 contexts (+0.028). The v9 sensitivity rule removes the
   whole task: 46 contexts, +0.029, 95% [−0.049, +0.119]. Same conclusion.
6. **Planning assumption in `STATISTICAL_EVALUATION_PROTOCOL.md` section 9.** It planned with
   σ of 0.15 to 0.25 and 60 contexts. The measured context-level SD is 0.324.

## 3. Validity repairs made (offline, tested)

`benchmark/parity.py`, `test_python/test_parity.py` (7 tests; the 17 head-to-head tests
still pass). No scorer, harness or gateway code changed.

- **Failure classification** from the gateway ledger and the harness's own error, per arm.
- **Receipts** (`aljure-run-receipt-v1`) for every planned arm. Generated for Lot 1 (68) and
  Phase B (118): `receipts-lot1.jsonl`, `receipts-phase-b.jsonl`.
- **Explicit TOST** and a pre-specified sensitivity analysis.
- **Sample size and budget projection** from recorded paired variance.

Not yet done (needs a live fixture run, so it waits for the host gate): the driver does not
yet write the receipt and the failure class during a run; `parity.py` derives them after.

### Failure taxonomy (recorded runs, new classification)

| Run | Harness | Completed | budget-policy | harness-contract | model | infrastructure | Degraded but completed |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Lot 1 | Aljure | 33 | 0 | 1 (correct text answer rejected) | 0 | 0 | 0 |
| Lot 1 | Prime | 34 | 0 | 0 | 0 | 0 | 0 |
| Phase B | Aljure | 58 | 1 | 0 | 0 | 0 | 0 |
| Phase B | Prime | 56 | 3 | 0 | 0 | 0 | 1 (arm 66) |

Phase B faults and recovery: Aljure had 6 arms with a tool error, a rejection or a refusal;
5 completed, 1 scored ≥ 0.9. Prime had 4 arms with a refusal; 1 completed, 0 scored ≥ 0.9.
Prime does not recover from a relay 429.

## 4. Re-analysis of the recorded paired runs

| | Lot 1 (development, 17 contexts, pooled here; the recorded report is per suite) | Phase B (held-out, 49 contexts) |
| --- | --- | --- |
| Paired difference, Aljure − Prime | −0.048 | **+0.040** |
| 95% interval | [−0.150, +0.055] | [−0.044, +0.138] |
| 90% interval | [−0.135, +0.037] | [−0.031, +0.121] |
| TOST p at δ 0.05 | 0.49 | **0.41** |
| Decision | inconclusive | **inconclusive** |
| Sensitivity (failure pairs removed) | same | +0.029 [−0.049, +0.119], TOST p 0.31, inconclusive |
| Context-level SD | 0.222 | 0.324 |

Phase B secondary measures (all 118 arms):

| | Aljure | Prime |
| --- | --- | --- |
| Mean score / successes at 0.9 | 0.690 / 38 | 0.688 / 39 |
| Cost, total / per task | $0.99 / $0.0167 | $3.06 / $0.0519 |
| Model calls | 201 | 245 |
| Tokens: output / cache write / cache read | 41.8K / 204K / 564K | 51.1K / 920K / 2,510K |
| Latency p50 / p95 | 17.0 / 35.9 s | 23.1 / 38.0 s |
| Tool calls / errors | 198 / 3 | 189 / 0 |
| Command rejections / refused intents | 3 / 0 | 0 / 15 |
| Peak input tokens per call, p50 / p95 / max | 3.9K / 9.6K / 18.6K | 14.2K / 21.3K / 41.4K |
| Text-channel answers | 18 (mean 0.50) | 0 |

Pareto (Phase B, per length): Aljure is cheaper and faster in all six strata. Prime is not
dominated at 8K and 32K, where it scores higher (0.889 against 0.778; 0.727 against 0.545).
No stratum is decided.

**Power.** At the measured SD, an equivalence test at δ = 0.05 needs **360 contexts**
(power 0.80) or 455 (power 0.90). Phase B had 49. Its inconclusive result was certain
before it ran.

## 5. Decision table

Criteria: `PARITY_MEMORY_V9_PROTOCOL.md` section 8. They were written on 2026-11-12, after the
runs below, so the classification of existing evidence is retrospective. No v9 run exists.

| Hypothesis | Classification | Evidence |
| --- | --- | --- |
| **H1** Aljure reaches quality parity with Prime | **INCONCLUSIVE** | Phase B +0.040, 90% interval [−0.031, +0.121] is not inside ±0.05; TOST p 0.41; 49 of 360 needed contexts. Development runs lean to Prime (Lot 1 pooled −0.048; all four suites lower). |
| **H2** Aljure is cheaper without material quality loss | **INCONCLUSIVE** (cost part met, quality part open) | Cost ratio 0.32 held-out, 0.46 in Lot 1; paired cost difference −$0.035 per task. Quality: the 90% lower bound −0.031 is above −0.05 in Phase B, but on 49 contexts, one run, with four plan-caused failures; the criterion requires the planned sample. |
| **H3** Evolving memory beats stateless | **INCONCLUSIVE** (existing evidence is unfavourable) | No three-arm run exists. Learning-minimal: promotion and retention worked, 0 of 3 reuses, NO-GO. Thesis pilot: 0 proposals promoted, arms differ by noise, memory arms cost 45% more. Pilot 1: P − S +0.061 [−0.020, +0.162]; identical runs differ by 0.18. Reuse studies: 0 of 18 reuses when the rule is in the text; one working reuse under necessity. |
| **H4** Retained skills transfer to unseen tasks | **INCONCLUSIVE** (untested) | No run has measured transfer with a frozen library and the attribution rule. Learning-minimal task 6 shows one correct refusal of an incompatible skill. |
| **H5** Advantage holds on longer trajectories | **INCONCLUSIVE** (untested) | Recorded arms average 3.4 and 4.2 model calls. No long-trajectory suite is implemented. Across lengths 4K to 128K the cost ratio stays between 0.25 and 0.38, which is context length, not trajectory length. |

Answer to the final question, on current evidence: **Aljure is cheaper and faster.** Equal
quality is not established. No architectural advantage in memory or reuse is demonstrated;
the evidence so far points against autonomous reuse unless the rule is unavailable.

## 6. Blockers

| # | Blocker | State on 2026-11-12 | Who can clear it |
| --- | --- | --- | --- |
| 1 | No authorized budget for v9 | $0 authorized. Every earlier run was approved per plan hash. | owner |
| 2 | Host gate | Disk 4.9 GB free (floor 10 GB). Swap 93.7% (limit 90%). | owner (free disk, close applications) |
| 3 | Pinned images absent from the Docker daemon | SCI `40f00364…` and Prime `f3e30aaa…` are not loaded (third disappearance). Both archives are on disk. Loading needs disk space. | me, after blocker 2 |
| 4 | Held-out supply | 23 unread OOLONG windows; 60 prepared LongBench Pro contexts. 360 needed. The full LongBench Pro import (531 MB source) is not done. | me, after blocker 2 |
| 5 | LongBench Pro never run by either harness | SD and cost on it are unknown. Pilot P1 measures them. | pilot P1 |
| 6 | Q-MEMORY driver | Arms A and C exist; arm B, the two strata, the changed-rule task and the lifecycle receipt section are not built. | me (offline work) |
| 7 | H5 suite | No long-trajectory benchmark imported. | owner decision on the suite |
| 8 | OAuth credential | Not checked in this session. The gate needs ≥ 1 h. | owner |

## 7. Required budget

Authorized now: **$0.** Nothing was run.

| Step | Arms or tasks | Expected | High | Ceiling to approve |
| --- | --- | --- | --- | --- |
| Pilot P1, parity on LongBench Pro dev | 40 arms | $2.74 | $4.94 | **$22.75** |
| Pilot P2, memory lifecycle | 96 tasks | $1.92 | $3.46 | **$8.29** |
| Full parity study, δ 0.05, power 0.80 | 864 arms | $29.64 | $53.36 | **$71.17** |
| Full memory study | 864 tasks | $17.28 | $31.10 | **$35.93** |

Ceilings are reservation capacity (high estimate plus one per-arm cap of $17.81 for paired
runs with four concurrent calls, $4.83 for Aljure-only runs). Full-study figures use
OOLONG costs and variance; they will be recomputed after the pilots and frozen with a plan
hash. API-rate-equivalent; the subscription invoice is unknown.

## 8. Recommended next architectural changes

These follow from recorded evidence, not from a v9 result.

1. **Classify failures in the driver.** Write the failure class and the receipt during the
   run, and count `budget-policy` in the validity gate.
2. **Make Prime's 429 path symmetric or impossible.** Keep the four-reservation cap; record
   whether Prime retries a 429 (still unverified in `PRIME_PARITY_MATRIX.md` row 7).
3. **Measure the truncated-provider-turn rate** with `truncated_turn_retries` recorded, not
   silently applied.
4. **Verification where Prime verifies.** Both traced 32K losses and the Pairs losses are
   one mechanism: a cheaper judgement accepted without a tally. The audit contract gave
   +0.15 in both harnesses, so it is not an Aljure advantage; the open question is the
   evidence-coverage instruction (frozen plan `949300ae…`, not run).
5. **Text-answer channel.** 18 of 59 Phase B answers used it at mean 0.50 against 0.79.
   Require one computed check before a text answer is accepted. Test on development data.
6. **Memory.** Do not build more library machinery until the necessity stratum shows
   attributed reuse. Three studies agree that the model reimplements a rule it can read.
7. **Variance.** Run-to-run noise is as large as the paired difference variance. Repeats
   per task are as useful as new contexts for precision, and cheaper to supply.
