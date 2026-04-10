#!/usr/bin/env python3
import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


TERMINAL_STATES = {
    "BOOT_FAIL",
    "CANCELLED",
    "COMPLETED",
    "DEADLINE",
    "FAILED",
    "NODE_FAIL",
    "OUT_OF_MEMORY",
    "PREEMPTED",
    "TIMEOUT",
}


RETRIABLE_DEFAULT = {
    "timeout",
    "out_of_memory",
    "node_failure",
    "preempted",
    "launch_failure",
    "cuda_runtime",
}


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run(cmd, check=True):
    return subprocess.run(cmd, text=True, capture_output=True, check=check)


def parse_sbatch_headers(script_path: Path):
    job_name = script_path.stem
    out_pattern = None
    err_pattern = None
    with script_path.open("r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line.startswith("#SBATCH"):
                continue
            parts = shlex.split(line[len("#SBATCH"):].strip())
            idx = 0
            while idx < len(parts):
                part = parts[idx]
                value = None
                if "=" in part:
                    flag, value = part.split("=", 1)
                else:
                    flag = part
                    if idx + 1 < len(parts):
                        value = parts[idx + 1]
                if flag in {"-J", "--job-name"} and value:
                    job_name = value
                    if "=" not in part:
                        idx += 1
                elif flag in {"-o", "--output"} and value:
                    out_pattern = value
                    if "=" not in part:
                        idx += 1
                elif flag in {"-e", "--error"} and value:
                    err_pattern = value
                    if "=" not in part:
                        idx += 1
                idx += 1
    return {"job_name": job_name, "out_pattern": out_pattern, "err_pattern": err_pattern}


def resolve_log_path(pattern, job_name, job_id, script_path: Path):
    if not pattern:
        return None
    resolved = (
        pattern.replace("%x", job_name)
        .replace("%j", str(job_id))
        .replace("%A", str(job_id))
        .replace("%u", os.environ.get("USER", ""))
    )
    path = Path(resolved)
    if not path.is_absolute():
        path = (script_path.parent / path).resolve()
    return path


def read_text_tail(path: Path, max_chars=16000):
    if not path or not path.exists():
        return ""
    text = path.read_text(encoding="utf-8", errors="replace")
    return text[-max_chars:]


def sacct_status(job_id):
    proc = run(
        ["sacct", "-X", "-j", str(job_id), "--format=JobIDRaw,State,ExitCode", "-P", "-n"],
        check=False,
    )
    if proc.returncode != 0:
        return None
    rows = []
    for line in proc.stdout.splitlines():
        parts = line.strip().split("|")
        if len(parts) != 3:
            continue
        rows.append(parts)
    for row_job_id, state, exit_code in rows:
        if row_job_id == str(job_id):
            return {"state": state.strip(), "exit_code": exit_code.strip()}
    if rows:
        row_job_id, state, exit_code = rows[0]
        return {"state": state.strip(), "exit_code": exit_code.strip()}
    return None


def squeue_state(job_id):
    proc = run(["squeue", "-h", "-j", str(job_id), "-o", "%T"], check=False)
    if proc.returncode != 0:
        return None
    state = proc.stdout.strip()
    return state or None


def wait_for_terminal_state(job_id, poll_seconds):
    while True:
        status = sacct_status(job_id)
        if status and status["state"]:
            base_state = status["state"].split()[0]
            if any(base_state.startswith(term) for term in TERMINAL_STATES):
                return status
        state = squeue_state(job_id)
        if state:
            time.sleep(poll_seconds)
            continue
        if status:
            return status
        time.sleep(poll_seconds)


def classify_failure(state, stdout_text, stderr_text):
    haystack = f"{stdout_text}\n{stderr_text}".lower()
    state = (state or "").upper()
    if state.startswith("COMPLETED"):
        return "completed", False, "job completed successfully"
    if state.startswith("TIMEOUT") or "due to time limit" in haystack:
        return "timeout", True, "slurm time limit or timeout"
    if state.startswith("OUT_OF_MEMORY") or any(
        pattern in haystack
        for pattern in [
            "torch.outofmemoryerror",
            "cuda out of memory",
            "cublas_status_alloc_failed",
            "out of memory",
            "oom-kill",
        ]
    ):
        return "out_of_memory", True, "gpu or host memory exhaustion"
    if state.startswith("NODE_FAIL") or "node failure" in haystack:
        return "node_failure", True, "node failure or slurm node cancellation"
    if state.startswith("PREEMPTED"):
        return "preempted", True, "slurm preemption"
    if any(pattern in haystack for pattern in ["module not found", "importerror", "no module named", "cannot open shared object file"]):
        return "import_env_bug", False, "missing dependency or broken runtime environment"
    if any(pattern in haystack for pattern in ["traceback (most recent call last)", "syntaxerror", "typeerror", "keyerror", "valueerror", "assertionerror"]):
        return "python_bug", False, "python exception or deterministic code bug"
    if any(pattern in haystack for pattern in ["unrecognized arguments", "error: argument", "usage:"]):
        return "argument_bug", False, "launcher or cli argument bug"
    if any(pattern in haystack for pattern in ["permission denied", "operation not permitted"]):
        return "permission_bug", False, "filesystem or permission failure"
    if any(pattern in haystack for pattern in ["nccl", "cuda error", "driver", "device-side assert", "cusolver", "cudnn"]):
        return "cuda_runtime", True, "cuda or nccl runtime failure"
    if any(pattern in haystack for pattern in ["unable to contact slurm controller", "socket timed out", "launch failed", "step creation temporarily disabled"]):
        return "launch_failure", True, "transient launcher or slurm control-plane failure"
    return "unknown_failure", False, "failure reason not recognized"


def submit_job(script_path: Path, attempt, extra_export):
    cmd = ["sbatch", "--parsable"]
    if extra_export:
        cmd.append(f"--export=ALL,{extra_export}")
    cmd.append(str(script_path))
    proc = run(cmd)
    job_id = proc.stdout.strip().split(";")[0]
    if not job_id.isdigit():
        raise RuntimeError(f"Could not parse sbatch job id from: {proc.stdout!r}")
    return int(job_id), proc.stdout.strip()


def write_report(path: Path, report):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="Submit an sbatch script with monitoring and automatic retry.")
    parser.add_argument("sbatch_script", help="Path to the sbatch script")
    parser.add_argument("--max-attempts", type=int, default=5)
    parser.add_argument("--poll-seconds", type=int, default=30)
    parser.add_argument("--state-dir", default="logs/slurm/watchdog")
    parser.add_argument("--retry-on", default=",".join(sorted(RETRIABLE_DEFAULT)))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    script_path = Path(args.sbatch_script).resolve()
    if not script_path.exists():
        raise SystemExit(f"sbatch script not found: {script_path}")

    meta = parse_sbatch_headers(script_path)
    retry_on = {item.strip() for item in args.retry_on.split(",") if item.strip()}
    state_dir = Path(args.state_dir).resolve()
    state_dir.mkdir(parents=True, exist_ok=True)
    report_path = state_dir / f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}_{script_path.stem}.json"

    if args.dry_run:
        preview = {
            "timestamp": utc_now(),
            "script_path": str(script_path),
            "job_name": meta["job_name"],
            "stdout_pattern": meta["out_pattern"],
            "stderr_pattern": meta["err_pattern"],
            "retry_on": sorted(retry_on),
            "report_path": str(report_path),
        }
        print(json.dumps(preview, indent=2, ensure_ascii=False))
        return

    report = {
        "timestamp": utc_now(),
        "script_path": str(script_path),
        "job_name": meta["job_name"],
        "max_attempts": args.max_attempts,
        "poll_seconds": args.poll_seconds,
        "retry_on": sorted(retry_on),
        "attempts": [],
        "final_status": "running",
    }
    write_report(report_path, report)

    for attempt in range(1, args.max_attempts + 1):
        export = f"AUTO_RETRY_ATTEMPT={attempt},AUTO_RETRY_MAX={args.max_attempts}"
        job_id, submit_stdout = submit_job(script_path, attempt, export)
        stdout_path = resolve_log_path(meta["out_pattern"], meta["job_name"], job_id, script_path)
        stderr_path = resolve_log_path(meta["err_pattern"], meta["job_name"], job_id, script_path)
        status = wait_for_terminal_state(job_id, args.poll_seconds)
        state = (status or {}).get("state", "UNKNOWN")
        exit_code = (status or {}).get("exit_code", "")
        stdout_text = read_text_tail(stdout_path)
        stderr_text = read_text_tail(stderr_path)
        category, default_retriable, reason = classify_failure(state, stdout_text, stderr_text)
        retriable = category in retry_on if category != "completed" else False
        attempt_record = {
            "attempt": attempt,
            "job_id": job_id,
            "submit_stdout": submit_stdout,
            "state": state,
            "exit_code": exit_code,
            "category": category,
            "default_retriable": default_retriable,
            "retriable": retriable,
            "reason": reason,
            "stdout_path": str(stdout_path) if stdout_path else None,
            "stderr_path": str(stderr_path) if stderr_path else None,
            "finished_at": utc_now(),
        }
        report["attempts"].append(attempt_record)
        if category == "completed":
            report["final_status"] = "completed"
            report["final_job_id"] = job_id
            write_report(report_path, report)
            print(json.dumps(attempt_record, indent=2, ensure_ascii=False))
            print(f"[watchdog] completed after {attempt} attempt(s); report={report_path}")
            return
        write_report(report_path, report)
        print(json.dumps(attempt_record, indent=2, ensure_ascii=False))
        if attempt >= args.max_attempts or not retriable:
            report["final_status"] = "failed"
            report["final_job_id"] = job_id
            report["final_reason"] = reason
            write_report(report_path, report)
            print(f"[watchdog] stopping after attempt {attempt}; report={report_path}")
            raise SystemExit(1)
        print(f"[watchdog] retrying after attempt {attempt} due to {category}")


if __name__ == "__main__":
    main()
