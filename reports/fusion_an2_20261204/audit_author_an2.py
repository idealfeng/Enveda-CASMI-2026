"""Check the frozen hidden AN2 policy on same-run public AS355 visible artifacts."""

from collections import Counter
import argparse
import csv
import hashlib
import json
from pathlib import Path

from an2 import replay


HERE = Path(__file__).resolve().parent
AUTHOR = HERE / 'author_tapes/as355'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(out):
    receipt = read(AUTHOR / 'receipt.json')
    for name, pins in receipt['files'].items():
        if sha(AUTHOR / name) != pins['sha256']:
            raise ValueError(f'Public tape hash changed: {name}')
    with (AUTHOR / 'submission_pre_icegl2.csv').open(encoding='utf-8', newline='') as f:
        original = {row['molecule_id']: row['smiles'] for row in csv.DictReader(f)}
    analog = read(AUTHOR / 'analog_cands.json')
    active = set(read(AUTHOR / 'vt_lists.json'))
    ice_mids = {item['mid'] for item in read(AUTHOR / 'ice_work/ice_in.json')}
    if not active or active != ice_mids or not active <= original.keys():
        raise ValueError('Unable to bind the real visible shortlist rows')
    mixed = replay(original, analog)
    live_slice = replay({m: s for m, s in original.items() if m in active}, analog)
    gli_dir = HERE / 'author_tapes/gli'
    gli_receipt = read(gli_dir / 'receipt.json')
    gli_path = gli_dir / 'analog_cands.json'
    if sha(gli_path) != gli_receipt['files'][gli_path.name]['sha256']:
        raise ValueError('GLI Analog SMILES tape changed')
    gli = read(gli_path)
    # Link only molecules whose entire candidate score maps and direct scores match exactly.
    linked = {mid: dict(item, smiles=gli[mid]['smiles']) for mid, item in analog.items()
              if mid in gli and item['direct'] == gli[mid]['direct']
              and item['cands'] == gli[mid]['cands'] and gli[mid].get('smiles')}
    linked_full = replay(original, linked)
    linked_scored = replay({m: s for m, s in original.items() if m in active}, linked)
    out.mkdir(exist_ok=False)

    def export(result, name):
        for arm in ('a', 'b', 'a0', 'b0'):
            with (out / f'{name}_{arm}.csv').open('x', encoding='utf-8', newline='') as f:
                writer = csv.writer(f)
                writer.writerow(['molecule_id', 'smiles'])
                writer.writerows(getattr(result, arm).items())

    export(live_slice, 'actual_pipeline_rows')
    export(mixed, 'mixed_sample')
    export(linked_full, 'mixed_concordant_sidecar')
    export(linked_scored, 'active_concordant_sidecar')
    summary = {}
    for name, result, used_analog in [('actual_pipeline_rows', live_slice, analog), ('mixed_sample', mixed, analog),
                                      ('mixed_concordant_sidecar', linked_full, linked),
                                      ('active_concordant_sidecar', linked_scored, linked)]:
        ids = list(result.a)
        changed = {m for m in ids if result.b[m] != result.a[m]}
        safe = {m for m in ids if result.b0[m] != result.a0[m]}
        if any(result.a[m].split(';')[0] != result.b[m].split(';')[0] for m in changed):
            raise ValueError('Rank-2 insertion moved the parent leader')
        summary[name] = dict(rows=len(ids), rows_with_analog=sum(m in used_analog for m in ids),
            independently_active_rows=len(active.intersection(ids)), raw_changed=len(changed),
            metric_key_control_changed=len(safe), changed_active_rows=len(changed.intersection(active)),
            raw_length_change=dict(Counter(len(result.b[m].split(';'))-len(result.a[m].split(';'))
                                         for m in changed)),
            source_audit=result.summary)
    (out / 'results.json').write_text(json.dumps(dict(status='mechanical_visible_replay_only', summary=summary,
        author_script_version_id=receipt['script_version_id'], parent_tape_sha256=sha(AUTHOR / 'receipt.json'),
        linked_sidecar=dict(exact_matching_rows=len(linked), excluded_rows=len(analog) - len(linked),
                            gli_script_version_id=gli_receipt['script_version_id'], smiles_tape_sha256=sha(gli_path),
                            cross_notebook_smiles_only=True),
        files={x.name: sha(x) for x in out.glob('*.csv')}, labels_read=False,
        full_independent_as355_ab_executed=False), indent=2), encoding='utf-8')
    print(json.dumps(summary), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=HERE / 'author_an2_concordant')
    main(parser.parse_args().output)
