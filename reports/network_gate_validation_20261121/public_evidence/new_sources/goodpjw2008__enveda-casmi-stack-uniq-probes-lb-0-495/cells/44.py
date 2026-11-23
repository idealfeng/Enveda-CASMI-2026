# ===== Ours: POOL-GEN, derivative candidates from fingerprint-selected pool parents (inserted below the locked top ranks) =====
# The runner (embedded below, written next to the notebook and run in its own process) proposes, for every molecule,
# structures that are one transformation away from a pool structure and are neither in the pool nor in the answer list.
# This cell inserts the best _PG_N_INS of them at rank _PG_AT. Ranks 1.._PG_AT-1 never move, the parent order is kept, the list
# is cut at 25. Lists whose pipeline library match is >= _PG_LIB_TAU are left alone. Any error, time-out or failed check keeps
# the parent file byte for byte. Commit run: a dry run on a few visible molecules, submission.csv untouched.
import csv as _pg_csv, hashlib as _pg_hashlib, json as _pg_json, os as _pg_os, signal as _pg_signal, subprocess as _pg_sp
import sys as _pg_sys, time as _pg_time, traceback as _pg_tb
from pathlib import Path as _PG_Path

_PG_ON = False  # off in this notebook; True = submission 58532841 (public 0.494)
_PG_AT = 3               # first rank a generated structure may take
_PG_N_INS = 1            # structures inserted per molecule
_PG_STRONG_ROUTES = 0    # > 0: one structure reached from at least this many parents may take rank _PG_STRONG_AT
_PG_STRONG_AT = 2
_PG_LIB_TAU = 0.90
_PG_BUDGET_S = 2700.0    # whole step in the scoring run
_PG_FAST_BUDGET_S = 900.0
_PG_SESSION_S = 8.6 * 3600
_PG_WORKERS = 4
_PG_VERSION = '1.0.0'
_PG_RUNNER = '"""POOL-GEN runner: derivative candidates from fingerprint-selected pool parents (class-3 candidate generator).\n\nFor every test molecule (neutral mass M, FPNet logits z = the PubChem channel\'s own molecule_logits):\n  1. parents  : for each one-step transformation t of casmi.derive (mass change d_t), the pool structures at M - d_t\n                (+-tolerance) are scored with f.z; the best K_PER_T of each mass window become parents.\n  2. products : every applicable site of every matching transformation is applied (casmi.derive.apply_transform).\n  3. pass 1   : products are de-duplicated by canonical SMILES, mass-checked and scored on the ECFP4 block of f.z;\n                the best N_PASS2 (plus every product reached by 2+ different parents) go on.\n  4. pass 2   : standardised SMILES, metric score key, full fingerprint, full f.z.\n  5. ranking  : score = z(f.z over the molecule\'s products) + W_ROUTES * ln(number of different parents that give it).\n                Pool structures (the pipeline ranks them itself) and the structures already in the molecule\'s answer list are\n                dropped; the best N_OUT are written.\nModels, fingerprints, pool, transformation rules and the logits code are the public pipeline\'s (Ahmed Berat Ozer\'s casmi\npackage and FPNet A/B, Dmitrii Gluzdov\'s fold-safe FPNet, the PubChem channel\'s probe_core2.molecule_logits).\n\nusage: python poolgen_runner.py <casmi_code_dir> <fpnet_models_dir> <fold0.pt> <pool_dir> <test.parquet> <submission.csv>\n                                <out.json> <n_workers> <deadline_epoch or 0> [max_molecules] [exclude.json]\n"""\nimport json\nimport os\nimport sys\nimport time\n\nimport numpy as np\n\nK_PER_T = 2          # parents kept per transformation mass window\nMAX_SITES = 40       # products per (parent, transformation)\nN_PASS2 = 60         # products that get the full fingerprint\nN_OUT = 20           # products written per molecule\nW_ROUTES = 0.6\nGEN_TOL_DA = 0.004   # as Engine 1\'s generate step\nPPM = 10.0\nMOL_SECONDS = 40.0   # per-molecule time cap for the fingerprint pass\n_W = {}\n\n\n# The PubChem channel\'s own logits code (probe_core2.molecule_logits of the public pipeline), copied unchanged so that this\n# runner also works in a commit run, where the pipeline has not written probe_core2.py.\ndef molecule_logits(bank, spectra):\n    """spectra: list of dict(mz, it, mode, adduct, prec, ce, ce_n). Returns z_avg (nbits,) float32 or None."""\n    from casmi import chem, fpnet\n    from casmi.spectra import merge_spectra\n    items_s = []\n    for s in spectra:\n        pm, pi = fpnet.prep_peaks(s[\'mz\'], s[\'it\'], s[\'prec\'])\n        ce_ok = s[\'ce\'] is not None and not np.isnan(s[\'ce\'])\n        items_s.append(dict(mz=pm, it=pi, prec=float(s[\'prec\']), adduct_ix=chem.adduct_index(s[\'adduct\']),\n                            ce=float(s[\'ce\']) if ce_ok else 0.0, ce_known=1.0 if ce_ok else 0.0,\n                            n_merged=min(int(s.get(\'ce_n\', 1)), 8), mode=float(s[\'mode\'])))\n    items_m = []\n    for md in (1, -1):\n        grp = [s for s in spectra if s[\'mode\'] == md]\n        if not grp:\n            continue\n        mm, ii = merge_spectra([(s[\'mz\'], s[\'it\']) for s in grp])\n        prec = float(np.median([s[\'prec\'] for s in grp]))\n        pm, pi = fpnet.prep_peaks(mm, ii, prec)\n        ces = [s[\'ce\'] for s in grp if s[\'ce\'] is not None and not np.isnan(s[\'ce\'])]\n        adducts = [s[\'adduct\'] for s in grp]\n        ad = max(adducts, key=adducts.count)          # deterministic tie-break (first occurrence)\n        items_m.append(dict(mz=pm, it=pi, prec=prec, adduct_ix=chem.adduct_index(ad),\n                            ce=float(np.mean(ces)) if ces else 0.0, ce_known=1.0 if ces else 0.0,\n                            n_merged=min(sum(max(1, int(s.get(\'ce_n\', 1))) for s in grp), 8), mode=float(md)))\n    if not items_s:\n        return None\n    zs, _ = bank.logits_el(items_s)\n    zm, _ = bank.logits_el(items_m)\n    # 1.5 * mean(A, B, fold0) = mean(A, B) + 0.5 * fold0.\n    # Positive scaling preserves shortlist/order/z-scores while retaining the A+B coefficient in raw-margin gates.\n    return (1.5 * 0.5 * (zs.mean(0) + zm.mean(0))).astype(np.float32)\n\n\ndef init_worker(pool_dir, code_dir):\n    if code_dir and code_dir not in sys.path:\n        sys.path.insert(0, code_dir)\n    import pandas as pd\n    from casmi import chem, derive\n    meta = pd.read_parquet(os.path.join(pool_dir, \'pool_meta.parquet\'), columns=[\'key\', \'smiles\', \'mass\'])\n    mass = meta[\'mass\'].to_numpy(dtype=np.float64)\n    assert np.all(np.diff(mass) >= 0), \'pool not mass-sorted\'\n    bits = np.load(os.path.join(pool_dir, \'fp_bits.npy\'))\n    r = chem._rdkit()\n    names = list(derive._TRANSFORMS)\n    tmass = {n: derive._delta_mass(derive._TRANSFORMS[n][1]) for n in names}\n    groups = {}\n    for n in names:\n        groups.setdefault(round(tmass[n], 5), []).append(n)\n    _W.update(chem=chem, derive=derive, Chem=r[\'Chem\'], mass=mass, key=meta[\'key\'].to_numpy(), smiles=meta[\'smiles\'].to_numpy(),\n              fp=np.load(os.path.join(pool_dir, \'pool_fp.npy\'), mmap_mode=\'r\'), bits=bits, nbits=len(bits),\n              sel_e=np.where(bits < 4096)[0], raw_e=bits[np.where(bits < 4096)[0]],\n              ecfp4=r[\'gen\'].GetMorganGenerator(radius=2, fpSize=4096), groups=sorted(groups.items()))\n\n\ndef generate_one(task):\n    """task = (molecule_id, target mass, z, list smiles, excluded pool key or None)\n    -> (molecule_id, [[smiles, key, fz, score, routes, transformation, parent key], ...], diagnostics)"""\n    mid, target, z, listed, exclude = task\n    t0 = time.time()\n    chem, derive, Chem = _W[\'chem\'], _W[\'derive\'], _W[\'Chem\']\n    mass, pkey, psmi, nbits, bits = _W[\'mass\'], _W[\'key\'], _W[\'smiles\'], _W[\'nbits\'], _W[\'bits\']\n    z = np.asarray(z, dtype=np.float64)\n    tol = max(GEN_TOL_DA, target * PPM * 1e-6)\n    diag = dict(n_windows=0, n_parents=0, n_raw=0, n_pass1=0, n_pass2=0, n_pool=0, n_listed=0, n_out=0)\n    a, b = np.searchsorted(mass, target - tol, \'left\'), np.searchsorted(mass, target + tol, \'right\')\n    in_pool = set(pkey[a:b].tolist())\n    if exclude:\n        in_pool.discard(exclude)\n    raw = {}                                            # canonical SMILES -> [mol, set of parent keys, first transformation, first parent]\n    for delta, names in _W[\'groups\']:\n        lo, hi = np.searchsorted(mass, target - delta - tol, \'left\'), np.searchsorted(mass, target - delta + tol, \'right\')\n        if hi <= lo:\n            continue\n        rows = np.arange(lo, hi)\n        if exclude:\n            rows = rows[pkey[rows] != exclude]\n            if len(rows) == 0:\n                continue\n        diag[\'n_windows\'] += 1\n        if time.time() - t0 > MOL_SECONDS * 0.5:\n            diag[\'time_cap\'] = 1\n            break\n        score = np.unpackbits(np.asarray(_W[\'fp\'][rows[0]:rows[-1] + 1]), axis=1)[rows - rows[0], :nbits].astype(np.float64) @ z\n        for j in np.argsort(-score, kind=\'stable\')[:K_PER_T]:\n            row = int(rows[j])\n            mol = Chem.MolFromSmiles(str(psmi[row]))\n            if mol is None:\n                continue\n            diag[\'n_parents\'] += 1\n            for name in names:\n                for product in derive.apply_transform(mol, name, max_products=MAX_SITES):\n                    try:\n                        smi = Chem.MolToSmiles(product)\n                    except Exception:\n                        continue\n                    hit = raw.get(smi)\n                    if hit is None:\n                        raw[smi] = [product, {pkey[row]}, name, pkey[row]]\n                    else:\n                        hit[1].add(pkey[row])\n    diag[\'n_raw\'] = len(raw)\n    if not raw:\n        diag[\'secs\'] = round(time.time() - t0, 2)\n        return mid, [], diag\n    # pass 1: exact-mass check and partial f.z on the ECFP4 block\n    from rdkit.Chem.Descriptors import ExactMolWt\n    z_e = z[_W[\'sel_e\']]\n    first = []\n    for smi, (product, parents, name, parent) in raw.items():\n        try:\n            if abs(ExactMolWt(product) - target) > tol:\n                continue\n            partial = float(_W[\'ecfp4\'].GetFingerprintAsNumPy(product)[_W[\'raw_e\']].astype(np.float64) @ z_e)\n        except Exception:\n            continue\n        first.append((partial, smi, len(parents), name, parent))\n    diag[\'n_pass1\'] = len(first)\n    first.sort(key=lambda t: (-t[0], t[1]))\n    keep = first[:N_PASS2] + [t for t in first[N_PASS2:] if t[2] >= 2]\n    # pass 2: full fingerprint and full f.z (cheap identity = standardised SMILES)\n    done = {}\n    for partial, smi, routes, name, parent in keep:\n        if time.time() - t0 > MOL_SECONDS:\n            diag[\'time_cap\'] = 1\n            break\n        std = chem.standardize_smiles(smi)\n        if std is None:\n            continue\n        if std in done:\n            done[std][2] = max(done[std][2], routes)\n            continue\n        props = chem.mol_props(std)\n        if props is None or abs(props[1] - target) > tol:\n            continue\n        fp = chem.raw_fingerprint(std)\n        if fp is None:\n            continue\n        done[std] = [std, float(fp[bits].astype(np.float64) @ z), routes, name, parent]\n    diag[\'n_pass2\'] = len(done)\n    if not done:\n        diag[\'secs\'] = round(time.time() - t0, 2)\n        return mid, [], diag\n    values = np.array([v[1] for v in done.values()])\n    mu, sd = float(values.mean()), float(values.std()) if len(values) > 1 else 1.0\n    sd = sd if sd > 1e-9 else 1.0\n    ranked = sorted(([std, fz, (fz - mu) / sd + W_ROUTES * float(np.log(routes)), int(routes), name, str(parent)]\n                     for std, fz, routes, name, parent in done.values()), key=lambda t: (-t[2], t[0]))\n    # walk down the order: the metric key (tautomer-canonical, slow) only for the structures that can still be written\n    listed_keys = None\n    seen, out = set(), []\n    for std, fz, score, routes, name, parent in ranked:\n        if len(out) >= N_OUT or time.time() - t0 > MOL_SECONDS * 1.5:\n            break\n        key = chem.score_key(std)\n        if key is None or key in seen:\n            continue\n        seen.add(key)\n        if key in in_pool:\n            diag[\'n_pool\'] += 1\n            continue\n        if listed_keys is None:\n            listed_keys = set()\n            for x in listed:\n                try:\n                    k = chem.score_key(x)\n                except Exception:\n                    k = None\n                if k:\n                    listed_keys.add(k)\n        if key in listed_keys:\n            diag[\'n_listed\'] += 1\n            continue\n        out.append([std, key, fz, score, routes, name, parent])\n    diag.update(n_out=len(out), secs=round(time.time() - t0, 2))\n    return mid, out, diag\n\n\ndef main():\n    code_dir, models_dir, fold0, pool_dir, test_path, sub_path, out_path, n_workers, deadline = sys.argv[1:10]\n    max_mols = int(sys.argv[10]) if len(sys.argv) > 10 else 0\n    exclude = json.load(open(sys.argv[11])) if len(sys.argv) > 11 else {}\n    n_workers, deadline = int(n_workers), float(deadline)\n    sys.path.insert(0, code_dir)\n    import glob\n    import pandas as pd\n    import torch\n    from casmi import chem, fpnet\n    t0 = time.time()\n    models = sorted(glob.glob(os.path.join(models_dir, \'fpnet_*.pt\'))) if models_dir not in (\'\', \'-\') else []\n    paths = models + ([fold0] if fold0 not in (\'\', \'-\') else [])\n    assert paths, \'no FPNet checkpoint\'\n    dev = \'cuda\' if torch.cuda.is_available() else \'cpu\'\n    bank = fpnet.ModelBank(paths, device=dev)\n    bits = np.load(os.path.join(pool_dir, \'fp_bits.npy\'))\n    assert bank.nbits == len(bits), (bank.nbits, len(bits))\n    te = pd.read_parquet(test_path)\n    te[\'nm\'] = chem.neutral_mass(te.precursor_mz.values.astype(np.float64), te.adduct.values)\n    sub = pd.read_csv(sub_path, dtype=str, keep_default_na=False)\n    lists = {m: s.split(\';\') for m, s in zip(sub.molecule_id, sub.smiles)}\n    tasks = []\n    groups = [(m, g) for m, g in te.groupby(\'molecule_id\', sort=False) if m in lists]\n    if max_mols:\n        groups = groups[:max_mols]\n    for mid, g in groups:\n        nms = g.nm.values[np.isfinite(g.nm.values)]\n        if not len(nms):\n            continue\n        spectra = []\n        for r in g.itertuples():\n            ce = r.collision_energy_ev\n            ce_arr = np.atleast_1d(np.asarray(ce, dtype=float)) if ce is not None else np.zeros(0)\n            spectra.append(dict(mz=np.asarray(r.ms2_mzs, np.float64), it=np.asarray(r.ms2_normalized_intensities, np.float64),\n                                mode=1 if r.ionization_mode == \'positive\' else -1, adduct=r.adduct, prec=float(r.precursor_mz),\n                                ce=float(ce_arr.mean()) if len(ce_arr) else np.nan, ce_n=int(len(ce_arr)) if len(ce_arr) else 1))\n        try:\n            z = molecule_logits(bank, spectra[:16])\n        except Exception as e:\n            print(\'ERROR logits\', mid, repr(e)[:200], flush=True)\n            z = None\n        if z is None:\n            continue\n        tasks.append((mid, float(np.median(nms)), z, lists[mid], exclude.get(mid)))   # a positive scale of z changes no order and no z-score\n    del bank\n    if dev == \'cuda\':\n        torch.cuda.empty_cache()\n    print(f\'POOLGEN logits for {len(tasks)} molecules {time.time() - t0:.0f}s device {dev} models {len(paths)}\', flush=True)\n    res, diags = {}, {}\n    import multiprocessing as mp\n    ctx = mp.get_context(\'fork\')\n    with ctx.Pool(n_workers, initializer=init_worker, initargs=(pool_dir, code_dir)) as pool:\n        for k, (mid, out, diag) in enumerate(pool.imap_unordered(generate_one, tasks, chunksize=1)):\n            res[mid] = out\n            diags[mid] = diag\n            if (k + 1) % 50 == 0 or k + 1 == len(tasks):\n                print(f\'  poolgen {k + 1}/{len(tasks)} {time.time() - t0:.0f}s\', flush=True)\n            if deadline and time.time() > deadline:\n                print(f\'POOLGEN deadline: stopping after {k + 1} of {len(tasks)} molecules\', flush=True)\n                pool.terminate()\n                break\n    tmp = out_path + \'.tmp\'\n    json.dump(dict(products=res, diag=diags, molecules=len(tasks), finished=len(res), seconds=round(time.time() - t0, 1),\n                   cfg=dict(K_PER_T=K_PER_T, MAX_SITES=MAX_SITES, N_PASS2=N_PASS2, N_OUT=N_OUT, W_ROUTES=W_ROUTES, models=len(paths))),\n              open(tmp, \'w\'))\n    os.replace(tmp, out_path)\n    print(\'POOLGEN done\', len(res), f\'{time.time() - t0:.0f}s\', flush=True)\n\n\nif __name__ == \'__main__\':\n    main()\n'
_PG_RUNNER_SHA256 = 'd280ff68319711e214555c6aff35b6e8c287b7b8494f15ccba09b5e4b3df9c9c'


def _pg_find(pattern):
    import glob
    hits = sorted(glob.glob(f'/kaggle/input/**/{pattern}', recursive=True), key=len)
    if not hits:
        raise FileNotFoundError(pattern)
    return hits[0]


def _pg_paths():
    """The public pipeline's own locations (same rules as its setup cell)."""
    code = _pg_os.path.dirname(_pg_os.path.dirname(_pg_find('casmi26-v3-models/**/casmi/engine.py')))
    models = _pg_os.path.dirname(_pg_find('casmi26-v3-models/**/ranker_0.pkl'))
    pool = _pg_os.path.dirname(_pg_find('pool_meta.parquet'))
    fold0 = _pg_find('fpnet_fold0.pt')
    for f in ('pool_fp.npy', 'fp_bits.npy'):
        assert _pg_os.path.isfile(_pg_os.path.join(pool, f)), f
    assert _pg_os.path.isfile(_pg_os.path.join(code, 'casmi', 'derive.py')), 'derive.py'
    return code, models, fold0, pool


def _pg_read(path):
    with open(path, newline='', encoding='utf-8') as f:
        rows = list(_pg_csv.DictReader(f))
    assert rows and all(list(r) == ['molecule_id', 'smiles'] and r['smiles'] for r in rows), 'poolgen: malformed submission'
    ids = [r['molecule_id'] for r in rows]
    assert len(ids) == len(set(ids)), 'poolgen: duplicate molecule_id'
    return ids, {r['molecule_id']: r['smiles'] for r in rows}


def _pg_merge(raw, products, at=_PG_AT, n_ins=_PG_N_INS, strong_routes=_PG_STRONG_ROUTES, strong_at=_PG_STRONG_AT, cap=25):
    """One molecule: parent list string + runner rows [smiles, key, fz, score, routes, ...] (best first) -> (new string, n inserted)."""
    toks = raw.split(';')
    have = set(toks)
    picks = []
    for row in products:
        if row[0] not in have and row[0] not in picks:
            picks.append(row[0])
        if len(picks) >= n_ins:
            break
    if not picks:
        return raw, 0
    strong = []
    if strong_routes > 0:
        strong = [row[0] for row in products if int(row[4]) >= strong_routes and row[0] not in have][:1]
    out = list(toks)
    if strong:
        pos = min(strong_at - 1, len(out))
        out.insert(pos, strong[0])
        picks = [p for p in picks if p != strong[0]]
        lead = strong_at
    else:
        lead = 0
    pos = min(max(at - 1, lead), len(out))
    out[pos:pos] = picks
    out = out[:cap]
    n = sum(1 for t in out if t not in have)
    return (';'.join(out), n) if n else (raw, 0)


def _pg_check(old, new, allowed, locked, cap=25):
    og, ng = old.split(';'), new.split(';')
    assert ng[:locked] == og[:locked], 'poolgen: a locked rank changed'
    assert 0 < len(ng) <= cap and all(t.strip() for t in ng) and len(set(ng)) == len(ng), 'poolgen: list length, empty or repeated guess'
    rest = [t for t in ng if t in set(og)]
    assert rest == og[:len(rest)], 'poolgen: parent guesses reordered'
    assert all(t in allowed for t in ng if t not in set(og)), 'poolgen: an inserted guess is not a runner product'


def _pg_selftest():
    raw = 'A;B;C;D'
    prods = [['X', 'kx', 1.0, 2.0, 1], ['B', 'kb', 1.0, 1.5, 1], ['Y', 'ky', 1.0, 1.0, 4], ['Z', 'kz', 1.0, 0.5, 1], ['W', 'kw', 1.0, 0.1, 1]]
    new, n = _pg_merge(raw, prods, at=3, n_ins=3, strong_routes=0)
    assert (new, n) == ('A;B;X;Y;Z;C;D', 3), (new, n)
    _pg_check(raw, new, {'X', 'Y', 'Z', 'W'}, 2)
    new, n = _pg_merge(raw, prods, at=4, n_ins=2, strong_routes=3, strong_at=2)
    assert (new, n) == ('A;Y;B;X;C;D', 2), (new, n)
    _pg_check(raw, new, {'X', 'Y', 'Z', 'W'}, 1)
    assert _pg_merge('A', prods, at=3, n_ins=2, strong_routes=0) == ('A;X;B', 2)
    full = ';'.join('M%d' % i for i in range(25))
    new, n = _pg_merge(full, prods, at=3, n_ins=3, strong_routes=0)
    assert len(new.split(';')) == 25 and new.split(';')[2:5] == ['X', 'B', 'Y'] and n == 3
    assert _pg_merge(raw, [], at=3) == (raw, 0)
    for bad in ('B;A;X;C;D', 'A;B;X;D;C', 'A;B;Q;C;D'):
        try:
            _pg_check(raw, bad, {'X'}, 2)
        except AssertionError:
            continue
        raise AssertionError('poolgen selftest: a broken merge passed the check')
    return 'passed'


def _pg_run(root, test_path, sub_path, out_path, deadline_epoch, max_mols=0):
    root = _PG_Path(root)
    code = root / 'poolgen_runner.py'
    code.write_text(_PG_RUNNER, encoding='utf-8')
    assert _pg_hashlib.sha256(code.read_bytes()).hexdigest() == _PG_RUNNER_SHA256, 'poolgen: runner source differs'
    code_dir, models, fold0, pool = _pg_paths()
    log = root / 'poolgen_runner.log'
    if _PG_Path(out_path).exists():
        _pg_os.remove(out_path)
    env = {**_pg_os.environ, 'PYTHONHASHSEED': '0', 'PYTHONUNBUFFERED': '1'}
    left = deadline_epoch - _pg_time.time()
    if left < 120:
        raise TimeoutError('poolgen: no time left for the runner')
    with open(log, 'w') as fh:
        proc = _pg_sp.Popen([_pg_sys.executable, '-B', str(code), code_dir, models, fold0, pool, str(test_path), str(sub_path),
                             str(out_path), str(_PG_WORKERS), str(deadline_epoch - 60), str(int(max_mols))],
                            cwd=str(root), env=env, stdout=fh, stderr=_pg_sp.STDOUT, start_new_session=True)
        try:
            rc = proc.wait(timeout=left)
        except _pg_sp.TimeoutExpired:
            try:
                _pg_os.killpg(proc.pid, _pg_signal.SIGKILL)
            finally:
                proc.wait()
            raise TimeoutError('poolgen: runner passed its deadline (process group killed)')
    tail = log.read_text(errors='replace')[-1500:]
    if rc != 0 or not _PG_Path(out_path).exists():
        raise RuntimeError(f'poolgen: runner exit code {rc}: {tail[-600:]}')
    return _pg_json.loads(_PG_Path(out_path).read_text()), tail


_pg_audit = dict(item='POOL-GEN', cell_version=_PG_VERSION, status='not started', at=_PG_AT, n_ins=_PG_N_INS,
                 strong_routes=_PG_STRONG_ROUTES, lib_tau=_PG_LIB_TAU, budget_s=_PG_BUDGET_S)
_pg_t0 = _pg_time.monotonic()
_pg_root = _PG_Path(globals().get('ROOT', '/kaggle/working'))
_pg_sub = _pg_root / 'submission.csv'
globals().pop('_pg_parent_bytes', None)
try:
    _pg_audit['selftest'] = _pg_selftest()
    _pg_left = _PG_SESSION_S - (_pg_time.time() - NB_T0) if isinstance(globals().get('NB_T0'), (int, float)) else None
    _pg_test = COMP / 'test.parquet'
    if not _PG_ON:
        _pg_audit['status'] = 'disabled'
    elif globals().get('PIPELINE_DONE'):
        _pg_parent_bytes = _pg_sub.read_bytes()
        _pg_ids, _pg_raw = _pg_read(_pg_sub)
        _pg_allow = _PG_BUDGET_S if _pg_left is None else min(_PG_BUDGET_S, _pg_left)
        _pg_audit['seconds_allowed'] = round(_pg_allow, 1)
        if _pg_allow < 420:
            raise TimeoutError('poolgen: session-time guard')
        _pg_deadline = _pg_time.time() + _pg_allow - 180
        _pg_res, _pg_tail = _pg_run(_pg_root, _pg_test, _pg_sub, _pg_root / 'poolgen_products.json', _pg_deadline)
        _pg_prod = _pg_res['products']
        _pg_lib = {}
        try:
            import pandas as _pg_pd
            _pg_ev = _pg_pd.read_parquet(_pg_root / 'frozen_candidate_evidence.parquet', columns=['molecule_id', 'library_max'])
            _pg_lib = {str(m): float(v) for m, v in _pg_ev.groupby('molecule_id', sort=False).library_max.first().items()}
        except Exception as _pg_e:
            _pg_audit['library_gate'] = 'unavailable: ' + repr(_pg_e)[:120]
        _pg_new, _pg_n = {}, dict(molecules=len(_pg_ids), with_products=0, skipped_library=0, changed=0, inserted=0, strong=0)
        _pg_locked = (_PG_STRONG_AT if _PG_STRONG_ROUTES > 0 else _PG_AT) - 1
        for _m in _pg_ids:
            _rows = _pg_prod.get(_m) or []
            _x = _pg_raw[_m]
            if _rows:
                _pg_n['with_products'] += 1
                if _pg_lib.get(_m, 0.0) >= _PG_LIB_TAU:
                    _pg_n['skipped_library'] += 1
                else:
                    _x, _k = _pg_merge(_pg_raw[_m], _rows)
                    if _k:
                        _pg_check(_pg_raw[_m], _x, {r[0] for r in _rows}, _pg_locked)
                        _pg_n['changed'] += 1
                        _pg_n['inserted'] += _k
            _pg_new[_m] = _x
        _pg_audit.update(counts=_pg_n, runner=dict(molecules=_pg_res.get('molecules'), finished=_pg_res.get('finished'),
                                                   seconds=_pg_res.get('seconds'), cfg=_pg_res.get('cfg')))
        if _pg_n['changed']:
            _pg_tmp = str(_pg_sub) + '.pg'
            with open(_pg_tmp, 'w', newline='', encoding='utf-8') as _f:
                _w = _pg_csv.writer(_f, lineterminator='\n')
                _w.writerow(['molecule_id', 'smiles'])
                for _m in _pg_ids:
                    _w.writerow([_m, _pg_new[_m]])
            _ids2, _back = _pg_read(_pg_tmp)
            assert _ids2 == _pg_ids and _back == _pg_new, 'poolgen: written file differs'
            if _pg_sub.read_bytes() != _pg_parent_bytes:
                raise RuntimeError('poolgen: submission changed concurrently')
            (_pg_root / 'submission_pre_poolgen.csv').write_bytes(_pg_parent_bytes)
            _pg_os.replace(_pg_tmp, _pg_sub)
        _pg_audit['status'] = 'applied' if _pg_n['changed'] else 'applied: nothing to insert, file untouched'
    elif not globals().get('IS_RERUN'):
        _pg_before = _pg_sub.read_bytes()
        _pg_allow = _PG_FAST_BUDGET_S if _pg_left is None else min(_PG_FAST_BUDGET_S, _pg_left)
        _pg_res, _pg_tail = _pg_run(_pg_root, _pg_test, _pg_sub, _pg_root / 'poolgen_products.json', _pg_time.time() + _pg_allow, max_mols=8)
        _pg_ids, _pg_raw = _pg_read(_pg_sub)
        _pg_dry = [_pg_merge(_pg_raw[_m], _r)[1] for _m, _r in _pg_res['products'].items() if _m in _pg_raw]
        assert _pg_sub.read_bytes() == _pg_before, 'poolgen: commit run changed submission.csv'
        _pg_audit.update(status='commit run: dry run only, submission.csv unchanged',
                         runner=dict(molecules=_pg_res.get('molecules'), finished=_pg_res.get('finished'), seconds=_pg_res.get('seconds'),
                                     cfg=_pg_res.get('cfg')), dry_inserted=_pg_dry,
                         products_per_molecule=[len(v) for v in _pg_res['products'].values()],
                         seconds_per_molecule=[d.get('secs') for d in _pg_res.get('diag', {}).values()])
    else:
        _pg_audit['status'] = 'parent file kept: no pipeline answer in a scoring run'
except Exception as _pg_exc:
    _pg_tb.print_exc()
    _pg_audit.update(status='parent file kept after an error', exception=repr(_pg_exc)[:500])
    try:
        if '_pg_parent_bytes' in globals() and _pg_sub.read_bytes() != _pg_parent_bytes:
            _pg_sub.write_bytes(_pg_parent_bytes)
            _pg_audit['restored_parent_bytes'] = True
        if _pg_os.path.exists(str(_pg_sub) + '.pg'):
            _pg_os.remove(str(_pg_sub) + '.pg')
    except Exception as _pg_exc2:
        _pg_audit['restore_error'] = repr(_pg_exc2)[:300]
    print('POOLGEN FAILED', repr(_pg_exc)[:300], flush=True)
_pg_audit['total_s'] = round(_pg_time.monotonic() - _pg_t0, 1)
try:
    (_pg_root / 'poolgen_audit.json').write_text(_pg_json.dumps(_pg_audit, indent=1, default=str), encoding='utf-8')
except Exception:
    pass
print('[poolgen]', _pg_json.dumps(_pg_audit, default=str)[:1800], flush=True)
