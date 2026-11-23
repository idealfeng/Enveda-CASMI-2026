# ── v15 · answer snapshots and an asset preflight ──────────────────────────────────────────────
SNAP_DIR = ROOT / 'v15_snapshots'
SNAP_DIR.mkdir(exist_ok=True)
SNAPS = []      # (tag, path) in chain order; the finishing cell refills from them and the safety net falls back to them


def snap(tag):
    """Keep a copy of the current answer file (only once the pipeline has produced a real answer)."""
    try:
        src = ROOT / 'submission.csv'
        if globals().get('PIPELINE_DONE') and src.is_file():
            dst = SNAP_DIR / f'{len(SNAPS):02d}_{tag}.csv'
            shutil.copyfile(src, dst)
            SNAPS.append((tag, dst))
            print(f'[snap] {tag} at {(time.time() - NB_T0) / 3600:.2f} h', flush=True)
    except Exception as exc:
        print('[snap] failed:', repr(exc)[:200])


def _v15_preflight():
    """Which attached assets the v14 layers will find (a missing one switches that layer off, as in v14)."""
    need = [('base: competition test.parquet', 'test.parquet', None),
            ('0.495 extlib: casmi26-extlib-gnps-full', 'ext_meta.parquet', None),
            ('0.495 FR 3-25: casmi26-fr3to25-clean', 'fr_model.pt', None)]
    wanted, found = {n for _, n, _ in need}, {}
    for dirpath, _dirs, files in os.walk(INPUT):     # one walk over every attached input
        for n in wanted.intersection(files):
            found.setdefault(n, []).append(Path(dirpath) / n)
    rows = []
    for label, name, sibling in need:
        hits = [p for p in found.get(name, []) if sibling is None or (p.parent / sibling).exists()]
        rows.append((label, 'found' if hits else 'MISSING', str(hits[0].parent)[:90] if hits else ''))
    width = max(len(r[0]) for r in rows)
    for r in rows:
        print(f'  {r[0]:<{width}}  {r[1]:<8} {r[2]}')
    missing = [r[0] for r in rows if r[1] == 'MISSING']
    if missing:
        print('PREFLIGHT: missing assets switch these layers off ->', '; '.join(missing))
    return missing


V15_MISSING = _v15_preflight()