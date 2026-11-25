# Public higher-solution audit — 2026-11-25

## Decision

Kaggle confirmed the team's previous V7 reproduction at **0.505** (58783014). Ishan's public **0.509** virtual natural product (VT) notebook adds an independent candidate source. Kaggle's public team endpoint confirms Ishan's 58766113 score, and the notebook identifies version 1 as the scored recipe. Its 24 executable cells match the local V3 snapshot byte for byte. [Official readbacks](official_binding.json)

The official leaderboard snapshot read through the authenticated Kaggle API on 2026-11-25 is already substantially higher than this public line: `0.554`, `0.551`, `0.546`, `0.545`, and `0.542` for the first five displayed teams.  The API view exposes team and score but no source/submission linkage, so none of those five results is represented as a public, reproducible recipe here.

## Evidence hierarchy

| Evidence | Score | Status | Interpretation |
|---|---:|---|---|
| Team frozen experimental parent | 0.498 | official submission 58715019 | C2 ablation reference. |
| Team V7 reproduction | 0.505 | official COMPLETE, submission 58783014 | +0.007 displayed gain from the complete V7 recipe. |
| Ishan VT version 1 | 0.509 | official team submission 58766113, with version identified in the public notebook | V1 and downloaded V3 have identical executable cells. The author's .505 without VT is a separately reported result. |
| `goodpjw2008` wrapper of the VT route | 0.509 | official team endpoint verifies `58839350`; the author cites a separate submission `58838097` | The team score is confirmed. Its exact equivalence to the notebook revision is reported by the author. |
| `govindupadhyay1307` VT fork | 0.512 | title/self-report; notebook completed | Useful corroboration of active VT experimentation, not accepted as an independently verified score. |
| Public notebooks titled 0.514–0.515 | 0.514–0.515 | self-reported titles | No official binding found. Do not use as a result claim. |
| Official live leaderboard | 0.554 maximum observed | authenticated Kaggle leaderboard API | Confirms that stronger private or not-yet-attributed methods exist. It does not reveal their implementation. |

## Audited public source

Primary source pulled without modifying production code:

- Notebook: `ishankarnick/casmi26-lb-0-509-47-7m-virtual-natural-products`
- Public notebook SHA-256: `5f2557c2ddd8a134f272ae06f52bc32b9751dfbc4510ebf708950e9cd9814f0e`
- Metadata SHA-256: `246dca3b2d4b903057636cb87bec182a8f9f77df6b4ee4017f7d2b25882bc342`
- Saved source: `notebooks/ishan509/`

Its central addition is `ishankarnick/casmi26-vt0`, a mass-sorted database of roughly 47.7 million one-step virtual natural-product derivatives.  The route retrieves structures in a tight mass window and scores them with two extra spectrum-candidate models plus a learned route prior.  It then merges at most ten novel candidates into the existing list.  The checked configuration permits intervention starting at rank 1 (`pmin=1`) with a stricter rank-1 margin, then fills ranks 3–8.  This is **candidate recall plus ranking**, not a tail-only reranker and not a protected-top-1 module.

The local replay uses `ishankarnick/casmi26-vt0` version 1 and `ishankarnick/casmi26-vtlp` version 2, both labelled CC BY-NC-SA 4.0 by Kaggle. VT0 and the active e1 prior occupy 4.31 GiB unpacked. The source defaults to `COMMIT_MODE='fast'` for its visible run. The local replay invokes the original VT runner with genuine C2 spectra and checks that both neural models run. A team submission of the full recipe would have a separate official readback.

The source continues the same public stack already under audit: P5 before FR, APRIOR, UNIQ, NPX and E180X.  Therefore its apparent public delta cannot be attributed solely to VT without an ablation.  It nevertheless adds a genuinely independent candidate source relative to the frozen 0.498 recipe.

The Windows component replay completed all 189 C2 queries. The public merge lowered MRR@25 from 0.855671 to 0.832591 and lost two correct leaders. Preserving the top two gave 0.845628 with all leaders intact. Recall remained 187/189 throughout. Neither missed truth appeared in its raw VT mass window. The current replay provides evidence of insertion harm on this highly covered cohort. No new Kaggle submission was made. [Experiment, paired results and reproduction commands](EXPERIMENT.md)

## Relation to the just-finished isolated FR/NPX experiment

The corrected four-arm [189-query C2 evaluation](../npx_fr_20261123/factorial_v7_gate_deny/metrics.json) used the NPX model with the public gate keys excluded.

| Arm | MRR@25 | Top-1 | Recall@25 | Paired result vs base |
|---|---:|---:|---:|---|
| Base | 0.855671 | 146/189 | 187/189 | — |
| FR after P5 | 0.855980 | 146/189 | 187/189 | +0.000309; 1 improve, 1 harm; 95% bootstrap CI [-0.001190, 0.002116] |
| NPX | 0.855671 | 146/189 | 187/189 | 62 lists reordered, zero correct-rank changes |
| FR + NPX | 0.855980 | 146/189 | 187/189 | identical to FR |

The V7-inspired NPX fit excludes evaluation identities, locked-role keys and public NP-gate keys. 3,386 of 4,493 tail logits were clipped at +4, including 40 of 41 movable correct candidates.

Thus FR-after-P5 remains a small, statistically unresolved permutation effect in this isolated panel; NPX has no independent support here.  Neither warrants a production change or a Kaggle submission by itself.

## Local validation sequence

1. Freeze this source snapshot and build a VT preflight manifest: source hashes, all attached asset versions, licence/provenance review, exact execution guards, expected disk/RAM/runtime, and tests that distinguish fast visible mode from full inference.
2. Audit training exposure for the nonlocked cohort. The x1full data card declares a full official-train refit, and VTLP uses candidate-pool membership as supervision. C2 masks same-identity references. Its results are suitable for a controlled component diagnostic, with an independent identity-held-out validation still outstanding.
3. On the existing non-locked panel, run three fixed recipes without tuning: frozen 0.498-derived base, VT candidate generation only, then VT generation plus the source's fixed scoring/merge rule.  Report candidate recall separately from rank movement.
4. Retain rank-1 changes as an explicit high-risk stratum.  Evaluate a rank-3–8-only safety projection only as a pre-specified robustness check, never select it from labels.
5. For a training-identity-held-out panel, the extlib2 audit found 115 official identities absent from official train and the historical AB libraries. A preliminary spectrum screen retains 114 identities and 1,358 spectra. Current AB, static candidate membership and instrument coverage need checking before this panel can answer the VT recall question. [Existing extlib2 identity audit](../extlib2_increment_20261114/bounded_official_identity_audit.json)

## Pulled comparison sources

These are preserved for attribution and code comparison only:

- `notebooks/goodpjw509/` — SHA-256 `a560e5556ba448113efdd92cbee79e71ea913e1a37b67ded43610efe75d79169`
- `notebooks/govind512/` — SHA-256 `c01a4ed46542be6e2964dc058870c917606e2f5ab899b209a9bf8ea9d7d53d61`
- `notebooks/ozertuu_gold/` — SHA-256 `7eec9fa1b349f2d5acd4bf310a161765d9c33c1b7bf40e1422f48ef9c64cc0db`
- `notebooks/mizero_vnp/` — SHA-256 `27354a6588c34fca40e608f7aae2b7226880bed8bc38fe744926433dd4a2f0c4`

All claims made only in notebook prose remain claims until independently replayed.
