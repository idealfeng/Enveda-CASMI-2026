%%writefile foxnet/pipeline.py
"""The Fox CASMI run order: one function per stage, a snapshot of the answer file around each one.

The stages are the ones the public 0.495 lineage settled on (taeyangg4's network + FR + P5 notebook and the
notebooks it builds on); each is reimplemented in its own module of this package. This file only decides the
order, hands each stage what it needs, keeps a copy of the answer file before and after every stage
(`stages/<name>.in.csv`, `stages/<name>.out.csv`) and puts the input back if a stage breaks the file.
Written for the Fox notebook (prvsiyan); Apache 2.0.
"""
from __future__ import annotations

import json
import shutil
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional

from . import core


@dataclass
class Plan:
    """What runs. Defaults reproduce the 0.495 lineage; `finish` is our own last step."""
    frozen_b64: str = ''
    frozen_sha256: str = ''
    model_pins: Dict[str, str] = field(default_factory=dict)
    commit_mode: str = 'fast'           # 'fast' skips the frozen pipeline in the commit run; 'smoke' runs 12 molecules
    fragment_check: bool = True
    mass_rules: bool = True
    network: bool = True
    apex: bool = True
    fr_tail: bool = True
    p5_tail: bool = True
    finish: bool = True                 # metric-exact clean-up of every list (foxnet.finish)
    fill_respects_keys: bool = False    # final-layer fill skips identities already listed (our fix; off = lineage)
    stop_after: Optional[str] = None    # parity runs may stop early
    extra: Dict[str, object] = field(default_factory=dict)


class Run:
    """Holds the context, the stage reports and the snapshot folder."""

    def __init__(self, ctx: core.RunContext, plan: Plan):
        self.ctx, self.plan = ctx, plan
        self.reports: Dict[str, dict] = {}
        self.timings: List[tuple] = []
        self.shots = Path(ctx.work) / 'stages'
        self.shots.mkdir(parents=True, exist_ok=True)
        self.mass = None
        self.parallax = None
        self.s4 = None

    # -------------------------------------------------------------- one stage
    def stage(self, name: str, body: Callable[[], Optional[dict]], *, keep_on_error: bool = True) -> dict:
        answers = self.ctx.answers_path
        before = self.shots / f'{name}.in.csv'
        if answers.exists():
            shutil.copyfile(answers, before)
        t0 = time.time()
        try:
            report = body() or {}
            status = 'degraded' if report.get('exception') or report.get('error') else 'ok'
        except Exception as exc:
            report = {'error': f'{type(exc).__name__}: {str(exc)[:500]}', 'trace': traceback.format_exc()[-1500:]}
            status = 'error'
            if keep_on_error and before.exists():
                shutil.copyfile(before, answers)
                report['restored_input'] = True
            elif not keep_on_error:
                raise
        if answers.exists():
            table, order = core.read_answers(answers)
            issues = core.check_answers(table, list(self.ctx.order)) if order == list(self.ctx.order) else ['row order']
            if issues and before.exists():
                shutil.copyfile(before, answers)
                report['restored_input'] = True
                report['issues'] = issues[:10]
                status = 'restored'
            shutil.copyfile(answers, self.shots / f'{name}.out.csv')
        seconds = time.time() - t0
        self.timings.append((name, round(seconds, 1), status))
        self.reports[name] = report
        self.ctx.note(name, status=status, seconds=round(seconds, 1))
        return report

    # -------------------------------------------------------------- the order
    def run(self) -> Dict[str, dict]:
        from . import baseline, fragcheck, priors
        p, ctx = self.plan, self.ctx

        def s4():
            cfg = baseline.S4Config(frozen_b64=p.frozen_b64, frozen_sha256=p.frozen_sha256,
                                    model_pins=p.model_pins, commit_mode=p.commit_mode)
            self.s4 = baseline.run_s4(ctx, cfg)
            ctx.settings['pipeline_done'] = self.s4.pipeline_done
            ctx.settings['COMMIT_MODE'] = p.commit_mode
            ctx.settings['frozen_notebook'] = str(self.s4.frozen)
            ctx.settings['frozen_sha256'] = p.frozen_sha256
            return {'submitted': self.s4.submitted, 'pipeline_done': self.s4.pipeline_done,
                    'neural_ok': self.s4.neural_ok, 'outsiders_ok': self.s4.outsiders_ok}
        self.stage('S04_pipeline', s4, keep_on_error=False)
        done = bool(ctx.get('pipeline_done'))
        if self._stop('S04_pipeline'):
            return self.reports

        if p.fragment_check:
            def s5():
                self.parallax = fragcheck.fragment_check_stage(ctx, pipeline_done=done)
                return self.parallax
            self.stage('S05_fragment_check', s5)
        if self._stop('S05_fragment_check'):
            return self.reports

        def s7():
            self.mass = priors.build_mass_table(ctx.comp, ctx.work, enabled=p.mass_rules, pipeline_done=done)
            return dict(self.mass.report or {})
        self.stage('S07_mass_table', s7)

        def s8():
            settings = priors.FinalLayerSettings(fill_respects_keys=p.fill_respects_keys)
            return priors.final_layer_stage(ctx, self.mass, pipeline_done=done, parallax=self.parallax,
                                            settings=settings)
        self.stage('S08_final_layer', s8)
        if p.mass_rules:
            self.stage('S09_mass_rank1', lambda: priors.mass_rank1_stage(ctx, self.mass))
        if self._stop('S09_mass_rank1'):
            return self.reports

        if p.network:
            from . import network
            self.stage('S10_network', lambda: network.run_with_context(ctx))
        if self._stop('S10_network'):
            return self.reports
        if p.apex:
            from . import apex
            self.stage('S11_apex', lambda: apex.run_with_context(ctx))
        if self._stop('S11_apex'):
            return self.reports
        if p.fr_tail:
            from . import frtail
            self.stage('S13_fr_tail', lambda: frtail.run_fr_stage(ctx))
        if self._stop('S13_fr_tail'):
            return self.reports
        if p.p5_tail:
            from . import p5tail
            tail_plan = p5tail.P5Plan(allow_smoke_subset=not ctx.rerun and p.commit_mode == 'smoke')
            self.stage('S14_p5_tail', lambda: p5tail.run_p5_stage(ctx, tail_plan))
        if self._stop('S14_p5_tail'):
            return self.reports
        if p.finish:
            from . import finish
            self.stage('S15_finish', lambda: finish.run_with_context(ctx))
        self.write_record()
        return self.reports

    def _stop(self, name: str) -> bool:
        return self.plan.stop_after == name

    def write_record(self) -> None:
        record = {'timings': self.timings, 'reports': self.reports, 'log': self.ctx.log}
        (Path(self.ctx.work) / 'fox_run_record.json').write_text(json.dumps(record, indent=1, default=str))

    def completion_problems(self) -> List[str]:
        """Qualification of a real run, separate from the lineage's parent-preserving fallbacks.

        A fast commit is a format check. A smoke or scoring run must actually execute every requested stage;
        keeping a valid parent answer after a failure does not qualify it as a reproduction.
        """
        if not self.ctx.rerun and self.plan.commit_mode == 'fast':
            return []
        issues = [f'{name}: {status}' for name, _, status in self.timings if status != 'ok']
        s4 = self.reports.get('S04_pipeline', {})
        for flag in ('pipeline_done', 'neural_ok', 'outsiders_ok'):
            if not s4.get(flag):
                issues.append(f'S04_pipeline: {flag} is false')
        if self.s4 is not None:
            if self.s4.second_bundle == self.s4.public_bundle:
                issues.append('S04_pipeline: distinct second scorer was not found')
            if not (Path(self.ctx.work) / 'neural_ours.parquet').is_file():
                issues.append('S04_pipeline: second scorer output absent')
        enabled = {
            'S05_fragment_check': self.plan.fragment_check,
            'S10_network': self.plan.network,
            'S11_apex': self.plan.apex,
            'S13_fr_tail': self.plan.fr_tail,
            'S14_p5_tail': self.plan.p5_tail,
            'S15_finish': self.plan.finish,
        }
        for name, required in enabled.items():
            if required and name not in self.reports:
                issues.append(f'{name}: no report')
        for name in ('S10_network', 'S11_apex', 'S13_fr_tail', 'S14_p5_tail'):
            facts = self.reports.get(name, {})
            if enabled[name] and not str(facts.get('status', '')).startswith('applied'):
                issues.append(f'{name}: {facts.get("status", "no applied status")}')
        frag = self.reports.get('S05_fragment_check', {})
        if enabled['S05_fragment_check'] and (frag.get('time_budget_exceeded') or
                                             str(frag.get('status', '')).startswith('skipped')):
            issues.append('S05_fragment_check: incomplete coverage')
        counts = self.reports.get('S13_fr_tail', {}).get('counts') or {}
        if counts.get('skipped_budget'):
            issues.append('S13_fr_tail: time budget left molecules unscored')
        done = self.reports.get('S15_finish', {})
        if self.plan.finish and not done.get('rdkit_matches_scorer'):
            issues.append('S15_finish: scorer RDKit identity not verified')
        return list(dict.fromkeys(issues))


def compare_files(a: Path, b: Path) -> dict:
    """Row-by-row comparison of two answer files: identical bytes, same lists, rank-1 agreement."""
    if not (Path(a).exists() and Path(b).exists()):
        return {'missing': [str(x) for x in (a, b) if not Path(x).exists()]}
    ta, oa = core.read_answers(a)
    tb, ob = core.read_answers(b)
    differ = [m for m in oa if ta.get(m) != tb.get(m)]
    top = [m for m in oa if (ta.get(m) or [None])[0] != (tb.get(m) or [None])[0]]
    return {'identical_bytes': Path(a).read_bytes() == Path(b).read_bytes(), 'same_order': oa == ob,
            'lists_differ': len(differ), 'top1_differ': len(top), 'examples': differ[:5]}