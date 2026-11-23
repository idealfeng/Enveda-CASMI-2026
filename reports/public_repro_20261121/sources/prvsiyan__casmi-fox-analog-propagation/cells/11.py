%%writefile foxnet/baseline.py
"""Stages S2 and S4 (driver): the pinned frozen 0.465 pipeline and everything up to the CUSTOM answer.

What happens, in order (`run_s4` does all of it):
1. The frozen notebook is decoded from the base64 text the Fox notebook carries and checked against
   its SHA-256; the Python version is checked (3.12 or 3.13).
2. The public scorer bundle (`sanpier/casmi-spectrum-model-v1`) is located under the inputs by the
   SHA-256 of its four files; if exactly one folder does not match, the shortest folder whose path
   names the bundle is used instead.
3. The competition's RDKit 2026.03.3 wheel is installed by running the frozen notebook's own
   bootstrap cell (cell 2) as a script.
4. The private second scorer is staged (neural.stage_second_bundle).
5. Commit run in fast mode: placeholder answer files, nothing else. Otherwise:
6. The frozen notebook runs once in its own process with our export hook (hook_export.py), giving
   submission.csv / submission_baseline0465.csv, frozen_candidate_evidence.parquet,
   effective_query_spectra.parquet, e004_candidate_inputs.json, e004_verification.json,
   frozen_run_info.json, execution_receipt.json and the notebook's own audit files.
7. Both scorers score the listed candidates (neural_public.parquet, neural_ours.parquet) and are
   blended into neural_candidate_features.parquet; outside candidates are collected
   (outsider_evidence.parquet) and scored by the second model (outsider_neural_features.parquet),
   unless 7.5 h have passed.
8. The answer files are blended and CUSTOM is chosen (fusion.py).

Every heavy step runs in a child process through `StageRunner`: PYTHONHASHSEED=0,
PYTHONUNBUFFERED=1, INC_PANEL removed, working folder = the Kaggle work folder, full log on disk,
compact progress on screen, non-zero exit -> RuntimeError.

Reimplemented from the stage machinery of taeyangg4/casmi26-lb-0-495-network-fr-p5-tail (stage
runner and source materialisation after Roman Tamrazov / busyaprime; bundle finder after Saner
Turhaner; notebook code under Apache 2.0). The frozen pipeline is Dmitrii Gluzdov's public 0.465
notebook, run unchanged (its datasets keep their own licences, see the notebook credits).
Reimplemented for the Fox notebook (prvsiyan).
"""
from __future__ import annotations

import base64
import collections
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from . import fusion, neural, outside
from .core import RunContext

PUBLIC_BUNDLE_TAG = 'casmi-spectrum-model-v1'
SCRIPT_NAMES = {'hook_export': 'fox_hook_export.py', 'neural': 'fox_neural.py', 'outside': 'fox_outside.py'}

# Short names for the frozen cells worth a progress line (display only).
FROZEN_CELL_LABELS = {
    2: 'metric RDKit wheel', 26: 'datasets and wheels', 30: 'smoke or rerun switch', 32: 'Engine 2',
    34: 'PubChem channel', 36: 'Engine 1 library and cache', 37: 'Engine 1 models', 39: 'Engine 1 lists',
    41: 'ICEBERG and GLACIER', 43: 'PubChem merge', 45: 'two-engine fusion', 48: 'metric audit',
    49: 'identity fusion', 51: 'fragment gap', 52: 'window-40 overlay', 53: 'Engine 2 rank 2', 54: 'receipt'}
_MARK = re.compile(r'^PIPELINE CELL (\d+) (START|DONE)')
_WORTH_SHOWING = re.compile(r'Traceback|Error|ERROR|FAILED|merge stats|RANK2_OVERLAY|FROZEN EVIDENCE|'
                            r'NEURAL done|OUTSIDE CANDIDATES|engine lists \d+ |pubchem lists \d+|errors \d+ \|')


# ---------------------------------------------------------------- child processes
@dataclass
class StageRunner:
    """Runs one stage per child process and keeps a record of what ran."""
    cwd: Path
    quiet: bool = True
    history: List[tuple] = field(default_factory=list)
    marks: Dict[str, list] = field(default_factory=dict)
    tail_lines: int = 150

    def run(self, args, log: Path | str, name: str, quiet: Optional[bool] = None) -> float:
        quiet = self.quiet if quiet is None else quiet
        env = dict(os.environ)
        env.update(PYTHONHASHSEED='0', PYTHONUNBUFFERED='1')
        env.pop('INC_PANEL', None)
        started, seen, recent = time.time(), [], collections.deque(maxlen=self.tail_lines)
        print(f'>> {name}', flush=True)
        with open(log, 'w') as sink:
            child = subprocess.Popen([str(a) for a in args], cwd=str(self.cwd), env=env, text=True, bufsize=1,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            for line in child.stdout:
                sink.write(line)
                sink.flush()
                recent.append(line)
                self._show(line, time.time() - started, seen, quiet)
            code = child.wait()
        took = time.time() - started
        self.marks[name] = seen
        self.history.append((name, took, 'ok' if code == 0 else f'exit {code}'))
        if code != 0:
            print(''.join(recent), flush=True)
            raise RuntimeError(f'{name} failed with exit code {code}; full log: {log}')
        print(f'   {name}: {took / 60:.1f} min', flush=True)
        return took

    @staticmethod
    def _show(line: str, t: float, seen: list, quiet: bool) -> None:
        mark = _MARK.match(line)
        if mark:
            cell, kind = int(mark.group(1)), mark.group(2)
            seen.append((cell, kind, t))
            if quiet and kind == 'DONE' and cell in FROZEN_CELL_LABELS:
                began = max((s for c, k, s in seen if c == cell and k == 'START'), default=t)
                if t - began >= 1:
                    print(f'   {t / 60:6.1f} min  {FROZEN_CELL_LABELS[cell]:<28s} {t - began:7.0f} s', flush=True)
            return
        if not quiet:
            if len(line) < 5000:
                print(line, end='', flush=True)
        elif _WORTH_SHOWING.search(line) and len(line) < 800:
            print('      ' + line.strip()[:180], flush=True)


# ---------------------------------------------------------------- pinned sources
def sha256_file(path: Path | str) -> str:
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for block in iter(lambda: handle.read(8 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def write_pinned_notebook(encoded: str, expected_sha256: str, target: Path | str) -> Path:
    """Decode the carried notebook, refuse it unless its SHA-256 matches, write it to `target`."""
    raw = base64.b64decode(encoded)
    found = hashlib.sha256(raw).hexdigest()
    if found != expected_sha256:
        raise AssertionError(f'pinned pipeline source differs: {found[:16]} != {expected_sha256[:16]}')
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw)
    return target


def require_python() -> None:
    if sys.version_info[:2] not in ((3, 12), (3, 13)):
        raise AssertionError('the frozen pipeline needs Python 3.12 or 3.13')


def find_scorer_bundle(input_root: Path | str, pins: Dict[str, str], tag: str = PUBLIC_BUNDLE_TAG) -> Path:
    """Folder holding final_model.pt + config.json whose pinned files all match `pins`.

    Exactly one match is required; otherwise fall back to the shortest such folder whose path
    contains `tag` (in search order on ties). Raises AssertionError when neither exists.
    """
    folders = [w.parent for w in Path(input_root).rglob('final_model.pt') if (w.parent / 'config.json').is_file()]

    def pinned(folder: Path) -> bool:
        return all((folder / name).is_file() and sha256_file(folder / name) == digest for name, digest in pins.items())

    exact = [folder for folder in folders if pinned(folder)]
    if len(exact) == 1:
        return exact[0]
    named = [folder for folder in folders if tag in str(folder / 'final_model.pt')]
    print(f'scorer bundle: {len(exact)} exact pin matches, using the name fallback ({len(named)} folders)', flush=True)
    if not named:
        raise AssertionError('public model bundle not found')
    return min(named, key=lambda folder: len(str(folder)))


def install_scripts(code_dir: Path | str) -> Dict[str, Path]:
    """Copy the child-process modules next to the frozen notebook (sys.path[0] of each child = CODE)."""
    code_dir = Path(code_dir)
    code_dir.mkdir(parents=True, exist_ok=True)
    here = Path(__file__).resolve().parent
    placed = {}
    for module, script in SCRIPT_NAMES.items():
        shutil.copyfile(here / f'{module}.py', code_dir / script)
        placed[module] = code_dir / script
    return placed


def install_metric_rdkit(notebook: Path, code_dir: Path, root: Path, runner: StageRunner) -> None:
    """Run the frozen notebook's own RDKit bootstrap cell (cell 2) as code_dir/bootstrap.py."""
    source = ''.join(json.loads(Path(notebook).read_text())['cells'][2]['source'])
    if 'rdkit' not in source or 'whl' not in source:
        raise AssertionError('frozen cell 2 is not the RDKit bootstrap')
    script = Path(code_dir) / 'bootstrap.py'
    script.write_text(source)
    runner.run([sys.executable, script], Path(root) / 'bootstrap.log', 'Metric RDKit wheel', quiet=False)


def run_frozen_baseline(root: Path, notebook: Path, notebook_sha256: str, hook_script: Path,
                        runner: StageRunner) -> dict:
    """The frozen pipeline plus the export hook in one child process; returns execution_receipt.json."""
    if (root / 'work' / 'spec_meta.parquet').exists() or (root / 'submission.csv').exists():
        raise AssertionError('start from a fresh session (Run All after a restart)')
    runner.run([sys.executable, hook_script, notebook, notebook_sha256, root], root / 'submission_pipeline.log',
               'Frozen 0.465 pipeline')
    return json.loads((root / 'execution_receipt.json').read_text())


# ---------------------------------------------------------------- the whole stage
@dataclass
class S4Config:
    frozen_b64: str
    frozen_sha256: str
    model_pins: Dict[str, str]
    custom: Dict[str, float] = field(default_factory=lambda: {'w_top': 0.25, 'w_mid': 0.75, 'rescue': 0})
    variant: str = 'CUSTOM'
    rrf_offset: float = 3.0
    commit_mode: str = 'fast'
    outsiders_per_molecule: int = 20
    time_guard_hours: float = 7.5
    device: str = 'cuda'
    quiet: bool = True


@dataclass
class S4Outcome:
    frozen: Path
    public_bundle: str
    second_bundle: str
    pipeline_done: bool = False
    neural_ok: bool = False
    outsiders_ok: bool = False
    consensus_ok: bool = False
    submitted: Optional[str] = None
    report: dict = field(default_factory=dict)
    stages: List[tuple] = field(default_factory=list)

    def as_globals(self) -> dict:
        """The notebook globals the later stages read, under the names they use."""
        return {'FROZEN': self.frozen, 'PUB_BUNDLE': self.public_bundle, 'OURS_BUNDLE': self.second_bundle,
                'BUNDLE': self.second_bundle, 'PIPELINE_DONE': self.pipeline_done, 'NEURAL_OK': self.neural_ok,
                'OUTSIDERS_OK': self.outsiders_ok, 'CONSENSUS_OK': self.consensus_ok,
                'SUBMITTED': self.submitted, 'REPORT': self.report, 'STAGES': self.stages}


def materialise(ctx: RunContext, cfg: S4Config, runner: StageRunner):
    """Steps 1-3: scripts and frozen notebook into CODE, bundle located, RDKit installed."""
    t0 = time.time()
    code_dir = ctx.work / 'p2s_code'
    scripts = install_scripts(code_dir)
    frozen = write_pinned_notebook(cfg.frozen_b64, cfg.frozen_sha256, code_dir / 'frozen_0465.ipynb')
    require_python()
    bundle = find_scorer_bundle(ctx.inputs, cfg.model_pins)
    if str(code_dir) not in sys.path:           # later stages import their helpers from CODE
        sys.path.insert(0, str(code_dir))
    install_metric_rdkit(frozen, code_dir, ctx.work, runner)
    runner.history[-1] = ('Sources and RDKit wheel', time.time() - t0, 'ok')
    ctx.note('S4 sources', frozen_sha256=cfg.frozen_sha256[:12], bundle=str(bundle))
    return frozen, bundle, scripts


def run_s4(ctx: RunContext, cfg: S4Config, runner: Optional[StageRunner] = None) -> S4Outcome:
    """Everything from the pinned sources to submission.csv = CUSTOM (see the module docstring)."""
    root = ctx.work
    runner = runner or StageRunner(root, quiet=cfg.quiet)
    frozen, public, scripts = materialise(ctx, cfg, runner)
    second = neural.stage_second_bundle(ctx.inputs, public, root / 'ours_bundle')
    out = S4Outcome(frozen=frozen, public_bundle=str(public), second_bundle=second, stages=runner.history)

    if not (ctx.rerun or cfg.commit_mode != 'fast'):
        fusion.write_commit_placeholders(root, ctx.order)
        out.submitted = 'sample (fast commit)'
        ctx.note('S4', mode='fast commit', files='placeholders')
        return out

    receipt = run_frozen_baseline(root, frozen, cfg.frozen_sha256, scripts['hook_export'], runner)
    out.pipeline_done = True
    ctx.note('S4 frozen', processed=receipt['processed_molecules'], full=receipt['is_full_run'])

    listed = root / 'neural_candidate_features.parquet'
    spectra = root / 'effective_query_spectra.parquet'
    evidence = root / 'frozen_candidate_evidence.parquet'
    log = root / 'submission_neural.log'
    if not neural.run_scorer(runner, scripts['neural'], public, evidence, spectra, listed, log,
                             'Neural scorer: public model', cfg.device):
        raise RuntimeError('the public neural scorer is required; no silent 0.465 fallback')
    shutil.copyfile(listed, root / 'neural_public.parquet')
    out.neural_ok = True
    if neural.run_scorer(runner, scripts['neural'], second, evidence, spectra, listed, log,
                         'Neural scorer: second model', cfg.device):
        shutil.copyfile(listed, root / 'neural_ours.parquet')
        neural.blend_two_models(root / 'neural_public.parquet', root / 'neural_ours.parquet', listed)
        ctx.note('S4 neural', blend='0.5*z(public) + 0.5*z(second)')
    else:
        shutil.copyfile(root / 'neural_public.parquet', listed)
        ctx.note('S4 neural', blend='public only (second model failed)')

    hours = ctx.elapsed() / 3600
    if hours >= cfg.time_guard_hours:
        ctx.note('S4 outsiders', skipped=f'{hours:.1f} h >= {cfg.time_guard_hours} h')
    else:
        try:
            if outside.run_outside_collection(runner, scripts['outside'], frozen, root, cfg.outsiders_per_molecule):
                runner.run([sys.executable, scripts['neural'], second, 'final_model.pt',
                            root / 'outsider_evidence.parquet', spectra, root / 'outsider_neural_features.parquet',
                            cfg.device], root / 'outsiders_neural.log', 'Neural scorer: outside candidates')
                out.outsiders_ok = True
        except Exception as exc:
            ctx.note('S4 outsiders', disabled=f'{type(exc).__name__}: {str(exc)[:300]}')

    custom = fusion.custom_blend(**cfg.custom)
    try:
        out.report = fusion.build_answer_files(root, custom, cfg.rrf_offset)
        out.consensus_ok = True
    except Exception as exc:
        raise RuntimeError(f'unable to build the V2/CUSTOM answer files: {type(exc).__name__}: {exc}') from exc
    out.submitted = fusion.choose_and_copy(root, ctx.order, cfg.variant)
    ctx.note('S4 chosen', variant=out.submitted, sha256=sha256_file(root / 'submission_control_V2.csv')[:16],
             changed_top1=out.report[cfg.variant]['changed_top1'])
    return out