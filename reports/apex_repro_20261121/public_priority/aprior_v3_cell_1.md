# Enveda CASMI | Stack + APRIOR + UNIQ | LB 0.498

**Public LB 0.498** (MRR@25), submission 58655983 of 2026-11-21, made from a private copy with exactly these pipeline cells;
this version of the notebook is submitted as well, and the Code tab shows the best score over this notebook's versions
(versions before this one held our UNIQ + probes write-up, 0.495). The best public notebook we build on scores **0.495**,
also on our account. The gain is small and we say so plainly: +0.003 is less than one
molecule moving from rank 2 to rank 1 (about 0.004 on a ~125-molecule public board), and reruns of the same code vary by about
±0.002. It is one run.

| | |
|---|---|
| base | taeyangg4's [CASMI26 LB 0.495 Network + FR + P5 Tail](https://www.kaggle.com/code/taeyangg4/casmi26-lb-0-495-network-fr-p5-tail): its cells are here unchanged, except the external-library overlay cell, where our checks are marked `# ours` |
| **new here** | **APRIOR** (cell *Ours: APRIOR*): which adducts a molecule is recorded with depends on its structure (acids ionise as [M-H]-, bases as [M+H]+). A gradient-boosting model learns this from the 183k `enveda-180` molecules of the train file (the test's own timsTOF campaign); each answer list is re-ordered by `-1.5 ln(rank) + 0.5 log-likelihood of the molecule's recorded adduct pattern`. **Rank 1 is never changed by it**: it re-orders ranks 2-25 |
| ours, earlier | **UNIQ 1.1** (cell *Ours: UNIQ*): every test molecule is a different structure, so a structure that is rank 1 of several molecules stays with the molecule that matches it best. **Overlay checks** (in the external-library cell): structure identity by InChIKey first block instead of the SMILES string, an exact-mass check of the matched structure, and a rank-2 hedge for matches of cosine 0.72-0.80 (idea: zz3t3rn41). Both scored 0.495 on their own; see the earlier versions of this notebook |
| run | commit run: the base's fast path (placeholder answers; the APRIOR and UNIQ cells run self-tests and dry runs); scoring rerun: every stage, internet off, T4 |

**How APRIOR can still touch rank 1.** It runs before UNIQ. When UNIQ moves a duplicated rank-1 structure down, the molecule's
new rank 1 is its rank 2 after APRIOR. That is the only way it reaches rank 1.

**What is not ours.** Everything that produces the answer lists before the APRIOR cell is other people's public work:
taeyangg4's notebook and the lineage it credits (guhongbin, analyticaobscura, ozertuu, heliosli, Takumu Hata, popwenman,
zz3t3rn41, Roman Rozen, Saner Turhaner, Dmitrii Gluzdov, Ahmed Berat Özer, Huseyin Emre Aksoy, samartalwar and the others named
in its write-up), and the public datasets in the credits table. From the next cell down to *Ours: APRIOR*, the text is
taeyangg4's write-up, unchanged: "we" and "Ours · 1-3" there mean taeyangg4.

**Thank you** to all of them. This competition's public notebooks are an unusually open, well-documented lineage, and our
experiments were only possible because their code, models and datasets were shared with credits and licences.

**Code version.** The code cells are those of the scored copy (its version 1) with one difference in the APRIOR cell: its version 2
fixed its commit-mode self-test (two asserts depended on a default) and added a library-protection branch that only runs when
rank 1 may change (`_AP_KEEP1 = False`). With the scored setting `_AP_KEEP1 = True` the scoring path is identical. The figure
cell above reads no input and writes no file.

**Reading map.** taeyangg4's write-up and pipeline → *Ours: APRIOR* → *Ours: UNIQ* → *Ours: what we measured* → *Credits*.