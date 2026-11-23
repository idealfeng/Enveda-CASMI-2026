## Ours: what we measured

### Every submission on the 0.495 base (our account, public board)

| ref | change against the base | public LB |
|---|---|---:|
| 58528646 | none: taeyangg4's notebook run verbatim | 0.495 |
| 58529158 | + UNIQ 1.0 (library rule only) | 0.495 |
| 58588574 | + UNIQ 1.1 (FPNet fallback for duplicate leaders without references, margin 0.10) | 0.495 |
| 58588597 | + UNIQ 1.1 (margin 0.0: every duplicate group decided) | 0.495 |
| 58615999 | + UNIQ 1.1 (0.10) + overlay checks | 0.495 |
| 58638441 | + UNIQ 1.1 (0.0) + overlay checks | 0.495 |
| 58641177 | the same with the external-library rank-1 overlay switched OFF | 0.488 |
| **58655983** | **+ UNIQ 1.1 (0.0) + overlay checks + APRIOR, ranks 2-25 (this notebook)** | **0.498** |
| 58656134 | the same + APRIOR-G: the prior may change rank 1 (see below) | 0.459 |

Two more lessons sit in the table: the external-library overlay is worth +0.007 on this board (0.495 against 0.488), and
the same prior that helps below rank 1 costs 0.036 when it is allowed to change rank 1. Earlier arms (the k3rn3l
"apex498" cell, the POOL-GEN generator, diagnostic probes) are in the earlier versions of this notebook.

### APRIOR: the data and the model

- **Data.** `train.parquet` holds `enveda-180`: 182,941 molecules and 1.15M timsTOF spectra from the same campaign as the
  test. Per molecule, the label is which of [M+H]+, [M-H]-, [M+CH2O2-H]- and [M+Na]+ it was recorded with (rates 0.93,
  0.38, 0.06, 0.06).
- **Model.** One LightGBM classifier per adduct on 1,057 features: Morgan count fingerprint (radius 2, 1,024 bits), 22
  acid/base SMARTS counts (carboxylic, sulfonic and phosphoric acids, phenols, basic amines, pyridines, guanidines, esters, ...) and 11 RDKit descriptors. It trains
  in the scoring rerun on 60,000 sampled molecules with 300 trees, under its own time cap; any error keeps the input file
  byte for byte.
- **Held-out ROC AUC** (figure C): [M-H]- 0.946, formate 0.903, [M+H]+ 0.824, [M+Na]+ 0.751.
- **Score.** For candidate `s` of a molecule with recorded pattern `y`: `ll(s) = sum_a y_a ln p_a(s) + (1 - y_a) ln(1 - p_a(s))`,
  with p clipped to [0.001, 0.999]. The list is re-ordered by `-1.5 ln(rank) + 0.5 ll`, with rank 1 kept in place.
- **Calibration** (figure D). On held-out enveda-180 molecules the log-likelihood gaps are honest. On the 250 Enveda
  natural-product examples they are over-confident (a gap of 4 is right about 80% of the time, not 98%), which is why the weight is 0.5.
- **Why "not recorded" is soft evidence.** The visible test keeps about half of each molecule's spectra (3.0 per molecule
  against 6.3 in enveda-180; [M+H]+-only molecules are 64.5% of the test against 55.4% of the train). An adduct missing
  from the test file was often recorded but not included.

### APRIOR-G: why letting it change rank 1 failed

APRIOR-G let a challenger from ranks 2-5 take rank 1 when the fingerprint model could not separate it from the leader
(|z gap| <= 0.5) and the pattern evidence beat ln(rank); leaders with library evidence were protected. Offline, on
fingerprint-ranked lists, it was the best rule (+0.0024 held-out, +0.0082 on the NP examples; 16 right / 6 wrong and 4 right / 1 wrong
rank-1 changes). On the board it scored 0.459, about nine wrong rank-1 changes among ~125 molecules. Our reading: the real
stack's leaders carry evidence (library matches, the test-set network, the neural scorer, the mass rule) that the fingerprint
model does not see, so "the fingerprint model cannot separate them" is not "the stack is unsure". The cell keeps the gate,
switched off (`_AP_GATE = False`).

### Settings of the scored run

`_AP_LAM = 0.5`, `_AP_GAMMA = 1.5`, `_AP_KEEP1 = True`, `_AP_GATE = False`, `_AP_N_TRAIN = 60000`, `_AP_TREES = 300`.
`_AP_ON = False` turns the cell into a no-op.