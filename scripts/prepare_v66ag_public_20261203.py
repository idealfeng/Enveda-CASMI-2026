"""Pin the published V66AG dependency versions and small public model artifacts."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from kagglesdk.datasets.types.dataset_api_service import ApiGetDatasetRequest
from kagglesdk.kernels.types.kernels_api_service import ApiListKernelSessionOutputRequest
import requests

from download_public_tri_cloud import fetch_bounded
from kaggle_first_submission import make_api

ROOT = Path(__file__).resolve().parents[1]
AUTHOR_ROOT = ROOT / 'reports/public_high_repro_20261203/sources/josepedrosolano__casmi26-v66ag_v1'
OUTPUT = ROOT / 'reports/public_high_submit_20261203/v66ag_provenance'
FILES = ('analog_core.py', 'analog_fpnet.py', 'analog_gen.py', 'frag_rescore.py', 'analog_ranker3.txt')


def dataset(ref):
    request = ApiGetDatasetRequest()
    request.owner_slug, request.dataset_slug = ref.split('/')
    with make_api().build_kaggle_client() as client:
        data = client.datasets.dataset_api_client.get_dataset(request)
    published = [v.to_dict() for v in data.versions or []]
    pins = [v for v in published if str(v.get('creationDate', '')) < '2026-11-30T14:12:38.846Z']
    if data.is_private or not pins:
        raise ValueError(f'Attachment has no public version at original run time: {ref}')
    pin = max(pins, key=lambda v: v['versionNumber'])
    return dict(ref=ref, version=pin['versionNumber'], historical_version_candidates=pins,
                current_version=data.current_version_number, observed_public=True)


def artifacts():
    api = make_api()
    request = ApiListKernelSessionOutputRequest()
    request.user_name, request.kernel_slug = 'josepedrosolano', 'casmi26-v66ag'
    request.version_label = api._kernel_version_label('1')
    request.page_size = 100
    with api.build_kaggle_client() as client:
        listing = client.kernels.kernels_api_client.list_kernel_session_output(request)
    urls = {item.file_name: item.url for item in listing.files or []}
    fetched = {}
    for filename in FILES:
        raw = fetch_bounded(urls[f'analog_src/{filename}'], 3 << 20, requests)
        (OUTPUT / filename).write_bytes(raw)
        fetched[filename] = dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
    return fetched


def main():
    metadata = json.loads((AUTHOR_ROOT / 'metadata.json').read_text(encoding='utf-8'))
    public = [ref for ref in metadata['datasetDataSources'] if ref]
    OUTPUT.mkdir(parents=True, exist_ok=False)
    with ThreadPoolExecutor(max_workers=4) as pool:
        analog = pool.submit(artifacts)
        version_records = list(pool.map(dataset, public))
        records = analog.result()
    receipt = dict(checked_at_utc=datetime.now(timezone.utc).isoformat(), source=metadata['ref'],
                   source_version=1, source_sha256=metadata['source_sha256'], artifacts=records,
                   public_datasets=version_records,
                   dataset_version_binding='Most recent public release predating the source V1 run; original mount numeric versions are not exposed by GetKernel.',
                   source_versioned_outputs=True, no_cloud_writes=True)
    (OUTPUT / 'receipt.json').write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8')
    print('Pinned', len(version_records), 'public dependencies and read', len(records), 'author artifacts')


if __name__ == '__main__':
    main()
