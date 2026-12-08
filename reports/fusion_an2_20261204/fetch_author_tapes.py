"""Capture versioned public candidate tapes for AN2 mechanical replay."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

import requests

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from download_public_tri_cloud import destination_for, fetch_bounded, retry_read
from kaggle_first_submission import make_api
from kagglesdk.kernels.types.kernels_api_service import ApiListKernelSessionOutputRequest


BRANCHES = {
    'as355': ('kozykappa/casmi26-lb-0-521-isomer-fusion-as355', '2', 377460644),
    'gli': ('koushikrudra/lb-0-521-casmi-overlay-gli', '1', None),
}
FILES = {'analog_cands.json', 'analog_audit.csv', 'vt_lists.json', 'submission_before_vt.csv',
         'submission_pre_icegl2.csv', 'submission.csv', 'evidence-diagnostics.json', 'aprior_audit.json',
         'npx_audit.json', 'npf_audit.json', 'gl_work/gl_in.json', 'ice_work/ice_in.json',
         'gl_work/gl_out.json', 'ice_work/ice_out.json', 'gl_work/gl_out.json.meta.json',
         'ice_work/ice_out.json.meta.json', 'submission_pre_an2.csv', 'an2_audit.json'}


def capture(item):
    branch, (ref, version, expected_id) = item
    dest = HERE / 'author_tapes' / branch
    dest.mkdir(parents=True, exist_ok=False)
    api = make_api()
    owner, slug = ref.split('/')
    paths, ids, token, seen = {}, set(), '', set()
    with api.build_kaggle_client() as client:
        for _ in range(35):
            arg = ApiListKernelSessionOutputRequest()
            arg.user_name, arg.kernel_slug, arg.page_size = owner, slug, 100
            arg.version_label = api._kernel_version_label(version)
            if token:
                arg.page_token = token
            listing = retry_read(lambda: client.kernels.kernels_api_client.list_kernel_session_output(arg), requests)
            for row in listing.files or []:
                name = row.file_name
                if name in paths:
                    raise ValueError('Duplicated output path')
                paths[name] = row.url
                match = re.search(r'/kf/(\d+)/', urlsplit(row.url).path)
                if match:
                    ids.add(int(match[1]))
            token = listing.next_page_token or ''
            if not token:
                break
            if token in seen:
                raise ValueError('Repeated pagination cursor')
            seen.add(token)
        else:
            raise RuntimeError('Output listing page bound exceeded')
    if len(ids) != 1 or expected_id is not None and ids != {expected_id}:
        raise ValueError('Published source version binding changed')
    wanted = FILES | {n for n in paths if '/' not in n and ('an2' in n.lower() or 'pre_analog' in n.lower())
                      and (n.endswith('.json') or n.endswith('.csv'))}
    archives = {}
    for name in sorted(wanted & paths.keys()):
        limit = 16 << 20 if name.endswith('_in.json') or name in ('analog_cands.json', 'vt_lists.json') else 2 << 20
        raw = retry_read(lambda: fetch_bounded(paths[name], limit, requests), requests)
        path = destination_for(dest, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        archives[name] = dict(sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw))
    record = dict(ref=ref, version=version, script_version_id=ids.pop(),
                  checked_at_utc=datetime.now(timezone.utc).isoformat(), inventory_size=len(paths),
                  published_fit_names=sorted(n for n in paths if re.search(r'(aprior|npf|npx).*(model|fit|joblib|pkl)', n, re.I)),
                  relevant_output_names=sorted(n for n in paths if n in wanted or 'analog' in n.lower() and n.endswith('.json')),
                  files=archives, read_only=True, signed_urls_saved=False, labels_or_np_panel_downloaded=False)
    (dest / 'receipt.json').write_text(json.dumps(record, indent=2), encoding='utf-8')
    return branch, record['inventory_size'], sorted(archives)


if __name__ == '__main__':
    with ThreadPoolExecutor(max_workers=2) as pool:
        for result in pool.map(capture, BRANCHES.items()):
            print(result, flush=True)
