"""Read-only evaluator rejection checks, using real artifacts when available.

No synthetic completed production receipts are created. The tamper cases inject
one observed SHA mismatch in memory and never edit evidence or parse labels.
"""
from pathlib import Path
from datetime import datetime, timezone
import argparse
import importlib.util
import json
import sys
import traceback

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
EVALUATOR = ROOT / 'scripts/evaluate_network_followup_20261117.py'


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def inside(path):
    path = Path(path).resolve()
    if not path.is_relative_to(ROOT):
        raise ValueError('Keep check evidence in D workspace')
    return path


def exercise(evaluator, run, graph, out, truth, fault_path=None):
    state = dict(fault_injected=False, truth_parser_calls=0)
    original_sha, original_rows, original_argv = evaluator.sha, evaluator.csv_rows, sys.argv

    def sha(path):
        if fault_path is not None and Path(path).resolve() == fault_path:
            state['fault_injected'] = True
            actual = original_sha(path)
            return ('0' if actual[0] != '0' else '1') + actual[1:]
        return original_sha(path)

    def rows(path):
        if Path(path).resolve() == truth:
            state['truth_parser_calls'] += 1
            raise AssertionError('A negative-gate case reached truth parsing')
        return original_rows(path)

    evaluator.sha, evaluator.csv_rows = sha, rows
    sys.argv = [str(EVALUATOR), '--run-root', str(run), '--graph-root', str(graph),
                '--out', str(out), '--allow-canary']
    try:
        evaluator.main()
    except Exception as error:
        return dict(exception=type(error).__name__, message=str(error), **state)
    finally:
        evaluator.sha, evaluator.csv_rows, sys.argv = original_sha, original_rows, original_argv
    return dict(exception=None, message='Evaluator unexpectedly accepted the negative case', **state)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-root', required=True, type=Path)
    parser.add_argument('--graph-root', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    run, graph, out = map(inside, (args.run_root, args.graph_root, args.out))
    out.mkdir(parents=True, exist_ok=False)
    spec = importlib.util.spec_from_file_location('_actual_network_evaluator_negative_checks', EVALUATOR)
    evaluator = importlib.util.module_from_spec(spec); spec.loader.exec_module(evaluator)
    config = read(run / 'configuration.json')
    truth = Path(config['truth_control_file']).resolve()
    proof_path, tail_path = run / 'verification.json', run / 'tails/verification.json'
    proof = read(proof_path) if proof_path.is_file() else {}
    complete = proof.get('status') in ('completed_shared_head', 'completed_original0488_full_csv')
    cases = {}
    if not complete:
        row = exercise(evaluator, run, graph, out / 'must_not_evaluate_incomplete', truth)
        expected_missing_proof = (not proof_path.is_file() and row['exception'] == 'FileNotFoundError'
                                  and 'verification.json' in row['message'])
        expected_bad_status = (row['exception'] == 'ValueError'
                               and row['message'] == 'Real production completion is required')
        row['status'] = 'passed_rejection' if (expected_missing_proof or expected_bad_status) and row['truth_parser_calls'] == 0 else 'failed_check'
        cases['incomplete_production'] = row
    else:
        cases['incomplete_production'] = dict(status='not_run', reason='The supplied real run has already completed; no receipt is removed or falsified.')
    tails_ready = complete and tail_path.is_file() and read(tail_path).get('status') == 'completed_ABC_tail_replay'
    if not tails_ready:
        for name in ('changed_CSV_SHA', 'changed_isolation_SHA'):
            cases[name] = dict(status='deferred', reason='Requires real completed shared production and ABC tails; no synthetic passing chain is manufactured.')
    else:
        targets = {
            'changed_CSV_SHA': (run / 'tails/A/submission.csv', 'Binding differs: A CSV'),
            'changed_isolation_SHA': (Path(config['work_root']) / 'validation_e2_reference_audit.json',
                                      'Binding differs: shared reference isolation validation_e2_reference_audit.json'),
        }
        for name, (path, expected_message) in targets.items():
            row = exercise(evaluator, run, graph, out / ('must_not_evaluate_' + name), truth, path.resolve())
            row['status'] = 'passed_rejection' if row['exception'] == 'ValueError' and row['message'] == expected_message and row['fault_injected'] and row['truth_parser_calls'] == 0 else 'failed_check'
            row['fault_scope'] = 'One in-memory observed hash is changed; source bytes and receipts are unchanged.'
            cases[name] = row
    failed = [name for name, row in cases.items() if row['status'] == 'failed_check']
    report = dict(status='failed' if failed else ('partial_checks_deferred' if not tails_ready else 'passed_negative_rejections'),
                  checked_at_utc=datetime.now(timezone.utc).isoformat(), cases=cases,
                  failed_cases=failed, evaluator_sha256=evaluator.sha(EVALUATOR),
                  run_root=str(run), real_production_or_model_executed=False,
                  positive_full_chain_claim=False, actual_artifacts_edited=False,
                  truth_labels_parsed=False, note='Hashing declared truth bytes for frozen provenance is allowed; interpreting truth rows is blocked in every case.')
    (out / 'verification.json').write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
