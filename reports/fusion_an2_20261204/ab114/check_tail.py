"""Show what the rank-two guard protects when the frozen tail follows it."""

import argparse
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from an2 import Nomination, insert, raw_identity
from score_analog_component import ROOT, sha, write
from validation import metric

GL = ROOT / "assets/kaggle/dmitriigluzdov/casmi26-attributed-v4g-reproduction-assets/v9/casmi26-glacier/gl_fuse.py"
GL_SHA256 = "ea390f5f29705c015f39c509cc2b86e6a360d0bb90db61c87c507068f38ae58e"


def check(out):
    if sha(GL) != GL_SHA256:
        raise ValueError("GLACIER tail helper fingerprint changed")
    spec = spec_from_file_location("as355_gl_fuse", GL)
    fusion = module_from_spec(spec)
    spec.loader.exec_module(fusion)

    a = "CCCO;COCC"
    donor = "CC(O)C"
    nomination = Nomination(1.0, "synthetic", raw_identity(donor), donor, 0.1)
    b, action = insert(a, nomination, official=True)
    assert action.action == "inserted" and b == f"CCCO;{donor};COCC"

    def rank(anchor, scores):
        smiles = metric.parse_guesses(anchor)
        order = fusion.rerank_multi(
            smiles, None, [1 / i for i in range(1, len(smiles) + 1)],
            [metric.molecular_formula(smi) for smi in smiles], [scores, scores], [0.5, 0.5],
            top_n=25, min_covered=2,
        )
        final = [smiles[index] for index in order]
        assert set(final) == set(smiles) and len(final) == len(smiles)
        return final

    a_final = rank(a, {"CCCO": 0.0, "COCC": 0.0})
    b_final = rank(b, {"CCCO": 0.0, donor: 1.0, "COCC": 0.0})
    assert a_final[0] == metric.parse_guesses(b)[0] and b_final[0] == donor
    write(out, dict(
        scope="synthetic_an2_then_frozen_tail_no_labels", rdkit=metric.assert_official_rdkit(),
        gl_fuse_sha256=GL_SHA256, check_source_sha256=sha(Path(__file__)),
        a_at_anchor=metric.parse_guesses(a), b_at_anchor=metric.parse_guesses(b),
        a_final=a_final, b_final=b_final,
        same_top1_after_insert=True, same_top1_after_ice_gl=False,
        both_tail_passes_preserve_candidate_sets=True,
    ))
    print("Insertion preserves the first slot; the frozen tail can change its identity.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    check(parser.parse_args().out)
