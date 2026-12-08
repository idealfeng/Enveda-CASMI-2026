"""Fetch the missing V1 VT structure-to-parent index by its frozen Kaggle version."""

import hashlib
import json
from pathlib import Path
import sys
from urllib.parse import unquote, urlsplit

import numpy as np
import requests

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from kaggle_first_submission import make_api
from kagglesdk.datasets.types.dataset_api_service import ApiDownloadDatasetRequest


OUTPUT = ROOT / 'runs/fusion_an2_20261204/assets/vtpid/vt_pid.npy'
VERSION_ID = 22924944
EXPECTED_BYTES = 190809696
TIER = ROOT / 'runs/vt_preflight_20261125/assets/vt0/vt_mass.npy'


def main():
    request = ApiDownloadDatasetRequest()
    request.owner_slug, request.dataset_slug = 'ishankarnick', 'casmi26-vtpid'
    request.file_name, request.dataset_version_number = OUTPUT.name, 1
    api = make_api()
    with api.build_kaggle_client() as client:
        url = client.datasets.dataset_api_client.download_dataset(request).url
    location = unquote(urlsplit(url).path)
    if f'/{VERSION_ID}/' not in location or not location.endswith('/' + OUTPUT.name):
        raise ValueError('Different bound Kaggle file version')
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT)
    part = OUTPUT.with_suffix('.npy.part')
    digest, size = hashlib.sha256(), 0
    with requests.get(url, stream=True, timeout=(15, 40)) as response, part.open('xb') as out:
        response.raise_for_status()
        for data in response.iter_content(4 << 20):
            size += len(data)
            if size > EXPECTED_BYTES:
                raise ValueError('VT parent index exceeds approved byte count')
            digest.update(data)
            out.write(data)
    if size != EXPECTED_BYTES:
        raise ValueError('VT parent index is incomplete')
    parent = np.load(part, mmap_mode='r', allow_pickle=False)
    mass = np.load(TIER, mmap_mode='r', allow_pickle=False)
    if parent.ndim != 1 or parent.shape != mass.shape or parent.dtype.kind not in 'iu':
        raise ValueError('Parent index and frozen VT tier do not align')
    shape, dtype = list(parent.shape), str(parent.dtype)
    del parent, mass
    part.rename(OUTPUT)
    receipt = dict(source='ishankarnick/casmi26-vtpid/1', kaggle_version_id=VERSION_ID,
                   path=OUTPUT.relative_to(ROOT).as_posix(), bytes=size, sha256=digest.hexdigest(),
                   rows=shape[0], dtype=dtype, read_only_kaggle=True, signed_url_saved=False)
    (HERE / 'vt_parent_asset.json').write_text(json.dumps(receipt, indent=2), encoding='utf-8')
    print(json.dumps(receipt), flush=True)


if __name__ == '__main__':
    main()
