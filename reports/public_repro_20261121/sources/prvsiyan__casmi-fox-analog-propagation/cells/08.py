%%writefile foxnet/outside.py
"""Stage S4, outside candidates: structures the frozen pipeline looked at but did not list.

The frozen 0.465 pipeline records its intermediate channels in e004_candidate_inputs.json: the
fusion overflow, the Engine 2 list, the Engine 1 tail and the PubChem list. For every processed
molecule we walk those four channels in turn, one depth at a time (all rank-1 entries first, then
rank 2, ...), and keep a structure when its scorer identity (the frozen notebook's own
`metric_identity`, executed from the pinned source) is not yet used by the molecule. At most 20
are kept per molecule and at most 30 identity look-ups are spent on it. The rows follow the
evidence schema the neural scorer reads; their baseline_rank (26, 27, ...) only fixes their order.

The file is read by the neural scorer (second model only), the fragment check (S5) and the final
layer's outsider fill (S8).

Idea reimplemented: outsiders.py by Roman Rozen, as used in
taeyangg4/casmi26-lb-0-495-network-fr-p5-tail (notebook code under Apache 2.0).
Reimplemented for the Fox notebook (prvsiyan).

This file is self-contained (stdlib + pandas) so the stage can copy it next to the frozen
notebook and run it in its own process:
    python fox_outside.py <frozen.ipynb> <root> <evidence.parquet> <out.parquet> [per_molecule] [max_checks]
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Callable, Iterator, List, Optional, Tuple

OUTSIDE_COLUMNS = ['molecule_id', 'smiles', 'metric_key', 'source', 'source_rank', 'baseline_rank', 'processed']
CHANNEL_ORDER = ('fusion_overflow', 'engine2', 'main_tail', 'pubchem')
FILLER = 'CCO'          # the frozen pipeline's placeholder SMILES, never a real candidate
FIRST_OUTSIDE_RANK = 25


def frozen_identity(notebook: Path | str) -> Callable[[str], Optional[tuple]]:
    """Execute the one pinned-notebook cell that defines metric_identity and return that function."""
    cells = json.loads(Path(notebook).read_text())['cells']
    sources = [''.join(c['source']) for c in cells if c['cell_type'] == 'code']
    matches = [s for s in sources if 'def metric_identity' in s]
    if len(matches) != 1:
        raise AssertionError(f'expected one metric_identity cell in the frozen notebook, found {len(matches)}')
    namespace = {'__name__': 'fox_frozen_identity'}
    exec(compile(matches[0], 'fox_frozen_identity', 'exec'), namespace)
    return namespace['metric_identity']


def channels_for(payload: dict, mid: str) -> List[Tuple[str, list]]:
    """The four recorded channels of one molecule, in walking order (missing ones are empty)."""
    engine2 = payload.get('engine2', {}).get(mid) or {}
    pubchem = payload.get('pubchem', {}).get(mid) or {}
    lists = {
        'fusion_overflow': payload.get('fusion_overflow', {}).get(mid) or [],
        'engine2': engine2.get('smiles') or [],
        'main_tail': payload.get('base_tail', {}).get(mid) or [],
        'pubchem': pubchem.get('pc') or [],
    }
    return [(name, list(lists[name])) for name in CHANNEL_ORDER]


def interleave(channels: List[Tuple[str, list]]) -> Iterator[Tuple[str, int, object]]:
    """Yield (channel, 1-based depth, entry): every channel's first entry, then every second, ..."""
    deepest = max((len(entries) for _, entries in channels), default=0)
    for depth in range(deepest):
        for name, entries in channels:
            if depth < len(entries):
                yield name, depth + 1, entries[depth]


def pick_for_molecule(mid: str, listed: List[str], used_keys: set, channels, identity,
                      limit: int, max_checks: int) -> list:
    """Outside candidates of one molecule as evidence rows (see the module docstring for the rule)."""
    already = set(listed)
    used = set(used_keys)
    rows, looked_up = [], 0
    for name, depth, entry in interleave(channels):
        if len(rows) >= limit or looked_up >= max_checks:
            break
        smi = str(entry).strip()
        if not smi or smi == FILLER or smi in already:
            continue
        already.add(smi)
        looked_up += 1
        ident = identity(smi)
        if ident is None or ident[0] in used:
            continue
        used.add(ident[0])
        rows.append((mid, smi, ident[0], name, depth, FIRST_OUTSIDE_RANK + len(rows) + 1, True))
    return rows


def gather_outsiders(payload: dict, evidence, identity, limit: int = 20, max_checks: int = 30):
    """All outside candidates as a DataFrame with OUTSIDE_COLUMNS (processed molecules only)."""
    import pandas as pd
    records = []
    processed = evidence[evidence['processed'].astype(bool)]
    recorded = payload.get('prefusion', {})
    for mid, part in processed.groupby('molecule_id', sort=False):
        mid = str(mid)
        if mid not in recorded:
            continue
        listed = part.sort_values('baseline_rank', kind='stable')['smiles'].astype(str).tolist()
        keys = {k for k in part['metric_key'].tolist() if isinstance(k, str) and k}
        records.extend(pick_for_molecule(mid, listed, keys, channels_for(payload, mid), identity,
                                         limit, max_checks))
    return pd.DataFrame(records, columns=OUTSIDE_COLUMNS)


def run_outside_collection(runner, script: Path | str, frozen: Path | str, root: Path | str,
                           limit: int = 20, log_name: str = 'outsiders.log') -> int:
    """Parent side: run the collection in its own process; return the number of rows written."""
    import pandas as pd
    root = Path(root)
    out = root / 'outsider_evidence.parquet'
    runner.run([sys.executable, script, frozen, root, root / 'frozen_candidate_evidence.parquet', out, limit],
               root / log_name, 'Outside candidates: collect')
    return len(pd.read_parquet(out))


def main(argv: List[str]) -> int:
    import pandas as pd
    frozen, root, evidence_path, out = argv[:4]
    limit = int(argv[4]) if len(argv) > 4 else 12
    max_checks = int(argv[5]) if len(argv) > 5 else 30
    started = time.time()
    identity = frozen_identity(frozen)
    payload = json.loads((Path(root) / 'e004_candidate_inputs.json').read_text())
    table = gather_outsiders(payload, pd.read_parquet(evidence_path), identity, limit, max_checks)
    table.to_parquet(out, index=False)
    per_source = table['source'].value_counts().to_dict() if len(table) else {}
    print(f'OUTSIDE CANDIDATES rows={len(table)} molecules={table["molecule_id"].nunique()} '
          f'by_source={json.dumps(per_source)} seconds={time.time() - started:.0f}', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))