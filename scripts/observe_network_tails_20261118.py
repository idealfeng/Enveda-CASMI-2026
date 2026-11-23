"""Attach exact-output contribution traces to completed ABC production tails."""
from pathlib import Path
import argparse
import json
import shutil
import sys
import hashlib

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]
from run_network_production_20261117 import validate
from network_followup_audit_20261117 import observe_network

def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def read(path): return json.loads(Path(path).read_text(encoding='utf-8'))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-root', required=True, type=Path)
    args = parser.parse_args()
    run = args.run_root.resolve()
    config, prep = validate(run)
    tails = run / 'tails'
    receipt = read(tails / 'verification.json')
    if receipt['status'] != 'completed_ABC_tail_replay':
        raise ValueError('Complete real tails required before contribution attachment')
    tail_sha = sha(tails / 'verification.json')
    out = run / 'network_contributions'
    out.mkdir(exist_ok=False)
    results = {}
    for arm in ('B', 'C'):
        original = tails / arm
        proof = read(original / 'network_audit.json')
        before = original / 'network_control.csv'
        if sha(before) != proof['control_sha256']:
            raise ValueError('Network input binding differs')
        work = out / (arm + '_replay')
        work.mkdir()
        shutil.copy2(before, work / 'submission.csv')
        observed = observe_network(work, Path(config['work_root']).parent / 'input', out / arm)
        if observed['output_sha256'] != proof['csv_sha256']:
            raise ValueError('Contribution observer output differs from actual production network')
        results[arm] = dict(status='exact_production_network_replay', summary=observed,
                            actual_network_audit_sha256=sha(original / 'network_audit.json'))
    if sha(tails / 'verification.json') != tail_sha:
        raise ValueError('Tail proof changed during observation')
    result = dict(status='completed_exact_network_contribution_traces', arms=results,
                  original_tails_verification_sha256=tail_sha, labels_read=False,
                  efficacy_measured=False, model_reinference=False)
    (out / 'verification.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(dict(status=result['status'], arms=list(results))))

if __name__ == '__main__': main()
