# ===== EXP317: CONSENSUS LEADER RANK-2 SOVEREIGN INSURANCE HEDGE =====
# Evaluates whether the original undisputed Variant M consensus leader was displaced from Rank 1.
# If displaced to Rank 3+ or absent from top 2, pins it directly to Rank 2!
# Rank 1 is 100% untouched. Guarantees that any analogue or false positive preserves 0.500 MRR on authentic structure.
def _rank2_hedge(work='/kaggle/working'):
    import os, time, glob, shutil, json
    import pandas as pd
    from rdkit import Chem, RDLogger
    RDLogger.DisableLog('rdApp.*')

    t0 = time.time()
    sp = os.path.join(work, 'submission.csv')
    if not os.path.exists(sp):
        print('[rank2] submission.csv not found; skipped', flush=True)
        return

    orig_candidates = [
        os.path.join(work, 'submission_pre_n1c.csv'),
        os.path.join(work, 'submission_before_mass_lead.csv'),
        os.path.join(work, 'variants', 'submission_CUSTOM.csv')
    ]
    orig_path = None
    for p in orig_candidates:
        if os.path.exists(p):
            orig_path = p
            break

    if not orig_path:
        print('[rank2] No baseline consensus file found; skipped', flush=True)
        return

    shutil.copy(sp, os.path.join(work, 'submission_pre_rank2.csv'))
    sub = pd.read_csv(sp, dtype=str, keep_default_na=False)
    orig = pd.read_csv(orig_path, dtype=str, keep_default_na=False)

    L = {m: [x for x in s.split(';') if x] for m, s in zip(sub.molecule_id.astype(str), sub.smiles)}
    orig_leaders = {m: s.split(';')[0] for m, s in zip(orig.molecule_id.astype(str), orig.smiles) if s}

    kc = {}
    def k14(s):
        if s not in kc:
            try:
                m = Chem.MolFromSmiles(s)
                kc[s] = Chem.MolToInchiKey(m)[:14] if m is not None else s
            except Exception:
                kc[s] = s
        return kc[s]

    hedged_count = 0
    already_r1_or_r2 = 0
    out_smis = []

    for m in sub.molecule_id.astype(str):
        lst = L.get(m, [])
        orig_smi = orig_leaders.get(m)
        if not orig_smi or len(lst) < 2:
            out_smis.append(';'.join(lst))
            continue

        orig_k14 = k14(orig_smi)
        curr_k14s = [k14(s) for s in lst]

        # If Rank 1 already matches consensus leader InChIKey-14, keep as is
        if curr_k14s[0] == orig_k14:
            already_r1_or_r2 += 1
            out_smis.append(';'.join(lst))
            continue

        # If Rank 2 already matches consensus leader InChIKey-14, keep as is
        if len(curr_k14s) > 1 and curr_k14s[1] == orig_k14:
            already_r1_or_r2 += 1
            out_smis.append(';'.join(lst))
            continue

        # Otherwise, consensus leader was displaced to Rank 3+. Pin it to Rank 2!
        if orig_k14 in curr_k14s:
            idx = curr_k14s.index(orig_k14)
            chosen_orig = lst[idx]
            new_lst = [lst[0], chosen_orig] + [s for i, s in enumerate(lst) if i not in (0, idx)]
        else:
            new_lst = ([lst[0], orig_smi] + [s for s in lst[1:] if k14(s) != orig_k14])[:25]

        lst = new_lst
        hedged_count += 1
        out_smis.append(';'.join(lst))

    sub['smiles'] = out_smis
    assert len(sub) == len(orig), f'Row count mismatch: {len(sub)} vs {len(orig)}'
    for s in out_smis:
        parts = s.split(';')
        assert 1 <= len(parts) <= 25, f'Candidate count out of range: {len(parts)}'
        assert len(set(parts)) == len(parts), 'Duplicate SMILES detected in candidate list'

    tmp_path = os.path.join(work, 'submission.rank2.tmp.csv')
    sub.to_csv(tmp_path, index=False)
    os.replace(tmp_path, sp)

    elapsed = round(time.time() - t0, 1)
    audit = dict(molecules=len(sub), hedged=hedged_count, preserved_top2=already_r1_or_r2, elapsed_s=elapsed)
    with open(os.path.join(work, 'rank2_hedge_audit.json'), 'w') as f:
        json.dump(audit, f, indent=2)

    print(f'[rank2] SUCCESS: Hedged {hedged_count} consensus leaders to Rank 2 (preserved {already_r1_or_r2} top-2) in {elapsed}s', flush=True)

try:
    _rank2_hedge()
except Exception:
    import traceback
    traceback.print_exc()
    print('[rank2] failed; existing submission preserved.', flush=True)
