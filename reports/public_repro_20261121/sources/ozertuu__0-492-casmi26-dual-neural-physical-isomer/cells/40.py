# ===== Sovereign Stage 5: Consensus Leader Rank-2 Insurance Hedge =====
def _sovereign_rank2_hedge(work='/kaggle/working'):
    import os, time, glob, shutil, json
    import pandas as pd
    from rdkit import Chem, RDLogger
    RDLogger.DisableLog('rdApp.*')

    t0 = time.time()
    sp = os.path.join(work, 'submission.csv')
    if not os.path.exists(sp):
        print('[rank2] submission.csv not found; skipped', flush=True)
        return

    # Check for pre-network or pre-overlay baseline files
    orig_candidates = [
        os.path.join(work, 'variants', 'submission_CUSTOM.csv'),
        os.path.join(work, 'submission_control_V2.csv'),
        os.path.join(work, 'submission_pre_apex_extlib.csv')
    ]
    orig_path = None
    for p in orig_candidates:
        if os.path.exists(p):
            orig_path = p
            break

    if not orig_path:
        print('[rank2] No baseline consensus file found; keeping submission as is', flush=True)
        return

    shutil.copy(sp, os.path.join(work, 'submission_pre_hedge.csv'))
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
    new_smiles = []
    for mid in sub.molecule_id.astype(str):
        cur_list = L.get(mid, [])
        if len(cur_list) < 2:
            new_smiles.append(';'.join(cur_list))
            continue
            
        orig_top = orig_leaders.get(mid)
        if not orig_top:
            new_smiles.append(';'.join(cur_list))
            continue
            
        orig_key = k14(orig_top)
        cur_top1_key = k14(cur_list[0])
        cur_top2_key = k14(cur_list[1]) if len(cur_list) > 1 else None
        
        # If consensus leader is already protected at Rank 1 or Rank 2, keep list untouched
        if orig_key in (cur_top1_key, cur_top2_key):
            new_smiles.append(';'.join(cur_list))
            continue
            
        match_idx = None
        for idx, c in enumerate(cur_list):
            if k14(c) == orig_key:
                match_idx = idx
                break
                
        if match_idx is not None and match_idx >= 2:
            # Displaced to Rank 3+! Promote directly to Rank 2 hedge
            hedged_item = cur_list[match_idx]
            hedged_list = [cur_list[0], hedged_item] + cur_list[1:match_idx] + cur_list[match_idx+1:]
            new_smiles.append(';'.join(hedged_list))
            hedged_count += 1
        elif match_idx is None:
            hedged_list = ([cur_list[0], orig_top] + cur_list[1:])[:25]
            new_smiles.append(';'.join(hedged_list))
            hedged_count += 1
        else:
            new_smiles.append(';'.join(cur_list))

    sub['smiles'] = new_smiles
    sub.to_csv(sp, index=False)
    print(f'[rank2] Sovereign Rank-2 Insurance Hedge: protected {hedged_count} displaced leaders in {time.time() - t0:.1f}s.', flush=True)

try:
    _sovereign_rank2_hedge()
except Exception:
    import traceback; traceback.print_exc()
    print('[rank2] hedge failed; existing submission preserved.', flush=True)
