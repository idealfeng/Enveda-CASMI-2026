"""Finish the already-launched VT pair, then poll only their bound submissions."""

import argparse
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import logging
import os
import subprocess
import sys
import time

import kaggle_batch as batch
from watch_kaggle_batch_20261107 import snapshot


MANIFEST = batch.ROOT / "submission/vt_public_pair_20261125/manifest.json"
STOP_STATES = {"ERROR", "FAILED", "CANCEL_ACKNOWLEDGED", "CANCELLED", "CANCELED"}
PUBLISHED = {"accepted", "accepted_reconciled_by_unique_description"}


def advance(manifest, branch, api):
    state = batch.branch_state(manifest, branch)
    name = branch["name"]
    if (state / "submission.json").exists():
        receipt = batch.bound_receipt(manifest, branch, "submission.json")
        if receipt["status"] not in PUBLISHED:
            batch.poll_submission(manifest, branch, api)
            receipt = batch.bound_receipt(manifest, branch, "submission.json")
        return {"branch": name, "phase": receipt["status"], "ref": receipt.get("submission_ref")}
    target = batch.cloud_target(manifest, branch)
    run = api.kernels_status(target + "/1")
    status = run.status.name
    if status in STOP_STATES or run.failure_message:
        return {"branch": name, "phase": "visible_failed", "remote_status": status}
    if status != "COMPLETE":
        return {"branch": name, "phase": "visible_" + status.lower()}
    if (state / "output_audit.json").exists():
        audit = batch.bound_receipt(manifest, branch, "output_audit.json")
    else:
        audit = batch.audit_outputs(manifest, branch, api)
    if audit.get("status") != "passed":
        return {"branch": name, "phase": "output_audit_failed", "audit": audit.get("status")}
    submitted = batch.submit(manifest, branch, api)
    return {"branch": name, "phase": submitted["status"], "ref": submitted.get("submission_ref")}


def refresh(last_index_state, score_state):
    if last_index_state == score_state:
        return last_index_state, None
    checks = []
    for flags in ([], ["--check"]):
        result = subprocess.run(
            [sys.executable, str(batch.ROOT / "scripts/refresh_project_index.py"), *flags],
            cwd=batch.ROOT, capture_output=True, encoding="utf-8", text=True, timeout=120)
        checks.append(dict(args=flags, exit_code=result.returncode, output=result.stdout[-500:]))
    good = all(row["exit_code"] == 0 for row in checks)
    return score_state if good else last_index_state, checks


def follow(hours):
    manifest = batch.load_manifest(MANIFEST)
    if {b["name"] for b in manifest["branches"]} != {"vt_original", "vt_top2"}:
        raise ValueError("Unexpected branch names")
    state = batch.ROOT / manifest["state_root"]
    pin = batch.sha(MANIFEST)
    for branch in manifest["branches"]:
        batch.local_preflight(manifest, branch)
        batch.cloud_target(manifest, branch)
    api = batch.make_api()
    started = time.monotonic()
    report = {"pid": os.getpid(), "manifest_sha256": pin, "started_at_utc": batch.now(),
              "status": "monitoring", "poll_seconds": 45}
    lock = state / "finish_pair.lock"
    batch.claim(lock, report)
    refs, terminal = {}, {}
    index_state = None
    try:
        while time.monotonic() - started < 3600 * hours:
            if batch.sha(MANIFEST) != pin:
                raise ValueError("Manifest changed during follow-up")
            phases = []
            for branch in manifest["branches"]:
                try:
                    phase = advance(manifest, branch, api)
                except Exception as err:
                    phase = dict(branch=branch["name"], phase="step_error", **batch.safe_error(err))
                phases.append(phase)
            scores = snapshot(manifest, terminal=terminal, fixed_refs=refs,
                              poller=lambda m, b: batch.poll_submission(m, b, api))
            current = [(row["submission_ref"], row["status"], row["public_score"])
                       for row in scores["branches"]]
            index_state, checks = refresh(index_state, current)
            report.update(phases=phases, scoring=scores, checked_at_utc=batch.now())
            if checks is not None:
                report["index_checks"] = checks
            terminal_failures = {p["branch"] for p in phases
                                 if p["phase"] in {"visible_failed", "output_audit_failed"}}
            if all(row["status"] in {"COMPLETE", "ERROR"} or row["branch"] in terminal_failures
                   for row in scores["branches"]):
                report["status"] = "finished"
                break
            batch.save(state / "dispatch_status.json", report)
            time.sleep(min(45, max(0, 3600 * hours - (time.monotonic() - started))))
        if report["status"] != "finished":
            report["status"] = "monitor_timeout"
    except Exception as err:
        report.update(status="monitor_stopped", **batch.safe_error(err))
    finally:
        report["finished_at_utc"] = batch.now()
        batch.save(state / "dispatch_status.json", report)
        lock.unlink(missing_ok=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hours", type=float, default=10)
    args = parser.parse_args()
    if not 0 < args.hours <= 12:
        parser.error("Use a positive timeout no greater than 12 hours")
    logging.disable(logging.CRITICAL)
    with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
        report = follow(args.hours)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
