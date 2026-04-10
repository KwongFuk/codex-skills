#!/usr/bin/env python3
import argparse
from datetime import datetime
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description="Append one Codex subtask entry to CODEX_RECORD.md")
    parser.add_argument("--record", required=True, help="Absolute path to CODEX_RECORD.md")
    parser.add_argument("--task", required=True, help="Subtask title")
    parser.add_argument("--status", required=True, choices=["completed", "failed", "blocked"], help="Subtask status")
    parser.add_argument("--summary", required=True, help="One-line summary")
    parser.add_argument("--evidence", default="", help="Job IDs, logs, files, test outputs")
    parser.add_argument("--next", default="", dest="next_step", help="Next action")
    args = parser.parse_args()

    record_path = Path(args.record)
    record_path.parent.mkdir(parents=True, exist_ok=True)
    if not record_path.exists():
        record_path.write_text("# CODEX Record\n\n", encoding="utf-8")

    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    entry = [
        f"## [{ts}] {args.task}",
        f"- Status: {args.status}",
        f"- Summary: {args.summary}",
    ]
    if args.evidence:
        entry.append(f"- Evidence: {args.evidence}")
    if args.next_step:
        entry.append(f"- Next: {args.next_step}")
    entry.append("")

    with record_path.open("a", encoding="utf-8") as f:
        f.write("\n".join(entry) + "\n")

    print(f"Appended entry to {record_path}")


if __name__ == "__main__":
    main()
