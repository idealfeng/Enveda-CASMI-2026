"""Experimental byte-equivalent Engine2 pool construction with disk-backed FP.

No automatic production installation. Source unions, duplicate semantics and
the original stable mass-sort expression are retained. Only storage and the
fingerprinting execution schedule change; no reference or structure is removed.
"""
from pathlib import Path
from datetime import datetime, timezone
import argparse
import ast
import gc
import hashlib
import inspect
import json
import mmap
import os
import pickle
import time
import traceback
import types

ROOT = Path(__file__).resolve().parents[1]
ENGINE_SHA256 = 'e461349b37f5097fa2c2e52cedc0716e6fa26567513bab0bb3841cc37e1d5b4f'
BUILD_POOL_SHA256 = '24fab97fdfd5e6c683c379a9bed750f4d5d52fc88755b2347e35642d0df558e1'
FP_AND_MASS_SHA256 = '1f15cfa4a092835371fb3f3107381dfee1ce30087a23accea0b323b74d7d1294'
FP_INIT_SHA256 = '92f1818b9eec327f241e6bd841da07de51657a3ad5d3a1c96e53b29c59a5cb31'


def now(): return datetime.now(timezone.utc).isoformat()
def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def save(path, value):
    Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False, default=str) + '\n', encoding='utf-8')


def function_pin(fn):
    text = inspect.getsource(fn)
    tree = ast.parse(text)
    return hashlib.sha256(ast.get_source_segment(text, tree.body[0]).encode()).hexdigest()


def memory_snapshot():
    result = {}
    path = Path('/proc/self/status')
    if path.is_file():
        result = {k: v.strip() for line in path.read_text().splitlines()
                  for k, v in [line.split(':', 1)]
                  if k in ('VmRSS', 'VmHWM', 'VmSwap', 'Threads')}
    return result


def drop_mapped_pages(array, flush=False):
    """Linux clean file-backed pages can be discarded without changing bytes."""
    if flush and hasattr(array, 'flush'): array.flush()
    mapping = getattr(array, '_mmap', None)
    if mapping is not None and hasattr(mapping, 'madvise') and hasattr(mmap, 'MADV_DONTNEED'):
        mapping.madvise(mmap.MADV_DONTNEED)


def check_engine(engine):
    if sha(engine.__file__) != ENGINE_SHA256:
        raise ValueError('Expected the pinned original Engine2 file')
    for name, expected in (('build_pool', BUILD_POOL_SHA256), ('fp_and_mass', FP_AND_MASS_SHA256),
                           ('_fp_init', FP_INIT_SHA256)):
        if function_pin(getattr(engine, name)) != expected:
            raise ValueError('Expected original Engine2 function before other resource wrapping: ' + name)


def build_pool_mmap(engine, library, workers, work_root, block_rows=4096, hash_inputs=True):
    """Use original fp_and_mass sequentially; FP payload memory is block bounded.

    The caller must install on the pinned module before e2_resources.install.
    Source packed FP must use its production uint8 format; unsupported formats
    fail closed rather than silently applying new casting semantics.
    """
    import numpy as np
    import pandas as pd
    if isinstance(block_rows, bool) or not isinstance(block_rows, int) or block_rows < 1:
        raise ValueError('Positive integer block_rows required')
    destination = Path(work_root).resolve() / 'e2_pool_mmap'
    if not destination.is_relative_to(ROOT): raise ValueError('Pool files must remain in D workspace')
    destination.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    record = dict(status='running', started_at_utc=now(), requested_workers=int(workers), used_workers=0,
                  fingerprint_schedule='single-process original kernel in original training-row order',
                  block_rows=block_rows, helper_sha256=sha(__file__), original_engine_sha256=sha(engine.__file__),
                  original_fp_and_mass_sha256=function_pin(engine.fp_and_mass),
                  all_sources_retained=True, source_reference_limit_changed=False,
                  candidate_or_ranking_parameters_changed=False, live_library_unchanged=True,
                  full_scale_equivalence_verified=False, memory_before=memory_snapshot())
    receipt = destination / 'verification.json'
    save(destination / 'progress.json', record)
    sources = []

    def source(path):
        path = Path(path)
        info = dict(path=str(path), bytes=path.stat().st_size)
        if hash_inputs: info['sha256'] = sha(path)
        sources.append(info)
        return path

    def load_segment(folder, prefix, selected=None, metadata=None):
        if metadata is None:
            with source(folder / (prefix + '_meta.pkl')).open('rb') as stream:
                metadata = pickle.load(stream)
        keys = np.asarray(metadata['keys'], dtype=object)
        smiles = np.asarray(metadata['smiles'], dtype=object)
        fp = np.load(source(folder / (prefix + '_fp.npy')), mmap_mode='r')
        mass = np.load(source(folder / (prefix + '_mass.npy')), mmap_mode='r')
        if fp.ndim != 2 or fp.dtype != np.dtype('uint8'):
            raise ValueError('Expected production uint8 packed fingerprints: ' + prefix)
        if mass.ndim != 1 or len(fp) != len(keys) or len(mass) != len(keys) or len(smiles) != len(keys):
            raise ValueError('Source array/metadata row alignment differs: ' + prefix)
        if selected is None:
            return dict(fp=fp, mass=mass, keys=keys, smiles=smiles, rows=len(keys), selected=None)
        if selected.dtype != np.bool_ or len(selected) != len(keys):
            raise ValueError('Source selection shape differs: ' + prefix)
        indices = np.flatnonzero(selected)
        return dict(fp=fp, mass=mass, keys=keys[selected], smiles=smiles[selected],
                    rows=len(indices), selected=indices)

    def release_segments(segments):
        for segment in segments:
            drop_mapped_pages(segment['fp']); drop_mapped_pages(segment['mass'])

    try:
        # Same staged unions as original. Each optional block commits atomically.
        d = Path(os.path.dirname(engine.find('coco_fp.npy')))
        coco = load_segment(d, 'coco')
        segments = [coco]
        co_keys, co_smi = coco['keys'], coco['smiles']
        width = coco['fp'].shape[1]
        bd = Path(os.path.dirname(engine.find(os.path.join('casmi-chebi-lmsd-structures', 'bio_fp.npy'))))
        with source(bd / 'bio_meta.pkl').open('rb') as stream:
            bm = pickle.load(stream)
        bkeys = np.asarray(bm['keys'], dtype=object)
        bnew = ~pd.Series(bkeys).isin(set(co_keys)).values
        bio = load_segment(bd, 'bio', bnew, bm)
        if bio['fp'].shape[1] != width: raise ValueError('BIO packed fingerprint width differs')
        co_keys = np.concatenate([co_keys, bio['keys']])
        co_smi = np.concatenate([co_smi, bio['smiles']])
        segments.append(bio)
        engine.log(f"+ ChEBI/LIPID MAPS {int(bnew.sum()):,} new structures")
        del bm, bkeys, bnew
        try:
            pcd = Path(os.path.dirname(engine.find(os.path.join('casmi26-pubchemlite-cc0-candidate-fingerprints', 'pubchemlite_fp.npy'))))
            with source(pcd / 'pubchemlite_meta.pkl').open('rb') as stream:
                pcm = pickle.load(stream)
            pckeys = np.asarray(pcm['keys'], dtype=object)
            pcnew = ~pd.Series(pckeys).isin(set(co_keys)).values
            pc = load_segment(pcd, 'pubchemlite', pcnew, pcm)
            if pc['fp'].shape[1] != width: raise ValueError('PubChemLite packed fingerprint width differs')
            _ks = np.concatenate([co_keys, pc['keys']])
            _sm = np.concatenate([co_smi, pc['smiles']])
            n = sum(s['rows'] for s in segments) + pc['rows']
            assert n == len(_ks) == len(_sm), (n, len(_ks), len(_sm))
            co_keys, co_smi = _ks, _sm
            segments.append(pc)
            engine.log(f"+ PubChemLite CC0 {int(pcnew.sum()):,} new structures")
            record['pubchemlite'] = dict(status='included', selected_rows=int(pcnew.sum()))
            del pcm, pckeys, pcnew, _ks, _sm, pc
        except Exception as error:
            engine.log(f'PubChemLite CC0 skipped: {error!r}')
            record['pubchemlite'] = dict(status='skipped_as_original', exception=type(error).__name__, message=str(error))
            # No partially constructed optional FP block has been committed.
            for name in ('pcm', 'pckeys', 'pcnew', '_ks', '_sm', 'pc'):
                if name in locals():
                    # Explicit variables below are cleared after the optional block.
                    pass
            pcm = pckeys = pcnew = _ks = _sm = pc = None
        tr = pd.DataFrame({'ik': library['ik'], 'smi': library['smi']}).dropna().drop_duplicates('ik')
        tr = tr[~tr.ik.isin(set(co_keys))]
        engine.log(f'COCONUT {len(co_keys):,}; training structures to fingerprint {len(tr):,}')
        record.update(source_rows=[s['rows'] for s in segments], source_union_rows=len(co_keys),
                      training_rows=len(tr), packed_fp_bytes_per_row=width, source_files=sources)
        save(destination / 'progress.json', record)
        if len(tr) == 0:
            # The original np.stack([]) fails as well; do not silently return co-only.
            raise ValueError('need at least one array to stack')
        train_fp = np.lib.format.open_memmap(destination / 'training_fp.npy', mode='w+', dtype=np.uint8,
                                             shape=(len(tr), width))
        train_mass = np.lib.format.open_memmap(destination / 'training_mass.npy', mode='w+', dtype=np.float64,
                                               shape=(len(tr),))
        ok = np.zeros(len(tr), dtype=bool); valid = 0
        original_g = engine._g
        engine._g = dict(original_g)
        try:
            for i, smi in enumerate(tr.smi):
                result = engine.fp_and_mass(smi)
                if result is not None:
                    packed, mass = result
                    packed = np.asarray(packed)
                    if packed.dtype != np.uint8 or packed.shape != (width,):
                        raise ValueError('Original kernel returned an incompatible packed fingerprint')
                    train_fp[valid] = packed; train_mass[valid] = mass
                    ok[i] = True; valid += 1
                if (i + 1) % block_rows == 0:
                    drop_mapped_pages(train_fp, flush=True); drop_mapped_pages(train_mass, flush=True)
                    record.update(training_processed=i + 1, training_valid=valid, memory_latest=memory_snapshot())
                    save(destination / 'progress.json', record)
        finally:
            # Multiprocessing did not mutate the original parent's kernel state.
            engine._g = original_g
        drop_mapped_pages(train_fp, flush=True); drop_mapped_pages(train_mass, flush=True)
        if valid == 0: raise ValueError('need at least one array to stack')
        train_keys, train_smi = tr.ik.values[ok], tr.smi.values[ok]
        keys = np.concatenate([co_keys, train_keys]); smis = np.concatenate([co_smi, train_smi])
        n_source = len(co_keys); total = n_source + valid
        dtype = np.result_type(*(s['mass'].dtype for s in segments), np.float64)
        masses = np.lib.format.open_memmap(destination / 'unsorted_mass.npy', mode='w+', dtype=dtype, shape=(total,))
        offset = 0
        for segment in segments:
            for start in range(0, segment['rows'], block_rows):
                end = min(segment['rows'], start + block_rows)
                chosen = slice(start, end) if segment['selected'] is None else segment['selected'][start:end]
                masses[offset + start:offset + end] = segment['mass'][chosen]
            offset += segment['rows']
        masses[n_source:] = train_mass[:valid]
        drop_mapped_pages(masses, flush=True)
        # Intentionally preserve the original sentinel/truncation expression,
        # including its extreme finite>1e18 behavior; do not replace by filtering.
        good = np.isfinite(masses)
        order = np.argsort(np.where(good, masses, 1e18), kind='mergesort')[:good.sum()]
        save(destination / 'sort_binding.json', dict(order_sha256=hashlib.sha256(order.tobytes()).hexdigest(),
             finite_count=int(good.sum()), selected_count=len(order), stable_sort='mergesort',
             sentinel=1e18, finite_filter_replacement_used=False))
        del good
        final_fp = np.lib.format.open_memmap(destination / 'pool_fp.npy', mode='w+', dtype=np.uint8,
                                             shape=(len(order), width))
        final_mass = np.lib.format.open_memmap(destination / 'pool_mass.npy', mode='w+', dtype=dtype, shape=(len(order),))
        bounds = []; offset = 0
        for segment in segments:
            bounds.append((offset, offset + segment['rows'], segment)); offset += segment['rows']
        for start in range(0, len(order), block_rows):
            end = min(len(order), start + block_rows); take = order[start:end]
            block = np.empty((end - start, width), dtype=np.uint8)
            for low, high, segment in bounds:
                use = (take >= low) & (take < high)
                if not use.any(): continue
                local = take[use] - low
                if segment['selected'] is not None: local = segment['selected'][local]
                block[use] = segment['fp'][local]
            use = take >= n_source
            if use.any(): block[use] = train_fp[take[use] - n_source]
            final_fp[start:end] = block; final_mass[start:end] = masses[take]
            drop_mapped_pages(final_fp, flush=True); drop_mapped_pages(final_mass, flush=True)
            release_segments(segments); drop_mapped_pages(train_fp); drop_mapped_pages(masses)
        # Object metadata is small relative to packed FP and keeps original dtype.
        pool = dict(fp=final_fp, mass=final_mass, keys=keys[order], smiles=smis[order])
        pool['k2i'] = pd.Series(np.arange(len(order)), index=pool['keys'])
        pool['k2i'] = pool['k2i'][~pool['k2i'].index.duplicated()]
        engine.log(f'pool {len(order):,} structures')
        record.update(status='completed_disk_backed_pool', completed_at_utc=now(),
                      elapsed_seconds=time.monotonic() - started, training_valid=valid,
                      pool_structures=len(order), final_fp_sha256=sha(destination / 'pool_fp.npy'),
                      final_mass_sha256=sha(destination / 'pool_mass.npy'), memory_after=memory_snapshot(),
                      final_fp_storage='new D-backed writable npy memmap', source_files=sources,
                      original_parent_kernel_state_restored=engine._g is original_g,
                      numeric_kernel_changed=False, full_scale_equivalence_verified=False,
                      note='Completion of this hook is not a whole pipeline or model equivalence claim.')
        save(receipt, record)
        return pool
    except BaseException as error:
        record.update(status='failed_preserved', exception=type(error).__name__, message=str(error),
                      traceback=traceback.format_exc(), elapsed_seconds=time.monotonic() - started,
                      source_files=sources, memory_after_failure=memory_snapshot())
        save(destination / 'failure.json', record)
        raise


def install(engine, config_path, block_rows=4096, hash_inputs=True):
    """Explicit opt-in for a NEW revision before e2_resources.install."""
    check_engine(engine)
    if getattr(engine, '_e2_resources_installed', False):
        raise RuntimeError('Install disk-backed pool before e2_resources wraps build_pool')
    if getattr(engine, '_network_pool_mmap_installed', False):
        raise RuntimeError('Disk-backed pool hook already installed')
    config = json.loads(Path(config_path).read_text(encoding='utf-8'))
    original = engine.build_pool

    def build_pool(library, workers):
        if function_pin(engine.fp_and_mass) != FP_AND_MASS_SHA256:
            raise ValueError('Original fingerprint kernel changed after hook installation')
        return build_pool_mmap(engine, library, workers, config['work_root'], block_rows, hash_inputs)

    engine.build_pool = build_pool
    engine._network_pool_mmap_installed = True
    return dict(status='installed_not_executed', helper_sha256=sha(__file__),
                original_build_pool_sha256=function_pin(original),
                original_fp_and_mass_sha256=FP_AND_MASS_SHA256, block_rows=block_rows,
                parent_or_worker_fork_used=False, full_scale_equivalence_verified=False)


def self_check(engine_source, output_dir):
    """Compare original source with bounded storage using the actual RDKit kernel."""
    import sys
    from contextlib import contextmanager
    import multiprocessing
    import numpy as np
    import pandas as pd
    if sys.platform.startswith('linux'):
        sys.path.insert(0, str(ROOT / '.cache/rdkit-official-linux-2026033'))
    import rdkit
    if rdkit.__version__ != '2026.03.3':
        raise ValueError('Official RDKit 2026.03.3 is required')
    engine_source, output_dir = Path(engine_source).resolve(), Path(output_dir).resolve()
    if not output_dir.is_relative_to(ROOT):
        raise ValueError('Checks must stay in the D workspace')
    output_dir.mkdir(parents=True, exist_ok=False)
    if sha(engine_source) != ENGINE_SHA256:
        raise ValueError('Original Engine2 source bytes differ')
    text = engine_source.read_text(encoding='utf-8')
    wanted = {'_fp_init', 'fp_and_mass', 'build_pool'}
    functions = [n for n in ast.parse(text).body if isinstance(n, ast.FunctionDef) and n.name in wanted]
    engine = types.ModuleType('_pinned_e2_fixture')
    engine.__file__ = str(engine_source)
    engine.__dict__.update(np=np, pd=pd, pickle=pickle, os=os, _g={}, log=lambda v: None)
    exec(compile(ast.Module(body=functions, type_ignores=[]), str(engine_source), 'exec'), engine.__dict__)
    check_engine(engine)

    class SerialPool:
        def __init__(self, workers): pass
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def map(self, function, values, chunksize=None): return list(map(function, values))

    @contextmanager
    def serial_original():
        # Only avoids pickling dynamically extracted fixture functions on Windows.
        # The original build_pool and fingerprint statements remain unchanged.
        original = multiprocessing.Pool
        multiprocessing.Pool = SerialPool
        try: yield
        finally: multiprocessing.Pool = original

    results = {}
    for case in ('all_sources', 'missing_optional_PC', 'extreme_mass_sort'):
        base = output_dir / case
        base.mkdir()
        width = (6930 + 7) // 8
        files = {}
        np.save(base / 'fp_bits.npy', np.arange(6930, dtype=np.int64))
        files['fp_bits.npy'] = base / 'fp_bits.npy'
        inputs = [
            ('coco', ['K0', 'SHARED', 'DUP', 'DUP'], ['C', 'CC', 'CCC', 'CCCC'], [18., 20., 30., 30.]),
            ('bio', ['SHARED', 'B1', 'B1'], ['CC', 'CO', 'CN'], [20., 30., 30.]),
            ('pubchemlite', ['K0', 'B1', 'P1', 'P1'], ['C', 'CO', 'CCO', 'CCN'], [18., 30., 44., 44.]),
        ]
        rng = np.random.default_rng(20261118)
        for prefix, keys, smiles, masses in inputs:
            folder = base / prefix; folder.mkdir()
            with (folder / (prefix + '_meta.pkl')).open('wb') as stream:
                pickle.dump(dict(keys=keys, smiles=smiles), stream)
            mass = np.asarray(masses, dtype=np.float64)
            if case == 'extreme_mass_sort' and prefix == 'coco':
                mass[:] = [np.nan, np.inf, 2e18, -np.inf]
            np.save(folder / (prefix + '_mass.npy'), mass)
            np.save(folder / (prefix + '_fp.npy'), rng.integers(0, 256, size=(len(keys), width), dtype=np.uint8))
            files[prefix + '_fp.npy'] = folder / (prefix + '_fp.npy')

        def find(name):
            filename = Path(name).name
            if case == 'missing_optional_PC' and filename == 'pubchemlite_fp.npy':
                raise FileNotFoundError('Explicit optional-source fixture')
            return str(files[filename])

        engine.find = find
        library = dict(ik=np.asarray(['K0', 'T1', 'T2', 'T1', 'BAD', 'EMPTY', None], dtype=object),
                       smi=np.asarray(['C', 'CC(O)C', 'c1ccccc1', 'N', 'bad_smiles', None, 'O'], dtype=object))
        with serial_original():
            expected = engine.build_pool(library, 1)
        actual = build_pool_mmap(engine, library, 1, base, block_rows=2)
        for key in ('fp', 'mass', 'keys', 'smiles'):
            np.testing.assert_array_equal(actual[key], expected[key], err_msg=case + '/' + key)
            if actual[key].dtype != expected[key].dtype:
                raise AssertionError('Changed dtype: ' + case + '/' + key)
        pd.testing.assert_series_equal(actual['k2i'], expected['k2i'])
        if not isinstance(actual['fp'], np.memmap):
            raise AssertionError('Output fingerprint matrix is not disk backed')
        results[case] = dict(rows=len(actual['keys']), exact_packed_fp_bytes=True,
                             exact_mass_order=True, exact_duplicate_key_lookup=True,
                             original_RDKit_kernel=True, disk_backed=True)
    result = dict(status='passed_original_source_fixture_equivalence', cases=results,
                  official_rdkit=rdkit.__version__, source_engine_sha256=ENGINE_SHA256,
                  helper_sha256=sha(__file__), fixture_only=True,
                  full_scale_equivalence_verified=False, full_production_executed=False,
                  original_pool_for_fixture_executed_serially=True)
    save(output_dir / 'verification.json', result)
    print(json.dumps(result))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--self-check', action='store_true')
    parser.add_argument('--engine-source', type=Path, default=ROOT / 'runs/network_followup_20261117/canary_class2_r3/kaggle/working/eng/casmi_engine.py')
    parser.add_argument('--out', type=Path, default=ROOT / 'reports/network_followup_20261117/e2_pool_mmap_check')
    args = parser.parse_args()
    if not args.self_check:
        print(json.dumps(dict(status='not_installed_no_production_execution', helper_sha256=sha(__file__))))
        return
    return self_check(args.engine_source, args.out)


if __name__ == '__main__':
    main()
