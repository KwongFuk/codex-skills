#!/usr/bin/env python3
import argparse
import json
import os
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


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run(cmd, check=True, cwd=None):
    return subprocess.run(cmd, text=True, capture_output=True, check=check, cwd=cwd)


def parse_sbatch_headers(script_path: Path):
    job_name = script_path.stem
    out_pattern = None
    err_pattern = None
    with script_path.open("r", encoding="utf-8") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line.startswith("#SBATCH"):
                continue
            parts = shlex.split(line[len("#SBATCH"):].strip())
            index = 0
            while index < len(parts):
                part = parts[index]
                value = None
                if "=" in part:
                    flag, value = part.split("=", 1)
                else:
                    flag = part
                    if index + 1 < len(parts):
                        value = parts[index + 1]
                if flag in {"-J", "--job-name"} and value:
                    job_name = value
                    if "=" not in part:
                        index += 1
                elif flag in {"-o", "--output"} and value:
                    out_pattern = value
                    if "=" not in part:
                        index += 1
                elif flag in {"-e", "--error"} and value:
                    err_pattern = value
                    if "=" not in part:
                        index += 1
                index += 1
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


def read_text_tail(path: Path, max_chars=20000):
    if not path or not path.exists():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")[-max_chars:]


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
        if len(parts) == 3:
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
        return "completed", "job completed successfully"
    if state.startswith("TIMEOUT") or "due to time limit" in haystack:
        return "timeout", "slurm time limit or timeout"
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
        return "out_of_memory", "gpu or host memory exhaustion"
    if state.startswith("NODE_FAIL") or "node failure" in haystack:
        return "node_failure", "node failure or slurm node cancellation"
    if state.startswith("PREEMPTED"):
        return "preempted", "slurm preemption"
    if any(
        pattern in haystack
        for pattern in ["module not found", "importerror", "no module named", "cannot open shared object file"]
    ):
        return "import_env_bug", "missing dependency or broken runtime environment"
    if any(
        pattern in haystack
        for pattern in [
            "traceback (most recent call last)",
            "syntaxerror",
            "typeerror",
            "keyerror",
            "valueerror",
            "assertionerror",
        ]
    ):
        return "python_bug", "python exception or deterministic code bug"
    if any(pattern in haystack for pattern in ["unrecognized arguments", "error: argument", "usage:"]):
        return "argument_bug", "launcher or cli argument bug"
    if any(pattern in haystack for pattern in ["permission denied", "operation not permitted"]):
        return "permission_bug", "filesystem or permission failure"
    if any(pattern in haystack for pattern in ["nccl", "cuda error", "driver", "device-side assert", "cusolver", "cudnn"]):
        return "cuda_runtime", "cuda or nccl runtime failure"
    if any(
        pattern in haystack
        for pattern in ["unable to contact slurm controller", "socket timed out", "launch failed", "step creation temporarily disabled"]
    ):
        return "launch_failure", "transient launcher or slurm control-plane failure"
    return "unknown_failure", "failure reason not recognized"


def submit_job(script_path: Path, attempt):
    export = f"AUTO_HEAL_ATTEMPT={attempt},AUTO_HEAL_MAX_ATTEMPTS=5"
    proc = run(["sbatch", "--parsable", f"--export=ALL,{export}", str(script_path)])
    job_id = proc.stdout.strip().split(";")[0]
    if not job_id.isdigit():
        raise RuntimeError(f"Could not parse sbatch job id from: {proc.stdout!r}")
    return int(job_id), proc.stdout.strip()


def detect_repo_root(start: Path):
    probe = start
    if probe.is_file():
        probe = probe.parent
    current = probe.resolve()
    while True:
        if (current / ".git").exists():
            return current
        if current.parent == current:
            return probe.resolve()
        current = current.parent


def write_report(path: Path, report):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def build_prompt(context):
    return f"""You are repairing a failed Slurm job for the next retry attempt.

Repository root: {context['repo_root']}
sbatch script: {context['sbatch_script']}
report json: {context['report_path']}
attempt: {context['attempt']} of {context['max_attempts']}
job id: {context['job_id']}
slurm state: {context['state']}
failure category: {context['category']}
reason: {context['reason']}
stdout path: {context['stdout_path']}
stderr path: {context['stderr_path']}

Task:
1. Inspect the sbatch script, the relevant logs, and any directly implicated source/config files.
2. Apply the smallest safe fix needed so the next submission has a better chance to succeed.
3. If the failure is transient and no repo change is needed, make no code changes and say that explicitly.
4. Run only focused validation commands that are appropriate for the changed files.
5. Stop if the needed fix is unsafe, speculative, or too broad.

Repair guidance:
- For timeout or OOM, prefer smaller batch size, adjusted resources, or resume/checkpoint settings.
- For import or environment failures, prefer fixing module loads, env activation, paths, or missing setup in the sbatch script.
- For argument or python bugs, fix the launcher/config/code directly implicated by the traceback.
- Keep edits local and minimal. Do not rewrite unrelated code.

Final response format:
Root cause: ...
Changes: ...
Validation: ...
Retry advice: safe_to_retry | stop
"""


def invoke_codex_repair(context, codex_bin, model, output_path):
    prompt = build_prompt(context)
    cmd = [
        codex_bin,
        "exec",
        "-C",
        context["repo_root"],
        "-s",
        "workspace-write",
        "--skip-git-repo-check",
        "-o",
        str(output_path),
    ]
    if model:
        cmd.extend(["-m", model])
    cmd.append(prompt)
    proc = run(cmd, check=False, cwd=context["repo_root"])
    return {
        "returncode": proc.returncode,
        "stdout": proc.stdout[-12000:],
        "stderr": proc.stderr[-12000:],
    }


def main():
    parser = argparse.ArgumentParser(description="Watch an sbatch job, repair failures with Codex, and retry.")
    parser.add_argument("sbatch_script", help="Path to the sbatch script")
    parser.add_argument("--max-attempts", type=int, default=5)
    parser.add_argument("--poll-seconds", type=int, default=30)
    parser.add_argument("--state-dir", default="logs/slurm/self-heal")
    parser.add_argument("--codex-bin", default="codex")
    parser.add_argument("--codex-model", default="")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    script_path = Path(args.sbatch_script).resolve()
    if not script_path.exists():
        raise SystemExit(f"sbatch script not found: {script_path}")

    meta = parse_sbatch_headers(script_path)
    repo_root = detect_repo_root(script_path)
    state_dir = Path(args.state_dir).resolve()
    state_dir.mkdir(parents=True, exist_ok=True)
    report_path = state_dir / f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}_{script_path.stem}.json"

    if args.dry_run:
        preview = {
            "timestamp": utc_now(),
            "script_path": str(script_path),
            "repo_root": str(repo_root),
            "job_name": meta["job_name"],
            "stdout_pattern": meta["out_pattern"],
            "stderr_pattern": meta["err_pattern"],
            "state_dir": str(state_dir),
            "report_path": str(report_path),
            "max_attempts": args.max_attempts,
            "codex_bin": args.codex_bin,
            "codex_model": args.codex_model or None,
        }
        print(json.dumps(preview, indent=2, ensure_ascii=False))
        return

    report = {
        "timestamp": utc_now(),
        "script_path": str(script_path),
        "repo_root": str(repo_root),
        "job_name": meta["job_name"],
        "max_attempts": args.max_attempts,
        "poll_seconds": args.poll_seconds,
        "attempts": [],
        "final_status": "running",
    }
    write_report(report_path, report)

    for attempt in range(1, args.max_attempts + 1):
        job_id, submit_stdout = submit_job(script_path, attempt)
        stdout_path = resolve_log_path(meta["out_pattern"], meta["job_name"], job_id, script_path)
        stderr_path = resolve_log_path(meta["err_pattern"], meta["job_name"], job_id, script_path)
        status = wait_for_terminal_state(job_id, args.poll_seconds)
        state = (status or {}).get("state", "UNKNOWN")
        exit_code = (status or {}).get("exit_code", "")
        stdout_text = read_text_tail(stdout_path)
        stderr_text = read_text_tail(stderr_path)
        category, reason = classify_failure(state, stdout_text, stderr_text)

        attempt_record = {
            "attempt": attempt,
            "job_id": job_id,
            "submit_stdout": submit_stdout,
            "state": state,
            "exit_code": exit_code,
            "category": category,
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
            print(f"[self-heal] completed after {attempt} attempt(s); report={report_path}")
            return

        repair_note_path = state_dir / f"attempt_{attempt:02d}_repair.txt"
        repair_context = {
            "repo_root": str(repo_root),
            "sbatch_script": str(script_path),
            "report_path": str(report_path),
            "attempt": attempt,
            "max_attempts": args.max_attempts,
            "job_id": job_id,
            "state": state,
            "category": category,
            "reason": reason,
            "stdout_path": str(stdout_path) if stdout_path else "",
            "stderr_path": str(stderr_path) if stderr_path else "",
        }
        repair_result = invoke_codex_repair(repair_context, args.codex_bin, args.codex_model, repair_note_path)
        attempt_record["repair_note_path"] = str(repair_note_path)
        attempt_record["repair_returncode"] = repair_result["returncode"]
        attempt_record["repair_stdout_tail"] = repair_result["stdout"]
        attempt_record["repair_stderr_tail"] = repair_result["stderr"]
        write_report(report_path, report)
        print(json.dumps(attempt_record, indent=2, ensure_ascii=False))

        if repair_result["returncode"] != 0:
            report["final_status"] = "failed"
            report["final_job_id"] = job_id
            report["final_reason"] = f"repair step failed after category={category}"
            write_report(report_path, report)
            print(f"[self-heal] stopping because repair step failed; report={report_path}")
            raise SystemExit(1)

        if attempt >= args.max_attempts:
            report["final_status"] = "failed"
            report["final_job_id"] = job_id
            report["final_reason"] = reason
            write_report(report_path, report)
            print(f"[self-heal] reached max attempts; report={report_path}")
            raise SystemExit(1)

        print(f"[self-heal] retrying after attempt {attempt} due to {category}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.stderr.write("[self-heal] interrupted\n")
        raise SystemExit(130)
