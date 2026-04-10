#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


DEFAULT_BASE_URL = "https://api.mol.us.ci/v1"
DEFAULT_CACHE_ROOT = "/scratch/gguo/.hf_cache/hub"


def eprint(*parts: object) -> None:
    print(*parts, file=sys.stderr)


def normalize_base_url(base_url: str) -> str:
    return base_url.rstrip("/")


def load_json_file(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except json.JSONDecodeError as exc:
        eprint(f"warning: could not parse JSON from {path}: {exc}")
        return None


def load_api_key(cli_value: str | None, auth_path: str | None) -> str | None:
    if cli_value:
        return cli_value

    env_value = os.environ.get("OPENAI_API_KEY")
    if env_value:
        return env_value

    candidate_paths: list[Path] = []
    if auth_path:
        candidate_paths.append(Path(auth_path).expanduser())
    candidate_paths.append(Path.cwd() / ".codex" / "auth.json")
    candidate_paths.append(Path.home() / ".codex" / "auth.json")

    for path in candidate_paths:
        payload = load_json_file(path)
        if not payload:
            continue
        key = payload.get("OPENAI_API_KEY")
        if isinstance(key, str) and key.strip():
            return key.strip()
    return None


def request_json(
    method: str,
    url: str,
    api_key: str | None = None,
    payload: dict[str, Any] | None = None,
    timeout: int = 120,
) -> Any:
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")

    request = urllib.request.Request(url=url, headers=headers, data=data, method=method)

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} for {url}: {body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"request failed for {url}: {exc}") from exc

    try:
        return json.loads(body)
    except json.JSONDecodeError:
        return {"raw_text": body}


def extract_output_text(payload: Any) -> str:
    if isinstance(payload, dict):
        output_text = payload.get("output_text")
        if isinstance(output_text, str):
            return output_text

        chunks: list[str] = []
        for item in payload.get("output", []) or []:
            if not isinstance(item, dict):
                continue
            for content in item.get("content", []) or []:
                if not isinstance(content, dict):
                    continue
                text = content.get("text")
                if isinstance(text, str):
                    chunks.append(text)
        if chunks:
            return "".join(chunks)
    return ""


def list_local_models(cache_root: str) -> list[dict[str, Any]]:
    root = Path(cache_root).expanduser()
    if not root.exists():
        raise RuntimeError(f"cache root does not exist: {root}")

    results: list[dict[str, Any]] = []
    for model_dir in sorted(root.glob("models--*")):
        if not model_dir.is_dir():
            continue

        repo_id = model_dir.name.removeprefix("models--").replace("--", "/")
        refs_main = model_dir / "refs" / "main"
        snapshot_id = refs_main.read_text(encoding="utf-8").strip() if refs_main.exists() else ""

        if not snapshot_id:
            snapshots_dir = model_dir / "snapshots"
            snapshot_candidates = sorted(p.name for p in snapshots_dir.iterdir()) if snapshots_dir.exists() else []
            snapshot_id = snapshot_candidates[0] if snapshot_candidates else ""

        snapshot_dir = model_dir / "snapshots" / snapshot_id if snapshot_id else None
        shard_count = 0
        has_index = False
        if snapshot_dir and snapshot_dir.exists():
            shard_count = len(list(snapshot_dir.glob("model-*.safetensors")))
            has_index = (snapshot_dir / "model.safetensors.index.json").exists()

        results.append(
            {
                "repo_id": repo_id,
                "cache_dir": str(model_dir),
                "snapshot_id": snapshot_id or None,
                "runtime_dir": str(snapshot_dir) if snapshot_dir and snapshot_dir.exists() else None,
                "shard_count": shard_count,
                "has_index": has_index,
            }
        )
    return results


def print_local_models(models: list[dict[str, Any]], output_format: str) -> None:
    if output_format == "json":
        print(json.dumps(models, ensure_ascii=False, indent=2))
        return

    print("| Repo ID | Cache Dir | Runtime Dir | Shards | Index |")
    print("| --- | --- | --- | --- | --- |")
    for item in models:
        print(
            "| {repo_id} | {cache_dir} | {runtime_dir} | {shard_count} | {has_index} |".format(
                repo_id=item["repo_id"],
                cache_dir=item["cache_dir"],
                runtime_dir=item["runtime_dir"] or "",
                shard_count=item["shard_count"],
                has_index="yes" if item["has_index"] else "no",
            )
        )


def require_api_key(args: argparse.Namespace) -> str:
    api_key = load_api_key(args.api_key, getattr(args, "auth_path", None))
    if not api_key:
        raise RuntimeError(
            "no API key found; use --api-key, set OPENAI_API_KEY, or create .codex/auth.json"
        )
    return api_key


def cmd_local_models(args: argparse.Namespace) -> int:
    models = list_local_models(args.cache_root)
    print_local_models(models, args.format)
    return 0


def cmd_list_models(args: argparse.Namespace) -> int:
    api_key = require_api_key(args)
    url = f"{normalize_base_url(args.base_url)}/models"
    payload = request_json("GET", url, api_key=api_key, timeout=args.timeout)

    if args.format == "json":
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    data = payload.get("data", []) if isinstance(payload, dict) else []
    for item in data:
        if not isinstance(item, dict):
            continue
        print(item.get("id", ""))
    return 0


def build_responses_payload(args: argparse.Namespace, prompt: str) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "model": args.model,
        "input": prompt,
        "max_output_tokens": args.max_output_tokens,
    }
    if getattr(args, "reasoning_effort", None):
        payload["reasoning"] = {"effort": args.reasoning_effort}
    return payload


def run_single_response(args: argparse.Namespace, prompt: str) -> dict[str, Any]:
    api_key = require_api_key(args)
    url = f"{normalize_base_url(args.base_url)}/responses"
    payload = build_responses_payload(args, prompt)
    response = request_json("POST", url, api_key=api_key, payload=payload, timeout=args.timeout)
    output_text = extract_output_text(response)
    return {
        "model": args.model,
        "prompt": prompt,
        "output_text": output_text,
        "response": response,
    }


def cmd_smoke_test(args: argparse.Namespace) -> int:
    result = run_single_response(args, args.prompt)
    if args.format == "json":
        print(json.dumps(result["response"], ensure_ascii=False, indent=2))
        return 0

    print(f"model: {result['model']}")
    print("prompt:")
    print(result["prompt"])
    print()
    print("output:")
    print(result["output_text"])
    return 0


def load_prompts(input_file: str) -> list[dict[str, Any]]:
    path = Path(input_file).expanduser()
    if not path.exists():
        raise RuntimeError(f"input file does not exist: {path}")

    rows: list[dict[str, Any]] = []
    if path.suffix == ".jsonl":
        with path.open("r", encoding="utf-8") as handle:
            for line_number, raw_line in enumerate(handle, start=1):
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise RuntimeError(f"invalid JSONL at line {line_number}: {exc}") from exc
                if isinstance(item, str):
                    rows.append({"prompt": item})
                    continue
                if not isinstance(item, dict):
                    raise RuntimeError(f"unsupported JSONL value at line {line_number}: {type(item)}")
                prompt = item.get("prompt") or item.get("input")
                if not isinstance(prompt, str) or not prompt.strip():
                    raise RuntimeError(f"missing prompt/input field at line {line_number}")
                rows.append({**item, "prompt": prompt})
        return rows

    with path.open("r", encoding="utf-8") as handle:
        for raw_line in handle:
            prompt = raw_line.strip()
            if prompt:
                rows.append({"prompt": prompt})
    return rows


def cmd_generate_data(args: argparse.Namespace) -> int:
    prompts = load_prompts(args.input_file)
    if args.limit is not None:
        prompts = prompts[: args.limit]

    output_path = Path(args.output_file).expanduser()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with output_path.open("w", encoding="utf-8") as handle:
        for index, item in enumerate(prompts, start=1):
            result = run_single_response(args, item["prompt"])
            record = {
                **{k: v for k, v in item.items() if k != "prompt"},
                "prompt": item["prompt"],
                "output_text": result["output_text"],
                "model": args.model,
                "response_id": result["response"].get("id") if isinstance(result["response"], dict) else None,
            }
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            eprint(f"wrote sample {index}/{len(prompts)}")

    print(str(output_path))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Helpers for Codex custom-provider configuration, model registry, and sample generation."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    local_parser = subparsers.add_parser("local-models", help="Scan local Hugging Face cache directories.")
    local_parser.add_argument("--cache-root", default=DEFAULT_CACHE_ROOT)
    local_parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    local_parser.set_defaults(func=cmd_local_models)

    list_parser = subparsers.add_parser("list-models", help="List remote models from /models.")
    list_parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    list_parser.add_argument("--api-key")
    list_parser.add_argument("--auth-path")
    list_parser.add_argument("--format", choices=("text", "json"), default="text")
    list_parser.add_argument("--timeout", type=int, default=120)
    list_parser.set_defaults(func=cmd_list_models)

    smoke_parser = subparsers.add_parser("smoke-test", help="Send a single Responses API request.")
    smoke_parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    smoke_parser.add_argument("--api-key")
    smoke_parser.add_argument("--auth-path")
    smoke_parser.add_argument("--model", required=True)
    smoke_parser.add_argument("--prompt", default="Reply with the single word: ready")
    smoke_parser.add_argument("--max-output-tokens", type=int, default=128)
    smoke_parser.add_argument("--reasoning-effort", choices=("minimal", "low", "medium", "high"))
    smoke_parser.add_argument("--format", choices=("text", "json"), default="text")
    smoke_parser.add_argument("--timeout", type=int, default=120)
    smoke_parser.set_defaults(func=cmd_smoke_test)

    data_parser = subparsers.add_parser("generate-data", help="Generate JSONL outputs from prompts.")
    data_parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    data_parser.add_argument("--api-key")
    data_parser.add_argument("--auth-path")
    data_parser.add_argument("--model", required=True)
    data_parser.add_argument("--input-file", required=True)
    data_parser.add_argument("--output-file", required=True)
    data_parser.add_argument("--limit", type=int)
    data_parser.add_argument("--max-output-tokens", type=int, default=512)
    data_parser.add_argument("--reasoning-effort", choices=("minimal", "low", "medium", "high"))
    data_parser.add_argument("--timeout", type=int, default=120)
    data_parser.set_defaults(func=cmd_generate_data)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return args.func(args)
    except RuntimeError as exc:
        eprint(f"error: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
