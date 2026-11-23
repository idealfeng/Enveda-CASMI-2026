_UNIQ_NOTEBOOK = True
"""UNIQ: one structure, one molecule (test-set uniqueness overlay).

Idea. Every molecule_id of the test set is a different structure (one InChIKey first block per molecule, as in the
training libraries built by the same hosts). The pipeline ranks each molecule on its own, and the neighbour network even
pulls similar molecules towards the same answer, so the same structure X can end up as rank 1 of several test molecules.
At most one of them can be right.

Rule. For a structure X that is rank 1 of two or more molecules ("claimants") and has reference spectra in train.parquet:
  e(m, X) = best cosine between a spectrum of molecule m and a reference spectrum of X with the same adduct
            (0.01 Da bins, +-1 bin, square-root intensities, one-to-one peak matching, peaks below precursor - 1.5).
  The claimant with the highest e keeps X (the "owner") when e_owner >= TAU_OWN.
  Every other claimant m with e_owner - e(m, X) >= DELTA moves X from rank 1 to rank 2; its old rank 2 becomes rank 1
  (X stays at rank 2 there as a hedge).
Optional exclusion below rank 1 (SINK): a structure whose owner has e_owner >= TAU_SINK is moved to the end of every other
molecule's list where it sits at rank 2-25 and e_owner - e(m, X) >= DELTA_SINK; the candidates below it move up one place.

Nothing is added or dropped: every list keeps exactly its candidates. Any error, time-out or failed check keeps the input
bytes. Inputs: submission.csv, test.parquet, train.parquet. Outputs: submission.csv (atomic), uniq_audit.json.
"""
_UNIQ_ON = True
_UNIQ_TAU_OWN = 0.60       # the owner's own match must reach this
_UNIQ_DELTA = 0.05         # owner's lead over a claimant that has to give X up
_UNIQ_SINK = True          # exclusion below rank 1
_UNIQ_TAU_SINK = 0.85      # owner match needed before X is excluded from other lists
_UNIQ_DELTA_SINK = 0.10
_UNIQ_MIN_MATCH = 4        # matched peaks needed for a cosine to count
_UNIQ_MAX_REFS = 48        # reference spectra kept per (structure, adduct)
_UNIQ_ROUNDS = 3           # a swap can create a new duplicate: repeat
_UNIQ_CAP_S = 900.0
_UNIQ_VERSION = "1.0.0"


def _uniq_vec(mz, it, prec):
    import numpy as np
    mz = np.asarray(mz, dtype=float)
    it = np.asarray(it, dtype=float)
    if mz.ndim != 1 or it.ndim != 1 or len(mz) != len(it) or len(mz) == 0:
        return None
    keep = np.isfinite(mz) & np.isfinite(it) & (it > 0) & (mz < prec - 1.5)
    mz, it = mz[keep], it[keep]
    if len(mz) < 3:
        return None
    it = it / it.max()
    bins = np.rint(mz * 100).astype(np.int64)
    ub, inverse = np.unique(bins, return_inverse=True)
    top = np.zeros(len(ub))
    np.maximum.at(top, inverse, it)
    order = np.argsort(-top, kind="stable")[:120]
    ub, amp = ub[order], np.sqrt(top[order])
    order = np.argsort(ub, kind="stable")
    ub, amp = ub[order], amp[order]
    return ub, amp / max(float(np.linalg.norm(amp)), 1e-12)


def _uniq_cos(a, b):
    """Exact greedy cosine of two binned spectra: +-1 bin, each peak used once. Returns (cosine, matched peaks)."""
    import numpy as np
    ab, aa = a
    bb, ba = b
    lo = np.searchsorted(bb, ab - 1, side="left")
    hi = np.searchsorted(bb, ab + 1, side="right")
    pairs = [(aa[i] * ba[j], i, j) for i in range(len(ab)) for j in range(lo[i], hi[i])]
    pairs.sort(key=lambda t: (-t[0], t[1], t[2]))
    used_a, used_b = set(), set()
    total, matches = 0.0, 0
    for weight, i, j in pairs:
        if i not in used_a and j not in used_b:
            used_a.add(i)
            used_b.add(j)
            total += weight
            matches += 1
    return float(total), matches


def _uniq_parse(raw):
    import csv, io
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8"), newline="")))
    if not rows or rows[0] != ["molecule_id", "smiles"] or len(rows) < 2:
        raise ValueError("invalid submission header or no rows")
    lists = {}
    for row in rows[1:]:
        if len(row) != 2 or not row[0] or row[0] in lists:
            raise ValueError("invalid or repeated molecule id")
        candidates = row[1].split(";")
        if not 1 <= len(candidates) <= 25 or any(not x.strip() for x in candidates):
            raise ValueError("invalid candidate list")
        lists[row[0]] = candidates
    return lists


def _uniq_keys(lists):
    """InChIKey first block of every candidate (None when RDKit cannot read the SMILES)."""
    from rdkit import Chem, RDLogger
    RDLogger.DisableLog("rdApp.*")
    cache = {}

    def key(smiles):
        if smiles not in cache:
            try:
                mol = Chem.MolFromSmiles(smiles)
                cache[smiles] = Chem.MolToInchiKey(mol)[:14] if mol is not None else None
            except Exception:
                cache[smiles] = None
            if not cache[smiles]:
                cache[smiles] = None
        return cache[smiles]
    return {mid: [key(s) for s in candidates] for mid, candidates in lists.items()}


def _uniq_queries(test, wanted):
    import numpy as np
    spectra = {}
    ids = test["molecule_id"].astype(str).to_numpy()
    for mid, adduct, prec, mz, it in zip(ids, test["adduct"].astype(str), test["precursor_mz"], test["ms2_mzs"],
                                         test["ms2_normalized_intensities"]):
        if mid not in wanted:
            continue
        try:
            prec = float(prec)
        except Exception:
            continue
        if not np.isfinite(prec):
            continue
        v = _uniq_vec(mz, it, prec)
        if v is not None:
            spectra.setdefault(mid, {}).setdefault(adduct, []).append(v)
    return spectra


def _uniq_references(train_path, keys, adducts, max_refs, deadline):
    """Reference spectra of the wanted structures: {inchikey14: {adduct: [vector, ...]}} (first max_refs rows each)."""
    import time
    import numpy as np
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq
    refs = {}
    if not keys:
        return refs
    key_set = pa.array(sorted(keys))
    adduct_set = pa.array(sorted(adducts))
    source = pq.ParquetFile(train_path)
    for batch in source.iter_batches(batch_size=65536, use_threads=False,
                                     columns=["inchikey14", "adduct", "precursor_mz", "ms2_mzs", "ms2_normalized_intensities"]):
        if time.monotonic() >= deadline:
            raise TimeoutError("UNIQ time budget exhausted while reading train.parquet")
        table = pa.Table.from_batches([batch])
        mask = pc.and_(pc.is_in(table.column("inchikey14"), value_set=key_set),
                       pc.is_in(table.column("adduct"), value_set=adduct_set))
        table = table.filter(pc.fill_null(mask, False))
        if table.num_rows == 0:
            continue
        for ik, adduct, prec, mz, it in zip(table.column("inchikey14").to_pylist(), table.column("adduct").to_pylist(),
                                            table.column("precursor_mz").to_pylist(), table.column("ms2_mzs").to_pylist(),
                                            table.column("ms2_normalized_intensities").to_pylist()):
            if prec is None or mz is None or it is None or not np.isfinite(prec):
                continue
            bucket = refs.setdefault(ik, {}).setdefault(adduct, [])
            if len(bucket) >= max_refs:
                continue
            v = _uniq_vec(mz, it, float(prec))
            if v is not None:
                bucket.append(v)
    return refs


def _uniq_evidence(query, reference, min_match, deadline):
    """Best same-adduct cosine between a molecule's spectra and a structure's references (0.0 when nothing compares)."""
    import time
    best = 0.0
    for adduct, qs in query.items():
        for r in reference.get(adduct, ()):
            if time.monotonic() >= deadline:
                raise TimeoutError("UNIQ time budget exhausted while scoring")
            for q in qs:
                cosine, matches = _uniq_cos(q, r)
                if matches >= min_match and cosine > best:
                    best = cosine
    return best


def uniq_resolve(lists, keys, evidence, tau_own=_UNIQ_TAU_OWN, delta=_UNIQ_DELTA, sink=_UNIQ_SINK,
                 tau_sink=_UNIQ_TAU_SINK, delta_sink=_UNIQ_DELTA_SINK, rounds=_UNIQ_ROUNDS):
    """Pure ranking step. lists/keys: {mid: [...]} aligned; evidence(mid, key) -> float or None (no references).
    Returns (new lists, audit dict)."""
    out = {mid: list(c) for mid, c in lists.items()}
    kk = {mid: list(k) for mid, k in keys.items()}
    audit = dict(duplicate_structures=0, duplicate_claimants=0, with_references=0, decided=0, demoted=0, sunk=0,
                 rounds=0, demoted_ids=[], sunk_ids=[])
    hedged = set()   # (molecule, structure) moved from rank 1 to rank 2: kept there, never sunk
    for round_no in range(int(rounds)):
        claims = {}
        for mid in out:
            if kk[mid] and kk[mid][0] is not None:
                claims.setdefault(kk[mid][0], []).append(mid)
        moved = 0
        for key in sorted(k for k, v in claims.items() if len(v) > 1):
            claimants = sorted(claims[key])
            if round_no == 0:
                audit["duplicate_structures"] += 1
                audit["duplicate_claimants"] += len(claimants)
            scores = {mid: evidence(mid, key) for mid in claimants}
            if any(v is None for v in scores.values()):
                continue
            if round_no == 0:
                audit["with_references"] += 1
            owner = max(claimants, key=lambda mid: (scores[mid], mid))
            if scores[owner] < tau_own:
                continue
            audit["decided"] += 1
            for mid in claimants:
                if mid == owner or scores[owner] - scores[mid] < delta or len(out[mid]) < 2:
                    continue
                out[mid][0], out[mid][1] = out[mid][1], out[mid][0]
                kk[mid][0], kk[mid][1] = kk[mid][1], kk[mid][0]
                audit["demoted"] += 1
                audit["demoted_ids"].append(mid)
                hedged.add((mid, key))
                moved += 1
        audit["rounds"] = round_no + 1
        if not moved:
            break
    if sink:
        owners = {}
        for mid in out:
            key = kk[mid][0] if kk[mid] else None
            if key is not None:
                owners.setdefault(key, []).append(mid)
        strong = {}
        for key, mids in owners.items():
            if len(mids) != 1:
                continue
            value = evidence(mids[0], key)
            if value is not None and value >= tau_sink:
                strong[key] = (mids[0], value)
        for mid in out:
            if len(out[mid]) < 3:
                continue
            drop = []
            for position in range(1, len(out[mid])):
                key = kk[mid][position]
                if key in strong and strong[key][0] != mid and (mid, key) not in hedged:
                    mine = evidence(mid, key)
                    if mine is not None and strong[key][1] - mine >= delta_sink:
                        drop.append(position)
            if drop:
                keep = [i for i in range(len(out[mid])) if i not in set(drop)]
                order = keep + drop
                out[mid] = [out[mid][i] for i in order]
                kk[mid] = [kk[mid][i] for i in order]
                audit["sunk"] += len(drop)
                audit["sunk_ids"].append(mid)
    return out, audit


def run(work="/kaggle/working", inp="/kaggle/input", pipeline_done=False, enabled=True, cap_s=_UNIQ_CAP_S,
        tau_own=_UNIQ_TAU_OWN, delta=_UNIQ_DELTA, sink=_UNIQ_SINK, tau_sink=_UNIQ_TAU_SINK,
        delta_sink=_UNIQ_DELTA_SINK, min_match=_UNIQ_MIN_MATCH, max_refs=_UNIQ_MAX_REFS, rounds=_UNIQ_ROUNDS,
        test_path=None, train_path=None):
    import csv, io, json, os, time, uuid
    from pathlib import Path
    started = time.monotonic()
    audit = dict(version=_UNIQ_VERSION, status="started", tau_own=tau_own, delta=delta, sink=bool(sink),
                 tau_sink=tau_sink, delta_sink=delta_sink, min_match=min_match, cap_s=cap_s)
    target = Path(work) / "submission.csv"
    try:
        if not enabled:
            audit["status"] = "disabled"
        elif not pipeline_done:
            audit["status"] = "fast commit: original bytes kept"
        else:
            deadline = started + float(cap_s)
            before = target.read_bytes()
            lists = _uniq_parse(before)

            def locate(name, given):
                if given is not None:
                    return Path(given)
                files = sorted(Path(inp).rglob(name), key=lambda p: ("mass-spectra" not in str(p).lower(), len(str(p))))
                if not files:
                    raise FileNotFoundError(name + " absent")
                return files[0]
            import pandas as pd
            test = pd.read_parquet(locate("test.parquet", test_path),
                                   columns=["molecule_id", "adduct", "precursor_mz", "ms2_mzs", "ms2_normalized_intensities"])
            keys = _uniq_keys(lists)
            leaders = {k[0] for k in keys.values() if k and k[0] is not None}
            queries = _uniq_queries(test, set(lists))
            adducts = {a for q in queries.values() for a in q}
            refs = _uniq_references(locate("train.parquet", train_path), leaders, adducts, max_refs, deadline)
            audit.update(molecules=len(lists), with_spectra=len(queries), leaders=len(leaders),
                         leaders_with_references=len(refs), read_s=round(time.monotonic() - started, 1))
            memo = {}

            def evidence(mid, key):
                if key not in refs:
                    return None
                if (mid, key) not in memo:
                    memo[(mid, key)] = _uniq_evidence(queries.get(mid, {}), refs[key], min_match, deadline)
                return memo[(mid, key)]
            output, detail = uniq_resolve(lists, keys, evidence, tau_own, delta, sink, tau_sink, delta_sink, rounds)
            audit.update(detail)
            changed = sum(output[mid] != lists[mid] for mid in lists)
            audit.update(changed_lists=changed, top1_changed=sum(output[mid][0] != lists[mid][0] for mid in lists),
                         pairs_scored=len(memo))
            if time.monotonic() >= deadline:
                raise TimeoutError("UNIQ time budget exhausted")
            if changed:
                stream = io.StringIO(newline="")
                writer = csv.writer(stream, lineterminator="\n")
                writer.writerow(["molecule_id", "smiles"])
                writer.writerows((mid, ";".join(output[mid])) for mid in lists)
                after = stream.getvalue().encode("utf-8")
                verified = _uniq_parse(after)
                if list(verified) != list(lists) or any(sorted(verified[m]) != sorted(lists[m]) for m in lists):
                    raise ValueError("candidate permutation check failed")
                if target.read_bytes() != before:
                    raise RuntimeError("submission changed concurrently")
                backup = Path(work) / "submission_pre_uniq.csv"
                backup.write_bytes(before)
                temporary = target.with_name("submission.csv.uniq_" + uuid.uuid4().hex)
                with temporary.open("xb") as handle:
                    handle.write(after)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temporary, target)
            audit["status"] = "applied"
    except Exception as error:
        audit.update(status="failed closed: original bytes kept", exception=repr(error)[:500])
    audit["elapsed_s"] = round(time.monotonic() - started, 2)
    try:
        with (Path(work) / "uniq_audit.json").open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(audit, handle, ensure_ascii=False, indent=2, default=str)
            handle.write("\n")
    except Exception:
        pass
    return audit


if globals().get("_UNIQ_NOTEBOOK", False) and "ROOT" in globals():
    import time as _uq_t, json as _uq_json
    _uq_left = 8.7 * 3600 - (_uq_t.time() - float(globals().get("NB_T0", _uq_t.time())))
    if bool(globals().get("PIPELINE_DONE")):
        if _uq_left < 300:
            print("[uniq] skipped: session time guard, %.0f s left" % _uq_left, flush=True)
        else:
            _uniq_audit = run(work=str(ROOT), inp=str(INPUT), pipeline_done=True, enabled=_UNIQ_ON,
                              cap_s=min(_UNIQ_CAP_S, _uq_left - 180))
            print("[uniq]", _uq_json.dumps({k: v for k, v in _uniq_audit.items() if k not in ("demoted_ids", "sunk_ids")}), flush=True)
    else:
        # commit run: logic self-test and an input/output dry run on the visible files (submission.csv is not touched)
        try:
            _l = {"a": ["X", "Y", "Z"], "b": ["X", "Y", "W"], "c": ["Q", "X", "R"]}
            _e = {("a", "X"): 0.95, ("b", "X"): 0.70, ("c", "X"): 0.20, ("a", "Y"): 0.1, ("b", "Y"): 0.1, ("c", "Q"): 0.3}
            _o, _a = uniq_resolve(_l, {m: list(v) for m, v in _l.items()}, lambda m, k: _e.get((m, k)))
            assert _o == {"a": ["X", "Y", "Z"], "b": ["Y", "X", "W"], "c": ["Q", "R", "X"]}, _o
            import pandas as _uq_pd, pyarrow.parquet as _uq_pq
            _t0 = _uq_t.monotonic()
            _train = sorted(INPUT.rglob("train.parquet"), key=lambda p: ("mass-spectra" not in str(p).lower(), len(str(p))))[0]
            _test = _uq_pd.read_parquet(COMP / "test.parquet", columns=["molecule_id", "adduct", "precursor_mz", "ms2_mzs", "ms2_normalized_intensities"])
            _q = _uniq_queries(_test, set(_test.molecule_id.astype(str)))
            _keys = _uq_pq.ParquetFile(_train).read_row_group(0, columns=["inchikey14"]).column(0).to_pylist()
            _keys = sorted(set(k for k in _keys if isinstance(k, str)))[:300]
            _r = _uniq_references(_train, set(_keys), set(_test.adduct.astype(str)), _UNIQ_MAX_REFS, _uq_t.monotonic() + 600)
            _m = sorted(_q)[:20]
            _s = [_uniq_evidence(_q[m], _r[k], _UNIQ_MIN_MATCH, _uq_t.monotonic() + 300) for m in _m for k in list(_r)[:5]]
            print("[uniq] commit dry run ok: self-test passed | queries %d | references for %d of %d keys | %d pairs scored | %.1f s"
                  % (len(_q), len(_r), len(_keys), len(_s), _uq_t.monotonic() - _t0), flush=True)
        except Exception as _uq_exc:
            print("[uniq] commit dry run FAILED:", repr(_uq_exc)[:400], flush=True)
