import csv
from collections import defaultdict
import pyarrow as pa
import pyarrow.parquet as pq

def reorder(baseline_csv, base_evidence, ranked, out):
    by_query = defaultdict(list)
    for item in ranked.to_pylist():
        by_query[item["query_id"]].append(item)
    evidence_by_id = defaultdict(list)
    for item in base_evidence.to_pylist():
        evidence_by_id[item["molecule_id"]].append(item)

    output, evidence = [], []
    changed = 0
    with baseline_csv.open(newline="") as handle:
        for query in csv.DictReader(handle):
            mid = query["molecule_id"]
            before = sorted(evidence_by_id.pop(mid),key=lambda r:r["rank"])
            if query["smiles"].split(";") != [r["normalized_smiles"] for r in before]:
                raise ValueError(f"Candidate evidence disagrees with baseline CSV for {mid}")
            positions = sorted(by_query.pop(mid,[]),key=lambda r:r["rank"])
            if all(r["method"] == "spectral_cosine" for r in before):
                if ([r["rank"] for r in positions] != list(range(1,len(before)+1)) or
                    [r["candidate_id"] for r in sorted(positions,key=lambda r:r["baseline_rank"])] !=
                        [r["identity"] for r in before]):
                    raise ValueError(f"Baseline candidates changed for {mid}")
                lookup = {r["identity"]:r for r in before}
                after = [dict(lookup[r["candidate_id"]], baseline_rank=r["baseline_rank"],
                              rank=r["rank"], rerank_score=float(r["score"])) for r in positions]
            else:
                if positions or any(r["method"]=="spectral_cosine" for r in before):
                    raise ValueError(f"Unexpected mixture of spectral and fallback predictions for {mid}")
                after = [dict(r,baseline_rank=r["rank"],rerank_score=None) for r in before]
            changed += after[0]["identity"] != before[0]["identity"]
            evidence.extend(after)
            output.append((mid,";".join(r["normalized_smiles"] for r in after)))
    if evidence_by_id or by_query:
        raise ValueError("Evidence references unknown molecule IDs")
    schema = base_evidence.schema.append(pa.field("baseline_rank",pa.int64())).append(pa.field("rerank_score",pa.float64()))
    pq.write_table(pa.Table.from_pylist(evidence,schema=schema),out/"reranked_evidence.parquet")
    with (out/"submission.csv").open("w",newline="") as handle:
        w = csv.writer(handle)
        w.writerow(("molecule_id","smiles"))
        w.writerows(output)
    return dict(molecules=len(output),candidates=len(evidence),changed_first=changed)
