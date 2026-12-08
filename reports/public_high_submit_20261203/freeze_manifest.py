"""Bind the four requested public-source reproductions to a fixed Kaggle batch."""

import argparse
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import kaggle_batch as batch


ROUND = HERE.name
STAGE = ROOT / 'submission' / ROUND
BRANCHES = ('as355_v2', 'gli_v1', 'h1n1_v6', 'v66ag_v1')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--branches', nargs='+', choices=BRANCHES, default=BRANCHES)
    parser.add_argument('--output', type=Path, default=STAGE / 'manifest.json')
    args = parser.parse_args()
    selected = tuple(dict.fromkeys(args.branches))
    path = batch.inside(args.output)
    if path.exists():
        raise FileExistsError('Preserve the frozen manifest')
    manifest = dict(schema_version=1, competition=batch.COMPETITION, batch_id=ROUND,
                    state_root=HERE.relative_to(ROOT).as_posix(), max_submissions=len(BRANCHES),
                    baseline_public_score=0.511, branches=[])
    for name in selected:
        folder = STAGE / name
        branch = batch.read(folder / 'branch.json')
        if branch['name'] != name or (ROOT / branch['stage_dir']).resolve() != folder.resolve():
            raise ValueError(f'Different branch or stage directory: {name}')
        batch.local_preflight(manifest, branch)
        manifest['branches'].append(branch)
    batch.claim(path, manifest)
    batch.load_manifest(path)
    print(batch.sha(path), ', '.join(selected))


if __name__ == '__main__':
    main()
