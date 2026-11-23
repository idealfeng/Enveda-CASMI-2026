# ── Configuration ─────────────────────────────────────────────────────────────────────────────
VARIANT = 'CUSTOM'
#   V0  baseline 0.465 answers, no neural term
#   V1  public 0.466 recipe: neural reciprocal-rank fusion, weight 0.25 everywhere
#   V2  leader-safe consensus: rank 1 as V1, ranks 2-25 at neural weight 0.50   (upstream default)
#   V3  V2 + tail rescue: outside candidates may take the last 3 places by neural score
#   V4  bold consensus: rank 1 as V1, ranks 2-25 at neural weight 1.00
#   'CUSTOM' uses the verified 0.477 optimal weights (w_top=0.25, w_mid=0.75, rescue=0)
CUSTOM = dict(w_top=0.25, w_mid=0.75, rescue=0)

RRF_OFFSET = 3.0              # k in 1/(k + rank), as in the public recipe
COMMIT_MODE = 'fast'         # 'smoke': commit run validates 12 visible molecules and asserts all stages;
                              #          the scoring rerun on hidden test executes in full
OUTSIDERS_PER_MOLECULE = 20   # candidate pool for the tail rescue (V3, or CUSTOM with rescue > 0)
TIME_GUARD_HOURS = 7.5        # optional stages are skipped once the session has run this long
QUIET_LOGS = True             # one line per pipeline stage here; full logs stay in /kaggle/working/*.log
ENABLE_TAIL_SLOT = True
PHYSICAL_POST_SECONDS = 1500

# Physical switches the fragment check; PROVENANCE the provenance reranker; neural model: Saner Turhaner v1
PHYSICAL = True
PROVENANCE = False
# Variant M: fragment check reads variants/submission_V2.csv;
# merge cell keeps its rank-1 moves unblocked on the CUSTOM order
FRAG_ON_V2 = True
# InChIKey-14 deduplication: removes redundant stereoisomers within candidate pool
ENABLE_K14_DEDUP = True

# ── Final layer (baidalinadilzhan) ──────────────────────────────────────────────────────────────
# Documentation-prior weights on ranks 2-25 (MID: 0.10 / 0.05 / 0.02), spectral-library bonus only for molecules whose
# best library match reaches LIB_HIT_GATE, the pipeline's leader pinned at rank 2 after a fragment-check leader move,
# metric-exact deduplication (the scorer's own key) and empty slots filled with scored outside candidates.
POP_W, SPEC_W, NP_W = 0.12, 0.12, 0.12
LIB_HIT_GATE = 0.78
PIN_OLD_LEADER = True
OUTSIDER_FILL = True

# ── v8 (romanrozen) ──
V8 = 'MASS'                   # 'MASS' | 'RR' | 'BOTH' | 'BASE' (the Version 22 rule exactly)
assert V8 in ('MASS', 'RR', 'BOTH', 'BASE'), V8
MASS_ON = V8 in ('MASS', 'BOTH')
RR8 = V8 in ('RR', 'BOTH')
MASS_CENTER, MASS_FREE, MASS_FULL, MASS_W = -1.5, 3.0, 8.0, 0.15   # ppm of (exact - neutral)/neutral; above NP_W 0.12
MASS_LEAD_OFF, MASS_LIB_TAU = 5.0, 0.9                              # rank-1 rule: leader beyond 5 ppm, library < 0.9
RR8_ALPHA = 1.0               # weight of the reranker against the list's own order (z-scores)
RR8_LIB_TAU = 0.9
RR8_BUDGET_SECONDS = 1800
RR8_LIMIT_SECONDS = 9 * 3600 - 1800   # never start a step past 8.5 h of session time
RR8_MIN_SECONDS = 600
MASS_PEN, MASS_PPM = {}, {}   # filled by the v8 mass cell: {molecule_id: {smiles: penalty <= 0}}, {..: {smiles: ppm}}

# ── v15 additions ────────────────────────────────────────────────────────────────────────────────
# Every v14 code cell runs byte for byte. v15 adds three fixes that only act where a guess or a promotion is provably
# inconsistent with the measured spectra, plus answer snapshots and a final safety net.
# Domain fixes (each one only touches lists where a structure is provably inconsistent with the measured spectra)
FULL_ADDUCT_MASS = True       # the v8 mass table also covers [M-H2O+H]+, [M-2H2O+H]+ and [M-H2O-H]- (exact shifts)
EXTLIB_MASS_CHECK = True      # library rank-1 promotion only when the reference structure's neutral mass fits the query
EXTLIB_CROSS_ADDUCT = False   # also look up non-protonated queries at their [M+H]+/[M-H]- m/z (off: more promotions lost before)
FINISH = True                 # lossless finishing: metric-key dedup, unparseable / mass-impossible removal, tail refill
V15_MASS_PPM, V15_MASS_DA = 50.0, 0.005   # "impossible" = outside 50 ppm + 5 mDa of every spectrum's neutral mass (timsTOF: ~5 ppm)

# Neutral-mass shifts for all ten test adducts: neutral = precursor_mz - shift (H+ 1.007276, H2O 18.010565)
V15_ADDUCT_SHIFT = {
    '[M+H]+': 1.007276, '[M-H]-': -1.007276, '[M+Na]+': 22.989218, '[M+NH4]+': 18.033823, '[M+K]+': 38.963158,
    '[M+CH2O2-H]-': 44.998201, '[M+Cl]-': 34.969402,
    '[M-H2O+H]+': 1.007276 - 18.010565, '[M-2H2O+H]+': 1.007276 - 2 * 18.010565, '[M-H2O-H]-': -1.007276 - 18.010565}