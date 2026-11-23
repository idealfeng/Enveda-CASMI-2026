%%writefile foxnet/p5tail.py
"""P5 tail: rerun Engine 1 with "transformable first" generator parents and put its new candidates on ranks 3-25.

What the stage does
    Engine 1 of the frozen 0.465 pipeline generates derivative structures from its six best analogs (similarity at or
    above gen_min_sim). This stage reruns Engine 1 alone, in its own process, with one change: the analogs whose mass
    gap to the query has a transform combination (casmi.derive.matching_transforms, at most two steps) are moved to the
    front before the generator picks its six parents. Engine 1 rows whose key came from a parent outside the original
    six ("new" rows) are then inserted into the current answer list at their tail rank: 2 + their position among the
    Engine 1 rows whose identity is not one of the list's first two. An insertion happens only for a rank <= 25 and an
    identity (heavy-atom composition, metric InChIKey-14) that is computable and not in the list yet. Ranks 1-2 never
    move, the existing guesses keep their order and the list is cut at 25. Any failed check, time-out or error keeps the
    parent file byte for byte.
    Budget: min(5,400 s, 8.6 h minus the session time so far); below 600 s the stage does not start; the rerun is killed
    (whole process group) 900 s before the end so the merge and the write always fit, and the clock is checked again
    right before the file replace. Fast commit (no pipeline answer, not a rerun): the rerun runs on the frozen notebook's
    own 12-molecule smoke subset and a dry selection is made; submission.csv is not touched.
    Run files get unique per-run names (as in evgendvorkin's variant), so a file left by an earlier run cannot trip the
    "must not exist yet" guard.

Whose idea
    taeyangg4, notebook taeyangg4/casmi26-lb-0-495-network-fr-p5-tail (Apache 2.0), the "P5 tail" cell and its runner.
    Engine 1 is Ahmed Berat Ozer's v4 engine, packaged in the dataset
    dmitriigluzdov/casmi26-attributed-v4g-reproduction-assets (CC BY-NC-SA 4.0, per-folder notices); it is executed
    from the pinned frozen notebook and its work copy of the engine code (v43_v4code), never copied here.

Reimplemented for the Fox notebook (prvsiyan). The runner below is our own script; it is written next to the answer
file and started with the current Python.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

try:
    from .core import SEP, RunContext, metric_key
    from .frtail import read_answer_text
except ImportError:  # loaded as plain modules next to core.py
    from core import SEP, RunContext, metric_key
    from frtail import read_answer_text

STAGE = 'p5tail'
AUDIT_FILE = 'p5tail_audit.json'
FROZEN_SHA256 = 'd1e757c2b71b46e6e8a5777f14302a4737d0fdbcd56d8365093c039b93c5fd88'
METRIC_RDKIT = '2026.03.3'

ENGINE1_RUNNER_SOURCE = r'''"""Fox P5 tail: Engine 1 rerun with "transformable first" generator parents, in its own process.

Written to disk and started by foxnet/p5tail.py. It replays the pinned frozen 0.465 notebook (sha256 checked) code
cells 2..38 in one namespace from a fresh working directory, leaving out cell 28 (read-only observer), 32 (Engine 2
subprocess) and 34 (PubChem subprocess), whose results Engine 1 does not read. It then runs the Engine 1 list cell 39
as written, except that the analogs handed to Engine.generate are reordered: eligible analogs (similarity at or above
gen_min_sim) whose mass gap to the target has a casmi.derive transform combination of at most two steps (tolerance
max(gen_tol_da, target * ppm_win * 1e-6)) first, the other eligible analogs next, the rest last, each group in its
original order. gen_n_analog (6) and gen_max_total (150) stay as they are (checked before and after). For every
molecule the output keeps the Engine 1 list rows [smiles, engine key, generated 0/1, new 0/1]; "new" marks a key the
generator made from a parent outside the first six eligible analogs of the original order.

Method: taeyangg4, P5 tail of taeyangg4/casmi26-lb-0-495-network-fr-p5-tail (Apache 2.0). Engine 1: Ahmed Berat
Ozer's v4 engine as packaged in dmitriigluzdov/casmi26-attributed-v4g-reproduction-assets (CC BY-NC-SA 4.0).
Reimplemented for the Fox notebook (prvsiyan).

usage: python -B <this file> NOTEBOOK NOTEBOOK_SHA256 FRESH_WORK_DIR OUT_JSON [RUN_ID]
env FOX_P5_THREADS=n (local replays only): os.cpu_count() and torch use n threads.
"""
import dataclasses
import hashlib
import json
import os
import sys
import time
from pathlib import Path

FORMAT = 'fox-p5-engine1/1'
LEFT_OUT = frozenset((28, 32, 34))
LIST_CELL = 39
LIST_CELL_MARK = 'BASE[mid] = (smis, keys, lib_max, scs, forms)'
PARENTS, GENERATED_CAP = 6, 150
REPORTED_SETTINGS = ('generate', 'gen_n_analog', 'gen_max_total', 'gen_min_sim', 'gen_tol_da', 'ppm_win')


def file_sha256(path):
    sha = hashlib.sha256()
    with open(path, 'rb') as handle:
        while True:
            block = handle.read(1 << 23)
            if not block:
                return sha.hexdigest()
            sha.update(block)


def transformable_first(analogs, min_sim, n_parents, can_transform):
    """Reordered analog list plus the parent ids before and after the change and the transformable count.

    An analog is (sid, similarity, ...). A similarity that compares neither >= nor < min_sim (NaN) leaves the analog
    out of both groups, exactly as the upstream reorder does."""
    eligible = [a for a in analogs if a[1] >= min_sim]
    below = [a for a in analogs if a[1] < min_sim]
    marks = [bool(can_transform(a)) for a in eligible]
    lead = [a for a, mark in zip(eligible, marks) if mark]
    trail = [a for a, mark in zip(eligible, marks) if not mark]
    before = [int(a[0]) for a in eligible][:n_parents]
    after = [int(a[0]) for a in lead + trail][:n_parents]
    return lead + trail + below, before, after, int(sum(marks))


def outside_keys(generated, parents_before):
    """Keys generated from a parent that was not one of the original parents."""
    original = {int(p) for p in parents_before}
    return {str(key) for key, _smiles, parent in generated if int(parent) not in original}


def replay_cells(cells, namespace):
    """Execute the code cells before the list cell (minus LEFT_OUT); return (list cell source or None, seconds)."""
    seconds = {}
    for index, cell in enumerate(cells):
        if index > LIST_CELL:
            break
        if cell['cell_type'] != 'code' or index in LEFT_OUT:
            continue
        source = ''.join(cell['source'])
        if index == LIST_CELL:
            return source, seconds
        tick = time.time()
        print(f'FOXP5 cell {index} start', flush=True)
        exec(compile(source, f'frozen_cell_{index}', 'exec'), namespace)
        seconds[str(index)] = round(time.time() - tick, 1)
        print(f'FOXP5 cell {index} done {seconds[str(index)]}', flush=True)
    return None, seconds


def main(argv):
    begun = time.time()
    notebook, pin, work, out = Path(argv[1]), argv[2], Path(argv[3]), Path(argv[4])
    run_id = argv[5] if len(argv) > 5 else ''
    if file_sha256(notebook) != pin:
        raise SystemExit('FOXP5: the frozen notebook differs from its pin')
    if work.exists() or out.exists():
        raise SystemExit('FOXP5: the work folder and the output file must not exist yet')
    threads = os.environ.get('FOX_P5_THREADS')
    if threads:
        os.cpu_count = lambda: int(threads)
    work.mkdir(parents=True)
    os.chdir(work)
    import torch
    if threads:
        torch.set_num_threads(int(threads))
    from IPython.display import display
    namespace = {'__name__': '__main__', 'display': display}
    cells = json.loads(notebook.read_text(encoding='utf-8'))['cells']
    list_source, seconds = replay_cells(cells, namespace)
    if list_source is None or LIST_CELL_MARK not in list_source:
        raise SystemExit('FOXP5: the Engine 1 list cell is not the expected one')
    engine, library = namespace['E'], namespace['L']
    cfg = engine.cfg
    cfg_start = dataclasses.asdict(cfg)
    if not cfg.generate or (cfg.gen_n_analog, cfg.gen_max_total) != (PARENTS, GENERATED_CAP):
        raise SystemExit(f'FOXP5: unexpected generator settings {cfg_start}')
    from casmi import derive
    plain_generate = engine.generate
    seen = {}

    def generate_transformable_first(analogs, target, exclude_keys):
        tolerance = max(cfg.gen_tol_da, target * cfg.ppm_win * 1e-6)

        def can_transform(analog):
            return derive.matching_transforms(target - float(library.struct_mass[analog[0]]), tolerance, 2)

        ordered, before, after, marked = transformable_first(analogs, cfg.gen_min_sim, cfg.gen_n_analog, can_transform)
        products = plain_generate(ordered, target, exclude_keys)
        # cell 39 runs one molecule at a time with its id in `mid`; the last generate call of a molecule counts
        seen[str(namespace.get('mid'))] = dict(
            called=True, before=before, after=after, marked=marked,
            generated=[[str(p['key']), str(p['smiles']), int(p['parent'])] for p in products])
        return products

    engine.generate = generate_transformable_first
    tick = time.time()
    print('FOXP5 cell 39 start (transformable-first parents)', flush=True)
    exec(compile(list_source, 'frozen_cell_39_p5', 'exec'), namespace)
    seconds[str(LIST_CELL)] = round(time.time() - tick, 1)
    print(f'FOXP5 cell 39 done {seconds[str(LIST_CELL)]}', flush=True)
    if dataclasses.asdict(cfg) != cfg_start:
        raise SystemExit('FOXP5: the engine settings changed during the run')
    molecules, new_rows, changed_parents = {}, 0, 0
    for mid, entry in namespace['BASE'].items():
        smiles, keys, _lib_max, _scores, forms = entry
        record = seen.get(str(mid), {})
        before, after = record.get('before', []), record.get('after', [])
        fresh = outside_keys(record.get('generated', []), before)
        rows = [[str(s), str(k), int(str(f).endswith('|gen')), int(str(k) in fresh)]
                for s, k, f in zip(smiles, keys, forms)]
        new_rows += sum(row[3] for row in rows)
        changed_parents += int(before[:PARENTS] != after[:PARENTS])
        molecules[str(mid)] = dict(rows=rows, parents_before=before, parents_after=after,
                                   n_transformable=record.get('marked'), generated=record.get('generated', []),
                                   generate_called=bool(record.get('called')))
    report = dict(format=FORMAT, run_id=run_id, runner_sha256=file_sha256(__file__), notebook_sha256=pin,
                  is_rerun=bool(namespace.get('IS_RERUN')), device=str(namespace.get('dev')),
                  engine_errors=int(namespace.get('n_err', -1)), n_molecules=len(molecules), new_rows=new_rows,
                  parents_changed=changed_parents, seconds=seconds, wall_seconds=round(time.time() - begun, 1),
                  settings={name: cfg_start[name] for name in REPORTED_SETTINGS}, molecules=molecules)
    partial = Path(str(out) + '.partial')
    partial.write_text(json.dumps(report), encoding='utf-8')
    os.replace(partial, out)
    summary = {k: report[k] for k in ('n_molecules', 'new_rows', 'parents_changed', 'engine_errors', 'is_rerun',
                                      'device', 'wall_seconds')}
    print('FOXP5 runner done', json.dumps(summary), flush=True)


if __name__ == '__main__':
    main(sys.argv)
'''
RUNNER_SHA256 = hashlib.sha256(ENGINE1_RUNNER_SOURCE.encode('utf-8')).hexdigest()


@dataclass(frozen=True)
class P5Plan:
    """Shipped settings of the stage."""
    budget_seconds: float = 5400.0          # rerun + merge in a run with a pipeline answer
    fast_budget_seconds: float = 1800.0     # fast commit (smoke subset)
    session_hours: float = 8.6              # session guard, counted from ctx.started
    merge_reserve_seconds: float = 900.0    # kept free after the rerun's deadline
    fast_reserve_seconds: float = 60.0
    min_allowed_seconds: float = 600.0      # below this the stage does not start
    min_rerun_seconds: float = 120.0        # below this the rerun does not start
    locked_ranks: int = 2
    max_guesses: int = 25
    rdkit_version: str = METRIC_RDKIT
    scratch_root: str = '/tmp'              # the rerun's fresh working folder goes below this
    allow_smoke_subset: bool = False        # explicit smoke-only repair; scoring runs always require every row


class MergeCheckError(AssertionError):
    """A merged list broke one of the P5 rules; the stage then keeps the parent file."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise MergeCheckError('p5tail: ' + message)


# ------------------------------------------------------------------ identities
def _heavy_atom_formula(smiles: str):
    from rdkit import Chem
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return None
    counts: Dict[str, int] = {}
    for atom in mol.GetAtoms():
        symbol = atom.GetSymbol()
        if symbol != 'H':
            counts[symbol] = counts.get(symbol, 0) + 1
    return tuple(sorted(counts.items()))


class GuessIdentity:
    """Identity used for "already listed" and "top-2" tests: (heavy-atom composition, metric InChIKey-14).

    The key is core.metric_key (stereo removed, RDKit canonical tautomer, first block); the composition guards against
    a key collision between different formulas. None when either part cannot be computed. Memoised per stripped string.
    """

    def __init__(self):
        self._memo: Dict[str, Optional[tuple]] = {}

    def __call__(self, smiles: str):
        text = smiles.strip()
        if text in self._memo:
            return self._memo[text]
        found = None
        try:
            formula = _heavy_atom_formula(text)
            if formula is not None:
                key = metric_key(text)
                if key:
                    found = (formula, key)
        except Exception:
            found = None
        self._memo[text] = found
        return found

    def __len__(self) -> int:
        return len(self._memo)


def _require_metric_rdkit(version: str) -> str:
    import rdkit
    from rdkit import RDLogger
    RDLogger.DisableLog('rdApp.*')
    if rdkit.__version__ != version:
        raise RuntimeError(f'p5tail: RDKit {rdkit.__version__} is not the metric version {version}')
    return rdkit.__version__


# ------------------------------------------------------------------ merge
def merge_new_rows(parent_text: str, rows: Sequence[Tuple[str, bool]], identity: Callable, *, cap: int = 25,
                   locked: int = 2) -> Tuple[str, List[Tuple[int, str]]]:
    """Insert one molecule's new Engine 1 rows into its list; returns (list text, [(1-based position, smiles)]).

    rows are (smiles, is_new) in Engine 1 order. Walking them up to the last new row, rows whose identity equals one of
    the list's first `locked` identities are passed over; every other row takes the next tail slot (locked + 1, ...).
    Past slot `cap` the walk stops. A new row with a computable identity that the list does not hold yet goes in at
    its slot (or at the end of a shorter list)."""
    guesses = parent_text.split(SEP)
    if len(guesses) < locked or any(not g.strip() for g in guesses):
        return parent_text, []
    final_new = -1
    for index, (_smiles, is_new) in enumerate(rows):
        if is_new:
            final_new = index
    if final_new < 0:
        return parent_text, []
    head = {identity(g) for g in guesses[:locked]} - {None}
    listed = None                                   # identities of the whole list, built only when first needed
    merged: List[str] = list(guesses)
    placed: List[Tuple[int, str]] = []
    walked = 0
    for smiles, is_new in rows[:final_new + 1]:
        ident = identity(smiles)
        if ident is not None and ident in head:
            continue
        walked += 1
        slot = locked + walked
        if slot > cap:
            break
        if not is_new or ident is None:
            continue
        if listed is None:
            listed = {identity(g) for g in guesses} - {None}
        if ident in listed:
            continue
        at = min(slot, len(merged) + 1)
        merged.insert(at - 1, smiles)
        listed.add(ident)
        placed.append((at, smiles))
    if not placed:
        return parent_text, []
    return SEP.join(merged[:cap]), placed


def verify_merge(parent_text: str, merged_text: str, placed: Sequence[Tuple[int, str]], allowed: Iterable[str],
                 identity: Callable, *, cap: int = 25, locked: int = 2) -> None:
    """Raise MergeCheckError unless the merged list keeps every P5 rule."""
    before, after = parent_text.split(SEP), merged_text.split(SEP)
    allowed = set(allowed)
    _require(len(before) >= locked and after[:locked] == before[:locked], 'rank 1-2 changed')
    _require(0 < len(after) <= cap and all(g.strip() for g in after), 'list length or empty guess')
    spots = [at for at, _ in placed]
    _require(bool(spots) and spots == sorted(set(spots)) and spots[0] > locked and spots[-1] <= len(after),
             'insertion positions')
    _require(all(after[at - 1] == smiles and smiles in allowed for at, smiles in placed),
             'inserted guess is not a new Engine 1 row at its position')
    taken = set(spots)
    kept = [g for number, g in enumerate(after, 1) if number not in taken]
    _require(kept == before[:len(kept)], 'parent guesses reordered')
    _require(len(after) == min(cap, len(before) + len(placed)), 'list length differs')
    listed = [identity(g) for g in after]
    for _, smiles in placed:
        ident = identity(smiles)
        _require(ident is not None and listed.count(ident) == 1, 'inserted identity duplicated')


def merge_all(order: Sequence[str], texts: Dict[str, str], report: dict, identity: GuessIdentity,
              deadline: Optional[float] = None, plan: P5Plan = P5Plan()) -> Tuple[Dict[str, str], dict]:
    """Merge every molecule with its Engine 1 rows (molecules the rerun did not cover keep their text)."""
    data = report['molecules']
    merged_texts: Dict[str, str] = {}
    tally = dict(molecules=len(order), with_rerun=0, new_rows=0, parents_changed=0, molecules_changed=0, inserted=0,
                 inserted_rank3=0, inserted_rank4_10=0, inserted_rank11_25=0, max_inserted=0)
    for mid in order:
        if deadline is not None and time.monotonic() > deadline:
            raise TimeoutError('p5tail: time budget exceeded in the merge')
        entry = data.get(mid)
        if entry is None:
            merged_texts[mid] = texts[mid]
            continue
        rows = entry['rows']
        if not (isinstance(rows, list) and all(isinstance(r, list) and len(r) == 4 for r in rows)):
            raise MergeCheckError(f'p5tail: malformed Engine 1 rows for {mid}')
        pairs = [(str(r[0]), bool(r[3])) for r in rows]
        allowed = {str(r[0]) for r in rows if r[3]}
        tally['with_rerun'] += 1
        tally['new_rows'] += len(allowed)
        before = list(entry.get('parents_before') or [])[:6]
        after = list(entry.get('parents_after') or [])[:6]
        tally['parents_changed'] += int(before != after)
        text, placed = merge_new_rows(texts[mid], pairs, identity, cap=plan.max_guesses, locked=plan.locked_ranks)
        if placed:
            verify_merge(texts[mid], text, placed, allowed, identity, cap=plan.max_guesses, locked=plan.locked_ranks)
            spots = [at for at, _ in placed]
            tally['molecules_changed'] += 1
            tally['inserted'] += len(placed)
            tally['inserted_rank3'] += spots.count(3)
            tally['inserted_rank4_10'] += sum(4 <= at <= 10 for at in spots)
            tally['inserted_rank11_25'] += sum(at >= 11 for at in spots)
            tally['max_inserted'] = max(tally['max_inserted'], len(placed))
        else:
            _require(text == texts[mid], f'unchanged list of {mid} differs')
        merged_texts[mid] = text
    tally['identities'] = len(identity)
    return merged_texts, tally


# ------------------------------------------------------------------ Engine 1 rerun
def _runner_namespace() -> dict:
    """The runner's helper functions, loaded without running its main()."""
    namespace = {'__name__': 'fox_p5_runner_helpers'}
    exec(compile(ENGINE1_RUNNER_SOURCE, 'fox_p5_runner', 'exec'), namespace)
    return namespace


def _stop_group(proc: subprocess.Popen) -> None:
    try:
        if hasattr(os, 'killpg'):
            os.killpg(proc.pid, signal.SIGKILL)
        else:
            proc.kill()
    except ProcessLookupError:
        pass
    finally:
        proc.wait()


def run_engine1(frozen, frozen_sha256: str, root, deadline: float, plan: P5Plan = P5Plan()) -> dict:
    """Write our runner under a unique name in `root`, run it until `deadline` (time.monotonic) and return its report.

    The runner works in a fresh folder below plan.scratch_root, which is removed afterwards; script, report and log
    stay in `root` with the run id in their names."""
    root = Path(root)
    run_id = f'{os.getpid()}_{time.time_ns()}_{os.urandom(8).hex()}'
    script = root / f'p5tail_runner_{run_id}.py'
    output = root / f'p5tail_e1_{run_id}.json'
    log = root / f'p5tail_runner_{run_id}.log'
    scratch = Path(plan.scratch_root) / f'p5tail_e1_{run_id}'
    if any(p.exists() for p in (script, output, log, scratch)):
        raise RuntimeError('p5tail: unique run path collision')
    script.write_bytes(ENGINE1_RUNNER_SOURCE.encode('utf-8'))
    if hashlib.sha256(script.read_bytes()).hexdigest() != RUNNER_SHA256:
        raise RuntimeError('p5tail: the runner on disk differs from the embedded source')
    remaining = deadline - time.monotonic()
    if remaining < plan.min_rerun_seconds:
        raise TimeoutError('p5tail: no time left for the Engine 1 rerun')
    env = dict(os.environ, PYTHONHASHSEED='0', PYTHONUNBUFFERED='1')
    env.pop('INC_PANEL', None)
    command = [sys.executable, '-B', str(script), str(frozen), str(frozen_sha256), str(scratch), str(output), run_id]
    try:
        with open(log, 'w') as sink:
            proc = subprocess.Popen(command, cwd=str(root), env=env, stdout=sink, stderr=subprocess.STDOUT,
                                    start_new_session=(os.name == 'posix'))
            try:
                code = proc.wait(timeout=max(remaining, 0.0))
            except subprocess.TimeoutExpired:
                _stop_group(proc)
                raise TimeoutError('p5tail: Engine 1 rerun passed its deadline (process group killed)')
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    if code != 0:
        raise RuntimeError(f'p5tail: Engine 1 rerun exit code {code} (log {log})')
    report = json.loads(output.read_text(encoding='utf-8'))
    if (report.get('runner_sha256'), report.get('notebook_sha256'), report.get('run_id')) != \
            (RUNNER_SHA256, frozen_sha256, run_id):
        raise RuntimeError('p5tail: the rerun report does not come from this run')
    settings = report.get('settings') or {}
    if report.get('n_molecules') != len(report.get('molecules') or {}) or \
            (settings.get('gen_n_analog'), settings.get('gen_max_total')) != (6, 150):
        raise RuntimeError('p5tail: the rerun report is incomplete')
    report['files'] = dict(script=str(script), report=str(output), log=str(log))
    return report


def _rerun_summary(report: dict) -> dict:
    keys = ('run_id', 'n_molecules', 'new_rows', 'parents_changed', 'engine_errors', 'is_rerun', 'device',
            'wall_seconds', 'seconds', 'files')
    return {k: report.get(k) for k in keys}


# ------------------------------------------------------------------ self-check and writing
def self_check() -> str:
    """Identity, merge, rule-check and reorder invariants on hand-made inputs (a private identity memo)."""
    ident = GuessIdentity()
    assert ident('OCC') == ident('CCO') == ident(' C(O)C ') == ((('C', 2), ('O', 1)), 'LFQSCWFLJHTTHZ'), 'identity'
    assert ident('C[C@H](N)C(=O)O') == ident('CC(N)C(=O)O') and ident('not a smiles') is None, 'stereo / parse'
    parent = 'c1ccccc1O;c1ccccc1N;CCOCC;CCCOC;CC(C)O'
    rows = [('Nc1ccccc1', False), ('CCN(C)C', True), ('CCOCC', True), ('CC(=O)O', False), ('OCCCl', True),
            ('CCCCCC', False)]
    merged, placed = merge_new_rows(parent, rows, ident)
    assert placed == [(3, 'CCN(C)C'), (6, 'OCCCl')], placed
    assert merged == 'c1ccccc1O;c1ccccc1N;CCN(C)C;CCOCC;CCCOC;OCCCl;CC(C)O', merged
    verify_merge(parent, merged, placed, {'CCN(C)C', 'CCOCC', 'OCCCl'}, ident)
    full = SEP.join('C' * n + 'O' for n in range(1, 26))
    capped, spot = merge_new_rows(full, [('c1ccncc1', True)], ident)
    assert spot == [(3, 'c1ccncc1')] and len(capped.split(SEP)) == 25 and capped.split(SEP)[-1] == 'C' * 24 + 'O'
    verify_merge(full, capped, spot, {'c1ccncc1'}, ident)
    beyond = [('C' * n + 'N', False) for n in range(1, 24)] + [('c1ccncc1', True)]
    assert merge_new_rows(full, beyond, ident) == (full, []), 'slot past 25'
    assert merge_new_rows(parent, [('CCCOC', True), ('[Xx]', True), ('CCO', False)], ident) == (parent, [])
    assert merge_new_rows('CCO', [('c1ccncc1', True)], ident) == ('CCO', []), 'a one-guess list stays'
    assert merge_new_rows('CCO;CCN', [('c1ccncc1', True)], ident) == ('CCO;CCN;c1ccncc1', [(3, 'c1ccncc1')])
    broken = [('c1ccccc1N;c1ccccc1O;CCN(C)C;CCOCC;CCCOC;CC(C)O', [(3, 'CCN(C)C')], {'CCN(C)C'}),
              ('c1ccccc1O;c1ccccc1N;CCN(C)C;CCCOC;CCOCC;CC(C)O', [(3, 'CCN(C)C')], {'CCN(C)C'}),
              ('c1ccccc1O;c1ccccc1N;CCN(C)C;CCOCC;CCCOC;CC(C)O', [(3, 'CCN(C)C')], set()),
              ('c1ccccc1O;c1ccccc1N;CCOCC;CCOCC;CCCOC;CC(C)O', [(3, 'CCOCC')], {'CCOCC'}),
              ('c1ccccc1O;CCN(C)C;c1ccccc1N;CCOCC;CCCOC;CC(C)O', [(2, 'CCN(C)C')], {'CCN(C)C'})]
    for text, spots, allowed in broken:
        try:
            verify_merge(parent, text, spots, allowed, ident)
        except MergeCheckError:
            continue
        raise AssertionError('p5tail self-check: a broken merge passed the rules')
    helpers = _runner_namespace()
    analogs = [(11, 0.91, 0, 0), (12, 0.84, 0, 0), (13, float('nan'), 0, 0), (14, 0.66, 0, 0), (15, 0.52, 0, 0),
               (16, 0.47, 0, 0), (17, 0.41, 0, 0), (18, 0.38, 0, 0), (19, 0.33, 0, 0), (20, 0.12, 0, 0)]
    order, before, after, marked = helpers['transformable_first'](analogs, 0.3, 6, lambda a: a[0] in (14, 18, 19, 20))
    assert [a[0] for a in order] == [14, 18, 19, 11, 12, 15, 16, 17, 20], order
    assert before == [11, 12, 14, 15, 16, 17] and after == [14, 18, 19, 11, 12, 15] and marked == 3
    generated = [['k1', 's', 14], ['k2', 's', 18], ['k3', 's', 11], ['k4', 's', 19]]
    assert helpers['outside_keys'](generated, before) == {'k2', 'k4'}
    return 'passed'


def _write_text(path: Path, order: Sequence[str], texts: Dict[str, str]) -> None:
    with open(path, 'w', newline='', encoding='utf-8') as handle:
        out = csv.writer(handle, lineterminator='\n')
        out.writerow(['molecule_id', 'smiles'])
        for mid in order:
            out.writerow([mid, texts[mid]])


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _last_status(ctx: RunContext, layer: str):
    for entry in reversed(ctx.log):
        if entry.get('layer') == layer and 'status' in entry:
            return entry['status']
    return None


# ------------------------------------------------------------------ the stage
def run_p5_stage(ctx: RunContext, plan: P5Plan = P5Plan(), *, frozen=None, frozen_sha256: Optional[str] = None,
                 pipeline_done: Optional[bool] = None, fr_status=None) -> dict:
    """Apply the P5 tail to ctx.work/submission.csv; returns (and writes) the audit.

    frozen / frozen_sha256: the pinned frozen notebook written by stage 0 (defaults: ctx.get('frozen_notebook') or
    ctx.work/p2s_code/frozen_0465.ipynb, and its pinned SHA-256). pipeline_done defaults to ctx.get('pipeline_done');
    the rerun mode is ctx.rerun; the session clock is ctx.started.
    """
    clock = time.monotonic()
    audit = dict(stage='P5 tail (Fox reimplementation): new Engine 1 candidates on ranks 3-25 only',
                 status='not started', budget_s=plan.budget_seconds, rdkit=None, runner_sha256=RUNNER_SHA256)
    answers = Path(ctx.answers_path)
    staged_path = Path(str(answers) + '.p5')
    parent_bytes: Optional[bytes] = None
    done = ctx.get('pipeline_done') if pipeline_done is None else pipeline_done
    frozen = Path(frozen or ctx.get('frozen_notebook') or Path(ctx.work) / 'p2s_code' / 'frozen_0465.ipynb')
    frozen_sha256 = frozen_sha256 or ctx.get('frozen_sha256') or FROZEN_SHA256
    try:
        audit['fr3to25_status'] = fr_status if fr_status is not None else _last_status(ctx, 'frtail')
        audit['rdkit'] = _require_metric_rdkit(plan.rdkit_version)
        audit['selftest'] = self_check()
        identity = GuessIdentity()
        order, texts = read_answer_text(answers, strict_rows=True)
        audit['molecules'] = len(order)
        session_left = ctx.seconds_left(plan.session_hours)
        if done:
            parent_bytes = answers.read_bytes()
            audit['input_sha256'] = _digest(parent_bytes)
            allowed = min(plan.budget_seconds, session_left)
            audit['seconds_allowed'] = round(allowed, 1)
            if allowed < plan.min_allowed_seconds:
                raise TimeoutError('p5tail: session-time guard')
            deadline = clock + allowed
            report = run_engine1(frozen, frozen_sha256, ctx.work, deadline - plan.merge_reserve_seconds, plan)
            audit['rerun'] = _rerun_summary(report)
            covered = set(report['molecules'])
            smoke_subset = plan.allow_smoke_subset and not ctx.rerun and not report.get('is_rerun')
            complete = covered == set(order)
            if not complete and not (smoke_subset and covered and covered <= set(order)):
                raise RuntimeError('p5tail: the rerun covered other molecules than the answer file')
            audit['coverage'] = dict(ranked=len(covered), answer_rows=len(order), smoke_subset=not complete)
            if bool(report.get('is_rerun')) != bool(ctx.rerun):
                raise RuntimeError('p5tail: the rerun ran in a different mode than this session')
            merged, audit['counts'] = merge_all(order, texts, report, identity, deadline, plan)
            if audit['counts']['molecules_changed']:
                _write_text(staged_path, order, merged)
                if read_answer_text(staged_path, strict_rows=True) != (list(order), merged):
                    raise RuntimeError('p5tail: the staged file does not read back as intended')
                staged = staged_path.read_bytes()
                if time.monotonic() > deadline:
                    raise TimeoutError('p5tail: time budget exceeded before the file replace')
                os.replace(staged_path, answers)
                if answers.read_bytes() != staged:
                    raise RuntimeError('p5tail: the replaced file differs from the staged one')
            status = 'applied' if audit['counts']['molecules_changed'] else 'applied: nothing to insert, file untouched'
            audit.update(status=status, output_sha256=_digest(answers.read_bytes()))
        elif not ctx.rerun:
            untouched = answers.read_bytes()
            allowed = min(plan.fast_budget_seconds, session_left)
            audit['seconds_allowed'] = round(allowed, 1)
            if allowed < plan.min_allowed_seconds:
                raise TimeoutError('p5tail: session-time guard (fast commit)')
            deadline = clock + allowed
            report = run_engine1(frozen, frozen_sha256, ctx.work, deadline - plan.fast_reserve_seconds, plan)
            audit['rerun'] = _rerun_summary(report)
            smoke = [mid for mid in order if mid in report['molecules']]
            if not smoke or len(smoke) != report['n_molecules']:
                raise RuntimeError('p5tail: smoke molecules are not in the placeholder file')
            _, audit['selection'] = merge_all(smoke, texts, report, identity, deadline, plan)
            if answers.read_bytes() != untouched:
                raise RuntimeError('p5tail: the fast commit changed submission.csv')
            audit.update(status='fast commit: self-test and selection only, submission.csv unchanged',
                         output_sha256=_digest(untouched))
        else:
            audit['status'] = 'parent file kept: no pipeline answer in a scoring run'
    except Exception as exc:
        traceback.print_exc()
        audit.update(status='parent file kept after an error', exception=repr(exc)[:500])
        try:
            if parent_bytes is not None and answers.read_bytes() != parent_bytes:
                answers.write_bytes(parent_bytes)
                audit['restored_parent_bytes'] = True
            if staged_path.exists():
                staged_path.unlink()
        except Exception as restore_exc:
            audit['restore_error'] = repr(restore_exc)[:300]
        print('[p5tail] FAILED', repr(exc)[:300], flush=True)
    audit['total_s'] = round(time.monotonic() - clock, 1)
    try:
        (Path(ctx.work) / AUDIT_FILE).write_text(json.dumps(audit, indent=1, default=str), encoding='utf-8')
    except Exception:
        pass
    ctx.note(STAGE, **{k: audit.get(k) for k in ('status', 'rdkit', 'fr3to25_status', 'selftest', 'counts',
                                                 'selection', 'total_s', 'exception')})
    return audit