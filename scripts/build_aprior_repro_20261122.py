"""Create the frozen Taey 0.495 plus APRIOR-only Kaggle candidate."""

import argparse
import ast
import hashlib
from pathlib import Path

from build_taey_repro_20261121 import COMPETITION, ROOT, read, save, sha, text
from kaggle_batch import branch_sha, load_manifest, local_preflight, observer_valid


OUT = ROOT / 'submission/aprior_repro_20261122'
REPORT = ROOT / 'reports/aprior_repro_20261122'
PARENT = ROOT / 'submission/public_repro_20261121'
PARENT_SCORE = ROOT / 'reports/public_repro_20261121/taey0495_gnps_filter/score.json'
PUBLIC = ROOT / 'reports/apex_repro_20261121/public_priority'
BRANCH = 'taey0495_aprior'
TARGET = 'stormseye/casmi26-taey0495-aprior-1122'
PUBLIC_NOTEBOOK_SHA = 'd368b1829f339d6d371698fa8057a9758ddd619401483f26e5802c67d7d004d8'
PUBLIC_CELL_SHA = '235053c0b6cd73fdc9408f79665105bf73b520e1c2cb960d5d2b05f47eb27dca'
TRAIN_SHA = '9423f90ec08b941a9646b535bf0606183e86ff0c5a297978f5a70693d41bcd98'

ATTRIBUTION = """
## APRIOR-only comparison

This notebook starts from the team's scored [Taeyang V2](https://www.kaggle.com/code/taeyangg4/casmi26-lb-0-495-network-fr-p5-tail) reproduction (submission 58652294, public 0.495), retaining its GNPS provenance filter. It applies the APRIOR stage from [goodpjw2008's public V3](https://www.kaggle.com/code/goodpjw2008/enveda-casmi-stack-aprior-uniq-lb-0-498) after the frozen P5 output. The first candidate and candidate membership are held fixed throughout. The visible fast commit runs a small synthetic check in a separate directory.
"""

RUNTIME = r'''
import csv as _ap_csv
import hashlib as _ap_hashlib
import io as _ap_io
import json as _ap_json
import math as _ap_math
import time as _ap_time
from pathlib import Path as _ApPath

# The public protected-leader branch is unreachable when KEEP1 is true.
_AP_PROTECT = False
_ap_recipe = __RECIPE__

def _ap_digest(raw):
    return _ap_hashlib.sha256(raw).hexdigest()

def _ap_file_sha(path):
    with _ApPath(path).open('rb') as handle:
        return _ap_hashlib.file_digest(handle, 'sha256').hexdigest()

def _ap_parse_csv(raw):
    rows = list(_ap_csv.reader(_ap_io.StringIO(raw.decode('utf-8'), newline='')))
    if not rows or rows[0] != ['molecule_id', 'smiles']:
        raise ValueError('APRIOR CSV header differs')
    lists = {}
    for row in rows[1:]:
        if len(row) != 2 or not row[0] or row[0] in lists:
            raise ValueError('APRIOR requires unique ordered query IDs')
        cands = row[1].split(';')
        if not 1 <= len(cands) <= 25 or not all(cands):
            raise ValueError('APRIOR candidate list is invalid')
        lists[row[0]] = cands
    return lists

def _ap_preserves_lists(before, after):
    return (list(before) == list(after)
            and all(before[mid][0] == after[mid][0]
                    and sorted(before[mid]) == sorted(after[mid]) for mid in before))

def _ap_model_receipts(models, info, n_train, trees, *, hidden):
    import lightgbm
    if (info.get('engine') != 'lightgbm' or info.get('train_molecules') != n_train
            or len(models) != len(_AP_OBS) or len(info.get('label_rates', [])) != len(_AP_OBS)
            or any(not 0.0 < rate < 1.0 for rate in info['label_rates'])):
        raise ValueError('APRIOR did not train all required LightGBM models and labels')
    receipts = []
    for adduct, model in zip(_AP_OBS, models):
        if (not isinstance(model, lightgbm.LGBMClassifier)
                or model.get_params()['n_estimators'] != trees
                or model.get_params()['random_state'] != 0 or model.n_features_in_ != 1057
                or list(model.classes_) != [0.0, 1.0]):
            raise ValueError('APRIOR trained model parameters or features differ')
        real_trees = model.booster_.num_trees()
        if (hidden and real_trees != trees) or not 1 <= real_trees <= trees:
            raise ValueError('APRIOR boosting ended early')
        receipts.append(dict(adduct=adduct, trees=real_trees,
                             model_sha256=_ap_digest(model.booster_.model_to_string().encode('utf-8'))))
    return dict(info, lightgbm_version=lightgbm.__version__, models=receipts)

def _ap_canary(work):
    import pandas as pd
    folder = _ApPath(work) / 'aprior_synthetic_canary'
    folder.mkdir()
    path = folder / 'synthetic_train.parquet'
    rows = []
    for i, suffix in enumerate(('O', 'N', 'C(=O)O', 'C#N', 'OC', 'C(=O)N', 'c1ccccc1', 'C(F)F')):
        for chain in range(1, 13):
            smiles = 'C' * chain + suffix
            key = f'synthetic-{i}-{chain}'
            pattern = i + 8 * (chain % 2)
            for j, adduct in enumerate(_AP_OBS):
                if pattern & (1 << j):
                    rows.append(('enveda-180', key, smiles, adduct))
            rows.append(('enveda-180', key, smiles, '[M+NH4]+'))
    pd.DataFrame(rows, columns=['ingest_lib', 'inchikey14', 'normalized_smiles', 'adduct']).to_parquet(path, index=False)
    models, info = ap_train(path, n_train=96, trees=8, seed=0)
    fit = _ap_model_receipts(models, info, 96, 8, hidden=False)
    candidates = ['CC(=O)O', 'CCOC(C)=O', 'OCC(O)CO', 'c1ccccc1O']
    seen = {adduct: index < 2 for index, adduct in enumerate(_AP_OBS)}
    values = ap_loglik(models, _ap_featurizer(), candidates, seen)
    if len(values) != len(candidates) or any(v is None or not _ap_math.isfinite(v) for v in values):
        raise ValueError('Synthetic APRIOR scores are incomplete')
    order = ap_rerank(candidates, values)
    if not _ap_preserves_lists({'fixture': candidates}, {'fixture': order}):
        raise ValueError('Synthetic APRIOR altered first rank or candidate membership')
    if ap_rerank(['first', 'second', 'third'], [-10.0, -20.0, -0.1]) != ['first', 'third', 'second']:
        raise ValueError('APRIOR failed the fixed tail-reordering example')
    return dict(scope='synthetic_only', trained=fit, synthetic_train_sha256=_ap_file_sha(path),
                score_count=len(values), checked_tail_reorder=True,
                competition_training_files_read=False)

def _ap_hidden(work, input_root, competition, before, initial):
    import pandas as pd
    global ap_train, ap_loglik

    train_path = (competition / 'train.parquet').resolve()
    test_path = (competition / 'test.parquet').resolve()
    for name, path in [('train.parquet', train_path), ('test.parquet', test_path)]:
        matches = sorted(input_root.rglob(name), key=lambda p: ('mass-spectra' not in str(p).lower(), len(str(p))))
        if not matches or matches[0].resolve() != path:
            raise ValueError('Original APRIOR selector differs from the Taey official input')
    train_sha = _ap_file_sha(train_path)
    if train_sha != _ap_recipe['official_train_sha256']:
        raise ValueError('Mounted APRIOR training parquet differs from the fixed official snapshot')
    query = pd.read_parquet(test_path, columns=['molecule_id', 'adduct'])
    seen = query.groupby(query['molecule_id'].astype(str))['adduct'].agg(lambda values: set(map(str, values)))
    if set(seen.index) != set(initial):
        raise ValueError('APRIOR test cohort differs from frozen P5')
    eligible = [(mid, cands, {a: a in seen[mid] for a in _AP_OBS})
                for mid, cands in initial.items() if seen[mid].intersection(_AP_TA)]
    if not eligible:
        raise ValueError('APRIOR has no eligible observed adduct patterns')

    original_train, original_score = ap_train, ap_loglik
    training = []
    scored = {}

    def observe_train(path, n_train=_AP_N_TRAIN, trees=_AP_TREES, deadline=None, seed=0):
        if training or _ApPath(path).resolve() != train_path or (n_train, trees, seed) != (60000, 300, 0):
            raise ValueError('APRIOR training input or fixed parameters changed')
        models, info = original_train(path, n_train=n_train, trees=trees, deadline=deadline, seed=seed)
        training.append(_ap_model_receipts(models, info, 60000, 300, hidden=True))
        return models, info

    def observe_score(models, feats, cands, observed):
        mid, expected_list, expected_observed = eligible[len(scored)]
        if cands != expected_list or observed != expected_observed:
            raise ValueError('APRIOR candidate or adduct coverage differs from frozen inputs')
        values = original_score(models, feats, cands, observed)
        if len(values) != len(cands) or any(v is not None and not _ap_math.isfinite(v) for v in values):
            raise ValueError('APRIOR returned incomplete candidate likelihoods')
        if any(v is None and feats(s) is not None for s, v in zip(cands, values)):
            raise ValueError('APRIOR omitted a featurizable candidate')
        scored[mid] = values
        return values

    available = 8.7 * 3600 - (_ap_time.time() - float(globals().get('NB_T0', _ap_time.time())))
    if available < 600:
        raise TimeoutError('Original APRIOR session-time guard leaves insufficient time')
    ap_train, ap_loglik = observe_train, observe_score
    try:
        result = ap_run(str(work), str(input_root), True, enabled=_AP_ON,
                        cap_s=min(_AP_CAP_S, available - 300))
    finally:
        ap_train, ap_loglik = original_train, original_score
    after = (work / 'submission.csv').read_bytes()
    output = _ap_parse_csv(after)
    if (result.get('status') != 'applied' or len(training) != 1
            or list(scored) != [mid for mid, _, _ in eligible]
            or result.get('scored') != len(eligible) or result.get('molecules') != len(initial)
            or result.get('top1_changed') != 0):
        raise RuntimeError('APRIOR did not complete its full ranking path: ' + repr(result))
    if not _ap_preserves_lists(initial, output):
        raise ValueError('APRIOR changed a first candidate or list membership')
    predicted = {mid: ap_rerank(cands, scored[mid]) if mid in scored else cands
                 for mid, cands in initial.items()}
    changed = sum(initial[mid] != output[mid] for mid in initial)
    backup = work / 'submission_pre_aprior.csv'
    if (output != predicted or changed != result.get('changed_lists')
            or (changed and (not backup.is_file() or backup.read_bytes() != before))
            or (not changed and after != before)):
        raise ValueError('APRIOR output does not match the fixed ranking rule')
    n_finite = sum(v is not None for values in scored.values() for v in values)
    if not n_finite:
        raise ValueError('APRIOR produced no finite candidate likelihoods')
    return dict(train_sha256=train_sha, test_sha256=_ap_file_sha(test_path), train=training[0],
                eligible_queries=len(eligible), scored_queries=len(scored),
                skipped_unsupported_queries=len(initial) - len(eligible),
                finite_candidate_likelihoods=n_finite,
                missing_candidate_likelihoods=sum(map(len, scored.values())) - n_finite,
                changed_lists=changed,
                source_audit=result, output_sha256=_ap_digest(after))

def _ap_execute(work, inputs, competition, *, hidden):
    audit = dict(status='failed', branch=_ap_recipe['branch'], version=1,
                 mode='hidden_full' if hidden else 'visible_synthetic_canary',
                 source_cell_sha256=_ap_recipe['upstream_cell_sha256'], aprior_applied=False)
    destination = work / 'aprior_repro_audit.json'
    try:
        before = (work / 'submission.csv').read_bytes()
        initial = _ap_parse_csv(before)
        base = _ap_json.loads((work / 'taey_repro_audit.json').read_text(encoding='utf-8'))
        config = (_AP_ON, _AP_LAM, _AP_GAMMA, _AP_KEEP1, _AP_PROTECT, _AP_N_TRAIN, _AP_TREES)
        if config != (True, .5, 1.5, True, False, 60000, 300):
            raise ValueError('APRIOR release parameters differ')
        if (base.get('status') != 'passed' or bool(PIPELINE_DONE) != hidden
                or base.get('mode') != ('hidden_full' if hidden else 'visible_smoke')
                or base.get('csv_sha256') != _ap_digest(before) or list(initial) != SAMPLE_IDS):
            raise ValueError('APRIOR requires the exact audited Taey P5 output')
        audit.update(input_sha256=_ap_digest(before), parent_audit_sha256=_ap_file_sha(work / 'taey_repro_audit.json'))
        if hidden:
            audit.update(_ap_hidden(work, inputs, competition, before, initial), aprior_applied=True)
        else:
            audit['canary'] = _ap_canary(work)
            if (work / 'submission.csv').read_bytes() != before:
                raise ValueError('APRIOR visible canary changed Taey format output')
            audit['output_sha256'] = _ap_digest(before)
        audit.update(status='passed', checks=dict(frozen_aprior_config=True, parent_p5_exact=True,
                                                 candidate_sets_and_first_ranks_exact=True,
                                                 expected_training_and_scoring_scope=True))
    except BaseException as error:
        audit['exception'] = repr(error)[:1000]
        raise
    finally:
        destination.write_text(_ap_json.dumps(audit, indent=2) + '\n', encoding='utf-8')
'''


def public_definitions():
    notebook = PUBLIC / 'aprior_v3.ipynb'
    archived = PUBLIC / 'aprior_v3_cell_41.py'
    source = text(read(notebook)['cells'][41])
    if (sha(notebook) != PUBLIC_NOTEBOOK_SHA or sha(archived) != PUBLIC_CELL_SHA
            or source.strip() != archived.read_text(encoding='utf-8').strip()):
        raise ValueError('Archived public APRIOR source differs')
    run_dispatch = ast.parse(source).body[-1]
    if not isinstance(run_dispatch, ast.If) or ast.unparse(run_dispatch.test) != "'ROOT' in globals()":
        raise ValueError('Unexpected public APRIOR dispatch')
    return ''.join(source.splitlines(keepends=True)[:run_dispatch.lineno - 1])


def code_cell(source):
    return dict(cell_type='code', source=source, outputs=[], metadata={}, execution_count=None)


def build():
    parent = load_manifest(PARENT / 'manifest.json')['branches'][0]
    verified = local_preflight(load_manifest(PARENT / 'manifest.json'), parent)
    official = read(PARENT_SCORE)
    if (official['submission_ref'], official['status'], official['public_score'], official['branch_sha256']) != (
            58652294, 'COMPLETE', '0.495', branch_sha(parent)):
        raise ValueError('Frozen Taey parent does not match the official 0.495 receipt')
    parent_recipe = read(verified['stage'] / 'recipe.json')
    if sha(ROOT / COMPETITION / 'train.parquet') != TRAIN_SHA:
        raise ValueError('Local official competition train download differs')
    definitions = public_definitions()
    recipe = dict(
        branch=BRANCH, parent_submission=58652294, parent_public_score=.495,
        parent_branch_sha256=branch_sha(parent), parent_notebook_sha256=parent['notebook_sha256'],
        parent_recipe_sha256=sha(verified['stage'] / 'recipe.json'),
        upstream='goodpjw2008/enveda-casmi-stack-aprior-uniq-lb-0-498', upstream_version=3,
        upstream_notebook_sha256=PUBLIC_NOTEBOOK_SHA, upstream_cell_sha256=PUBLIC_CELL_SHA,
        public_definitions_sha256=hashlib.sha256(definitions.encode('utf-8')).hexdigest(),
        official_train_sha256=TRAIN_SHA, gamma=1.5, lambda_=0.5, keep1=True, gate=False, seed=0,
        training_molecules=60000, engine='lightgbm', classifiers=4, trees_per_classifier=300,
        uniq_included=False, gnps_nist_annotated_excluded=117,
        dataset_sources=parent_recipe['dataset_sources'], kernel_sources=parent_recipe['kernel_sources'],
    )
    runtime = RUNTIME.replace('__RECIPE__', repr(recipe))
    book = read(verified['source'])
    original = book['cells'][:]
    suffix = [
        dict(cell_type='markdown', source=ATTRIBUTION, metadata={}),
        code_cell(definitions),
        code_cell(runtime + '\n_ap_execute(ROOT, INPUT, COMP, hidden=bool(IS_RERUN))\n'),
    ]
    book['cells'].extend(suffix)
    for cell in suffix[1:]:
        compile(text(cell), TARGET, 'exec')
    if book['cells'][:len(original)] != original:
        raise ValueError('Frozen official Taey cells changed')
    stage = OUT / BRANCH
    stage.mkdir(parents=True, exist_ok=False)
    REPORT.mkdir(parents=True, exist_ok=True)
    save(stage / 'notebook.ipynb', book)
    save(stage / 'recipe.json', recipe)
    metadata = dict(verified['metadata'], id=TARGET, title='CASMI26 Taey 0495 APRIOR Only 1122')
    save(stage / 'kernel-metadata.json', metadata)
    review = dict(status='passed', version=1, target=TARGET, notebook_sha256=sha(stage / 'notebook.ipynb'),
                  checks=dict(parent_scored_and_unchanged=True, original_p5_audit_retained=True,
                              aprior_functions_match_public_source=True, frozen_training_set=True))
    save(stage / 'static_review.json', review)
    trial_contract = dict(
        name='aprior_repro_audit.json',
        expected_fields=dict(branch=BRANCH, version=1, mode='visible_synthetic_canary',
                             source_cell_sha256=PUBLIC_CELL_SHA, aprior_applied=False),
        required_true_checks=['frozen_aprior_config', 'parent_p5_exact', 'candidate_sets_and_first_ranks_exact',
                              'expected_training_and_scoring_scope'],
    )
    branch = dict(name=BRANCH, target=TARGET, version=1, description='Frozen Taey 0.495 plus APRIOR only',
                  stage_dir=stage.relative_to(ROOT).as_posix(), notebook_sha256=review['notebook_sha256'],
                  metadata_sha256=sha(stage / 'kernel-metadata.json'), validation_mode='smoke',
                  static_review_path=(stage / 'static_review.json').relative_to(ROOT).as_posix(),
                  required_runtime_audits=[*parent['required_runtime_audits'], trial_contract])
    manifest = OUT / 'manifest.json'
    save(manifest, dict(schema_version=1, competition=COMPETITION, batch_id=OUT.name,
                        state_root=REPORT.relative_to(ROOT).as_posix(), max_submissions=1,
                        baseline_public_score=.495, branches=[branch]))
    local_preflight(load_manifest(manifest), branch)
    receipt = dict(status='local_preflight_passed', manifest=manifest.relative_to(ROOT).as_posix(),
                   manifest_sha256=sha(manifest), branch_sha256=branch_sha(branch),
                   notebook_sha256=branch['notebook_sha256'], metadata_sha256=branch['metadata_sha256'],
                   recipe_sha256=sha(stage / 'recipe.json'), builder_sha256=sha(Path(__file__)),
                   cloud_launched=False, competition_submission_performed=False)
    save(REPORT / 'local_preflight.json', receipt)
    print(receipt)


def canary():
    import tempfile

    manifest = load_manifest(OUT / 'manifest.json')
    branch = manifest['branches'][0]
    stage = OUT / BRANCH
    book = read(stage / 'notebook.ipynb')
    runtime = text(book['cells'][-1]).removesuffix('\n_ap_execute(ROOT, INPUT, COMP, hidden=bool(IS_RERUN))\n')
    scope = {'PIPELINE_DONE': False, 'SAMPLE_IDS': ['fixture']}
    exec(compile(text(book['cells'][-2]), 'frozen_aprior_definitions', 'exec'), scope)
    exec(compile(runtime, 'frozen_aprior_runtime', 'exec'), scope)
    control = b'molecule_id,smiles\nfixture,CC(=O)O;CCO;CCOC(C)=O\n'
    with tempfile.TemporaryDirectory(prefix='aprior_probe_', dir=REPORT) as temp:
        work = Path(temp)
        (work / 'submission.csv').write_bytes(control)
        save(work / 'taey_repro_audit.json', dict(status='passed', mode='visible_smoke',
                                                csv_sha256=hashlib.sha256(control).hexdigest()))
        scope['_ap_execute'](work, work, work, hidden=False)
        audit = read(work / 'aprior_repro_audit.json')
        if not observer_valid(audit, branch['required_runtime_audits'][-1]):
            raise ValueError('Synthetic APRIOR canary is incompatible with the dispatch contract')
        if (work / 'submission.csv').read_bytes() != control:
            raise ValueError('Synthetic APRIOR canary changed the parent output bytes')
    save(REPORT / 'local_canary.json', audit)
    print(audit)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--canary', action='store_true')
    (canary if cli.parse_args().canary else build)()
