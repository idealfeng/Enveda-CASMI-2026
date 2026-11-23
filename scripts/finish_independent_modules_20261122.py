"""Complete and track the two authorized, already launched Kaggle trials."""

import argparse
import json
import logging
import os
from time import monotonic, sleep

import kaggle_batch as batch


WORK = batch.ROOT / 'reports/independent_modules_20261122'
MANIFESTS = (
    ('submission/aprior_repro_20261122/manifest.json',
     'bf3c1bd4dce41c0be6b9e03906b7820abde1791a377b7d1d79730a6b08b104ff'),
    ('submission/p5_site_repro_20261122/manifest.json',
     'c21dc6563f2006d950e6b9d7ce3fa8a464ef9b00b70225412d25b892dbd339b8'),
)
END_STATES = {'COMPLETE', 'ERROR', 'CANCELED', 'CANCELLED'}
INTERVAL_SECONDS = 45
MAX_SECONDS = 43200


def branches():
    trial = []
    for name, pin in MANIFESTS:
        path = batch.ROOT / name
        if batch.sha(path) != pin:
            raise ValueError(f'Frozen manifest differs: {name}')
        manifest = batch.load_manifest(path)
        [branch] = manifest['branches']
        if manifest['max_submissions'] != 1:
            raise ValueError('Expected one submission per frozen trial')
        batch.local_preflight(manifest, branch)
        cloud = batch.bound_receipt(manifest, branch, 'cloud.json')
        if cloud['status'] not in ('run_requested', 'run_requested_reconciled_by_source'):
            raise ValueError(f'Expected a bound existing run: {branch["target"]}')
        trial.append((path, pin, manifest, branch))
    return trial


def advance(manifest, branch, api):
    folder = batch.branch_state(manifest, branch)
    if not (folder / 'submission.json').is_file():
        binding = batch.live_binding(manifest, branch, api=api)
        status = binding['session_status']
        if binding['failure_message_present'] or status in END_STATES - {'COMPLETE'}:
            return dict(status='visible_run_failed', session_status=status, terminal=True)
        if status != 'COMPLETE':
            return dict(status='waiting_for_visible_run', session_status=status, terminal=False)
        if not (folder / 'output_audit.json').is_file():
            audit = batch.audit_outputs(manifest, branch, api=api)
            if audit['status'] != 'passed':
                return dict(status='visible_audit_failed', terminal=True)
        batch.audited_local(manifest, branch)
        accepted = batch.submit(manifest, branch, api=api)
        if accepted['status'] != 'accepted':
            return dict(status='submission_claimed_readback_pending',
                        submission_claim_status=accepted['status'], terminal=False)
    score = batch.poll_submission(manifest, branch, api=api)
    return dict(status='official_readback', official_status=score['status'],
                submission_ref=score['submission_ref'], public_score=score['public_score'],
                error_description_present=score['error_description_present'],
                terminal=score['status'] in END_STATES)


def run(trial):
    receipt = WORK / 'dispatch_status.json'
    lock = WORK / 'dispatcher.lock'
    state = dict(status='watching', started_at_utc=batch.now(), pid=os.getpid(),
                 scope='two_frozen_logged_private_notebooks', branches={})
    batch.claim(lock, state)
    started = monotonic()
    try:
        api = batch.make_api()
        while monotonic() - started < MAX_SECONDS:
            for path, pin, manifest, branch in trial:
                name = branch['name']
                previous = state['branches'].get(name, {})
                if previous.get('terminal'):
                    continue
                try:
                    if batch.sha(path) != pin:
                        raise ValueError('Frozen manifest changed')
                    row = advance(manifest, branch, api)
                except ValueError as error:
                    row = dict(status='invalid_receipt', terminal=True, **batch.safe_error(error))
                except Exception as error:
                    errors = previous.get('consecutive_errors', 0) + 1
                    row = dict(status='advance_error', consecutive_errors=errors, terminal=errors >= 10,
                               **batch.safe_error(error))
                state['branches'][name] = dict(checked_at_utc=batch.now(), **row)
                batch.save(receipt, state)
            if all(row['terminal'] for row in state['branches'].values()):
                state['status'] = 'finished'
                break
            sleep(INTERVAL_SECONDS)
        else:
            state['status'] = 'monitoring_window_elapsed'
    except BaseException as error:
        state.update(status='stopped', **batch.safe_error(error))
        raise
    finally:
        state['updated_at_utc'] = batch.now()
        batch.save(receipt, state)
        lock.unlink(missing_ok=True)
    return state


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--watch', action='store_true')
    args = parser.parse_args()
    for key, relative in [('TEMP', '.cache/tmp'), ('TMP', '.cache/tmp')]:
        directory = batch.ROOT / relative
        directory.mkdir(parents=True, exist_ok=True)
        os.environ[key] = str(directory)
    logging.disable(logging.CRITICAL)
    frozen = branches()
    result = run(frozen) if args.watch else {
        'status': 'frozen_private_runs_verified',
        'branches': [branch['name'] for _, _, _, branch in frozen],
    }
    print(json.dumps(result, indent=2))
