"""Resolve exact public dataset mounts from Kaggle's official download redirects."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from requests import HTTPError
from kaggle_batch import ROOT, read, save
from kaggle_first_submission import make_api
from kagglesdk.datasets.types.dataset_api_service import ApiDownloadDatasetRequest
from kagglesdk.kernels.types.kernels_api_service import ApiListKernelSessionOutputRequest


SOURCE = ROOT / 'reports/public_high_repro_20261203/sources/kozykappa__casmi26-lb-0-521-isomer-fusion-as355_v2'
OLD = ROOT / 'submission/vt_public_pair_20261125/vt_original/kernel-metadata.json'
DESTINATION = ROOT / 'reports/public_high_submit_20261203/as355_mount_pins.json'


def resolve_dataset(pin):
    owner, slug, version = pin.split('/')
    request = ApiDownloadDatasetRequest()
    request.owner_slug, request.dataset_slug, request.dataset_version_number = owner, slug, int(version)
    api = make_api()
    try:
        with api.build_kaggle_client() as client:
            result = client.datasets.dataset_api_client.download_dataset(request)
    except HTTPError:
        # Some mounts expose only individual files for this endpoint.
        files = api.dataset_list_files(pin, page_size=20).files or []
        if not files:
            return {'pin': pin, 'error': 'no_download_redirect_or_files'}
        request.file_name = files[0].name
        try:
            with api.build_kaggle_client() as client:
                result = client.datasets.dataset_api_client.download_dataset(request)
        except HTTPError as error:
            return {'pin': pin, 'error': 'file_download_redirect_failed', 'http_status': error.response.status_code}
    # Only read the redirect metadata; a signed URL or archive isn't persisted or requested.
    path = unquote(urlsplit(result.url).path)
    match = re.search(r'/(?:kaggle-data-sets|kagglesdsdata/datasets)/(\d+)/(\d+)/', path)
    if match is None:
        return {'pin': pin, 'error': 'redirect_without_dataset_version_id'}
    return {'pin': pin, 'dataset_id': int(match[1]), 'source_id': int(match[2])}


def resolve_kernel(pin):
    owner, slug, version = pin.split('/')
    request = ApiListKernelSessionOutputRequest()
    api = make_api()
    request.user_name, request.kernel_slug = owner, slug
    request.version_label = api._kernel_version_label(version)
    request.page_size = 100
    with api.build_kaggle_client() as client:
        response = client.kernels.kernels_api_client.list_kernel_session_output(request)
    kernel_version_ids = set()
    for file in response.files or []:
        path = urlsplit(file.url).path
        match = re.search(r'/kf/(\d+)/', path)
        if match:
            kernel_version_ids.add(int(match[1]))
    return {'pin': pin, 'file_count': len(response.files or []), 'kernel_version_ids': sorted(kernel_version_ids)}


def main():
    metadata = read(OLD)
    source = read(SOURCE / 'source.ipynb')['metadata']['kaggle']['dataSources']
    refs = {item.rsplit('/', 1)[0]: item for item in [*metadata['dataset_sources'], 'ishankarnick/casmi26-vtpid/1']}
    upstream = read(SOURCE / 'metadata.json')
    ordered = [refs[ref] for ref in upstream['datasetDataSources']]
    expected = {row['sourceId'] for row in source if row['sourceType'] == 'datasetVersion'}
    with ThreadPoolExecutor(max_workers=5) as executor:
        datasets = list(executor.map(resolve_dataset, ordered))
    resolved = {row['source_id'] for row in datasets if 'source_id' in row}
    kernels = [resolve_kernel(pin) for pin in metadata['kernel_sources']]
    expected_kernel_ids = {row['sourceId'] for row in source if row['sourceType'] == 'kernelVersion'}
    resolved_kernel_ids = {value for kernel in kernels for value in kernel['kernel_version_ids']}
    result = {'checked_at_utc': datetime.now(timezone.utc).isoformat(), 'source': upstream['ref'],
              'source_version': upstream['currentVersionNumber'], 'dataset_ids_exact': expected == resolved,
              'unresolved_author_ids': sorted(expected - resolved), 'different_resolved_ids': sorted(resolved - expected),
              'datasets': datasets, 'kernels': kernels, 'kernel_ids_exact': expected_kernel_ids == resolved_kernel_ids,
              'original_source_ids': source, 'read_only': True}
    if DESTINATION.exists():
        raise FileExistsError(DESTINATION)
    save(DESTINATION, result)
    print('Dataset IDs:', 'exact' if expected == resolved else result['unresolved_author_ids'],
          'Kernel output inventory:', kernels)


if __name__ == '__main__':
    main()
