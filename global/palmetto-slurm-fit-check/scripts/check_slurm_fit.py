#!/usr/bin/env python3
"""
Check whether a Palmetto Slurm GPU request fits current node fragmentation.

Typical usage:
  python check_slurm_fit.py --sbatch-script /path/to/job.sbatch
  python check_slurm_fit.py --partition work1 --gpu-type h100 --gpus 4 --cpus 64 --mem 512G
"""

from __future__ import annotations

import argparse
import glob
import math
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterable, List, Optional


CPU_PER_GPU_DEFAULTS = {
    "h100": 12,
    "h200": 12,
    "a100": 12,
    "l40s": 12,
    "l40": 12,
    "rtx_6000": 12,
    "v100": 12,
    "v100s": 12,
    "a40": 10,
    "p100": 8,
    "k40": 8,
    "k20": 8,
    "gtx_1080": 8,
}


UNFIT_STATES = {
    "DOWN",
    "DRAIN",
    "DRAINED",
    "FAIL",
    "FAILING",
    "FUTURE",
    "MAINT",
    "NOT_RESPONDING",
    "POWER_DOWN",
    "POWERED_DOWN",
}


@dataclass
class Request:
    partition: str
    gpu_type: str
    gpus: int
    cpus: int
    mem_mb: int
    mem_text: str
    nodes: int


@dataclass
class Node:
    name: str
    partitions: List[str]
    state: str
    total_cpus: int
    alloc_cpus: int
    total_mem_mb: int
    alloc_mem_mb: int
    total_gpus: int
    gpu_type: str
    alloc_gpus: int

    @property
    def free_cpus(self) -> int:
        return max(0, self.total_cpus - self.alloc_cpus)

    @property
    def free_mem_mb(self) -> int:
        return max(0, self.total_mem_mb - self.alloc_mem_mb)

    @property
    def free_gpus(self) -> int:
        return max(0, self.total_gpus - self.alloc_gpus)


def run(cmd: List[str], env: Optional[Dict[str, str]] = None) -> str:
    result = subprocess.run(
        cmd,
        check=True,
        capture_output=True,
        text=True,
        env=env,
    )
    return result.stdout


def ensure_scontrol_env() -> Dict[str, str]:
    env = os.environ.copy()
    try:
        run(["scontrol", "show", "config"], env=env)
        return env
    except Exception:
        pass

    hack_dir = Path("/tmp/slurm-libhack")
    hack_dir.mkdir(parents=True, exist_ok=True)
    candidates = []
    candidates.extend(glob.glob("/scratch/gguo/envs/*/lib/libhistory.so.8*"))
    candidates.extend(glob.glob("/software/external/xcrysden/lib/libhistory.so.*"))
    candidates = [c for c in candidates if Path(c).is_file()]
    if not candidates:
        raise RuntimeError("Unable to find a libhistory candidate for scontrol.")
    target = sorted(candidates)[0]
    link_path = hack_dir / "libhistory.so.7"
    if link_path.exists() or link_path.is_symlink():
        link_path.unlink()
    link_path.symlink_to(target)
    ld_library_path = env.get("LD_LIBRARY_PATH", "")
    env["LD_LIBRARY_PATH"] = f"{hack_dir}:/usr/lib64:{ld_library_path}".rstrip(":")
    run(["scontrol", "show", "config"], env=env)
    return env


def parse_mem_to_mb(text: str) -> int:
    text = text.strip()
    match = re.fullmatch(r"(\d+)([KMGTP]?)", text, re.IGNORECASE)
    if not match:
        raise ValueError(f"Unsupported memory format: {text}")
    value = int(match.group(1))
    unit = match.group(2).upper() or "M"
    factors = {
        "K": 1 / 1024,
        "M": 1,
        "G": 1024,
        "T": 1024 * 1024,
        "P": 1024 * 1024 * 1024,
    }
    return int(value * factors[unit])


def mem_mb_to_text(mem_mb: int) -> str:
    if mem_mb % (1024 * 1024) == 0:
        return f"{mem_mb // (1024 * 1024)}T"
    if mem_mb % 1024 == 0:
        return f"{mem_mb // 1024}G"
    return f"{mem_mb}M"


def parse_sbatch_script(path: Path) -> Request:
    partition = "work1"
    gpu_type = None
    gpus = None
    cpus = None
    mem_text = None
    nodes = 1
    for raw_line in path.read_text().splitlines():
        line = raw_line.strip()
        if not line.startswith("#SBATCH"):
            continue
        if "--partition=" in line:
            partition = line.split("--partition=", 1)[1].strip()
        elif re.search(r"#SBATCH\s+-p\s+\S+", line):
            partition = re.split(r"\s+", line, maxsplit=2)[2].strip()
        elif "--gres=" in line:
            gres = line.split("--gres=", 1)[1].strip()
            match = re.fullmatch(r"gpu:([a-zA-Z0-9_]+):(\d+)", gres)
            if not match:
                raise ValueError(f"Unsupported --gres format: {gres}")
            gpu_type = match.group(1).lower()
            gpus = int(match.group(2))
        elif "--cpus-per-task=" in line:
            cpus = int(line.split("--cpus-per-task=", 1)[1].strip())
        elif "--mem=" in line:
            mem_text = line.split("--mem=", 1)[1].strip()
        elif re.search(r"#SBATCH\s+-N\s+\d+", line):
            nodes = int(re.split(r"\s+", line, maxsplit=2)[2].strip())

    missing = [
        key
        for key, value in {
            "gpu_type": gpu_type,
            "gpus": gpus,
            "cpus": cpus,
            "mem": mem_text,
        }.items()
        if value is None
    ]
    if missing:
        raise ValueError(f"Missing SBATCH directives in {path}: {', '.join(missing)}")

    return Request(
        partition=partition,
        gpu_type=gpu_type,
        gpus=gpus,
        cpus=cpus,
        mem_mb=parse_mem_to_mb(mem_text),
        mem_text=mem_text,
        nodes=nodes,
    )


def parse_tres_map(text: str) -> Dict[str, int]:
    values: Dict[str, int] = {}
    if not text:
        return values
    for item in text.split(","):
        if "=" not in item:
            continue
        key, value = item.split("=", 1)
        key = key.strip()
        value = value.strip()
        if value.isdigit():
            values[key] = int(value)
    return values


def parse_gres(text: str) -> tuple[str, int]:
    if text == "(null)":
        return "", 0
    match = re.search(r"gpu:([a-zA-Z0-9_]+):(\d+)", text)
    if not match:
        return "", 0
    return match.group(1).lower(), int(match.group(2))


def parse_gpu_count_from_tres(text: str, gpu_type: str) -> int:
    if not text or text == "N/A":
        return 0
    type_match = re.search(rf"gres/gpu:{re.escape(gpu_type)}(?:[:=])(\d+)", text)
    if type_match:
        return int(type_match.group(1))
    generic_match = re.search(r"gres/gpu(?:[:=])(\d+)", text)
    if generic_match:
        return int(generic_match.group(1))
    return 0


def parse_state(text: str) -> str:
    state = text.split("+", 1)[0].upper()
    state = state.split("*", 1)[0]
    return state


def parse_nodes(raw: str) -> List[Node]:
    blocks = [block.strip() for block in raw.split("\n\n") if block.strip()]
    nodes: List[Node] = []
    for block in blocks:
        lines = [line.rstrip() for line in block.splitlines()]
        first = lines[0]
        name_match = re.search(r"NodeName=(\S+)", first)
        if not name_match:
            continue
        name = name_match.group(1)
        data = "\n".join(lines)

        partitions_match = re.search(r"Partitions=(\S+)", data)
        partitions = partitions_match.group(1).split(",") if partitions_match else []
        state_match = re.search(r"State=(\S+)", data)
        state = parse_state(state_match.group(1)) if state_match else "UNKNOWN"
        total_cpus = int(re.search(r"CPUTot=(\d+)", data).group(1))
        alloc_cpus = int(re.search(r"CPUAlloc=(\d+)", data).group(1))
        total_mem_mb = int(re.search(r"RealMemory=(\d+)", data).group(1))
        alloc_mem_mb = int(re.search(r"AllocMem=(\d+)", data).group(1))
        gres_match = re.search(r"Gres=(\S+)", data)
        gpu_type, total_gpus = parse_gres(gres_match.group(1) if gres_match else "(null)")
        alloc_tres_match = re.search(r"AllocTRES=(.*)", data)
        alloc_tres = parse_tres_map(alloc_tres_match.group(1).strip() if alloc_tres_match else "")
        alloc_gpus = alloc_tres.get(f"gres/gpu:{gpu_type}", alloc_tres.get("gres/gpu", 0))
        nodes.append(
            Node(
                name=name,
                partitions=partitions,
                state=state,
                total_cpus=total_cpus,
                alloc_cpus=alloc_cpus,
                total_mem_mb=total_mem_mb,
                alloc_mem_mb=alloc_mem_mb,
                total_gpus=total_gpus,
                gpu_type=gpu_type,
                alloc_gpus=alloc_gpus,
            )
        )
    return nodes


@lru_cache(maxsize=512)
def _expand_hostlist_cached(nodelist: str, ld_library_path: str) -> tuple[str, ...]:
    env = os.environ.copy()
    if ld_library_path:
        env["LD_LIBRARY_PATH"] = ld_library_path
    output = run(["scontrol", "show", "hostnames", nodelist], env=env)
    return tuple(line.strip() for line in output.splitlines() if line.strip())


def expand_hostlist(nodelist: str, env: Dict[str, str]) -> List[str]:
    nodelist = nodelist.strip()
    if not nodelist:
        return []
    return list(_expand_hostlist_cached(nodelist, env.get("LD_LIBRARY_PATH", "")))


def collect_running_gpu_alloc(partition: str, gpu_type: str, env: Dict[str, str]) -> Dict[str, int]:
    output = run(
        [
            "squeue",
            "-h",
            "-p",
            partition,
            "-t",
            "R",
            "-O",
            "nodelist:64,tres-per-node:48,tres-alloc:64",
        ],
        env=env,
    )
    alloc: Dict[str, int] = {}
    for line in output.splitlines():
        if not line.strip():
            continue
        nodelist = line[:64].strip()
        tres_per_node = line[64:112].strip()
        tres_alloc = line[112:].strip()
        per_node_gpu = parse_gpu_count_from_tres(tres_per_node, gpu_type)
        total_gpu = parse_gpu_count_from_tres(tres_alloc, gpu_type)
        if per_node_gpu == 0 and total_gpu == 0:
            continue
        hosts = expand_hostlist(nodelist, env)
        if not hosts:
            continue
        if per_node_gpu == 0:
            if total_gpu and total_gpu % len(hosts) == 0:
                per_node_gpu = total_gpu // len(hosts)
        if per_node_gpu == 0:
            continue
        for host in hosts:
            alloc[host] = alloc.get(host, 0) + per_node_gpu
    return alloc


def choose_nodes(nodes: Iterable[Node], request: Request) -> List[Node]:
    results = []
    for node in nodes:
        if request.partition not in node.partitions:
            continue
        if node.gpu_type != request.gpu_type:
            continue
        if node.state in UNFIT_STATES:
            continue
        results.append(node)
    return results


def round_down(value: int, step: int) -> int:
    if value <= 0:
        return 0
    return (value // step) * step


def format_node_line(node: Node) -> str:
    return (
        f"{node.name}: free {node.free_gpus}/{node.total_gpus} {node.gpu_type}, "
        f"{node.free_cpus} CPU, {mem_mb_to_text(node.free_mem_mb)} mem, state={node.state}"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Check Palmetto Slurm resource fit before submit.")
    parser.add_argument("--sbatch-script", type=Path, help="SBATCH script to inspect.")
    parser.add_argument("--partition", help="Slurm partition, e.g. work1.")
    parser.add_argument("--gpu-type", help="GPU type, e.g. h100 or a100.")
    parser.add_argument("--gpus", type=int, help="GPUs requested per node.")
    parser.add_argument("--cpus", type=int, help="CPUs requested per task / node.")
    parser.add_argument("--mem", help="Memory requested, e.g. 512G.")
    parser.add_argument("--nodes", type=int, default=1, help="Nodes requested. Default: 1.")
    parser.add_argument("--cpus-per-gpu", type=int, help="Override heuristic CPUs per GPU.")
    parser.add_argument("--cpu-step", type=int, default=4, help="Round CPU recommendations to this step.")
    parser.add_argument("--show-top", type=int, default=5, help="Show up to this many candidate nodes.")
    return parser


def resolve_request(args: argparse.Namespace) -> Request:
    if args.sbatch_script:
        return parse_sbatch_script(args.sbatch_script)

    missing = [
        key
        for key, value in {
            "partition": args.partition,
            "gpu_type": args.gpu_type,
            "gpus": args.gpus,
            "cpus": args.cpus,
            "mem": args.mem,
        }.items()
        if value is None
    ]
    if missing:
        raise ValueError(f"Missing required arguments: {', '.join(missing)}")

    return Request(
        partition=args.partition,
        gpu_type=args.gpu_type.lower(),
        gpus=args.gpus,
        cpus=args.cpus,
        mem_mb=parse_mem_to_mb(args.mem),
        mem_text=args.mem,
        nodes=args.nodes,
    )


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    request = resolve_request(args)
    if request.nodes != 1:
        print("This checker currently supports single-node fits only.")
        return 4

    env = ensure_scontrol_env()
    raw_nodes = run(["scontrol", "show", "nodes"], env=env)
    squeue_gpu_alloc = collect_running_gpu_alloc(request.partition, request.gpu_type, env)
    nodes = choose_nodes(parse_nodes(raw_nodes), request)
    for node in nodes:
        node.alloc_gpus = max(node.alloc_gpus, squeue_gpu_alloc.get(node.name, 0))
    if not nodes:
        print(f"No nodes with gpu:{request.gpu_type} found in partition {request.partition}.")
        return 5

    exact_fit = [
        node
        for node in nodes
        if node.free_gpus >= request.gpus
        and node.free_cpus >= request.cpus
        and node.free_mem_mb >= request.mem_mb
    ]
    same_gpu_mem = [
        node
        for node in nodes
        if node.free_gpus >= request.gpus and node.free_mem_mb >= request.mem_mb
    ]
    same_gpu_only = [node for node in nodes if node.free_gpus >= request.gpus]

    cpus_per_gpu = args.cpus_per_gpu or CPU_PER_GPU_DEFAULTS.get(request.gpu_type, 12)
    heuristic_cpu = round_down(cpus_per_gpu * request.gpus, args.cpu_step)
    max_fit_cpu = max((node.free_cpus for node in same_gpu_mem), default=0)
    max_fit_cpu = round_down(max_fit_cpu, args.cpu_step)
    target_cpu = heuristic_cpu or request.cpus

    print("Requested resources")
    print(
        f"- partition={request.partition} gpu={request.gpus}x{request.gpu_type} "
        f"cpu={request.cpus} mem={request.mem_text} nodes={request.nodes}"
    )
    print("")

    if exact_fit:
        print("Fit verdict: CAN_RUN_NOW")
        print(f"- exact-fit nodes: {', '.join(node.name for node in exact_fit[:args.show_top])}")
        if request.cpus > heuristic_cpu > 0:
            print(
                f"- CPU request is likely higher than needed; heuristic recommendation is {heuristic_cpu} "
                f"CPU for {request.gpus}x{request.gpu_type}"
            )
        print("- matching nodes:")
        for node in exact_fit[:args.show_top]:
            print(f"  - {format_node_line(node)}")
        return 0

    if same_gpu_mem:
        if max_fit_cpu >= target_cpu > 0:
            print("Fit verdict: LOWER_CPU_AND_RESUBMIT")
            print(
                f"- no node currently fits cpu={request.cpus}, but the same gpu/mem request can fit "
                f"after lowering cpus-per-task"
            )
            print(f"- fit-now CPU ceiling: {max_fit_cpu}")
            print(f"- heuristic training CPU target: {target_cpu}")
            print(f"- recommended cpus-per-task: {target_cpu}")
            print("- candidate nodes:")
            for node in sorted(same_gpu_mem, key=lambda item: item.free_cpus, reverse=True)[: args.show_top]:
                print(f"  - {format_node_line(node)}")
            return 2

        print("Fit verdict: CPU_CONSTRAINED_FIT_ONLY")
        print(
            f"- the gpu/mem request can technically start now, but only up to {max_fit_cpu} CPU, "
            f"which is below the heuristic target of {target_cpu}"
        )
        print(
            f"- if throughput matters, wait for at least {target_cpu} CPU headroom on a matching node"
        )
        print(
            f"- if immediate start matters more than throughput, lower cpus-per-task to <= {max_fit_cpu}"
        )
        print("- candidate nodes:")
        for node in sorted(same_gpu_mem, key=lambda item: item.free_cpus, reverse=True)[: args.show_top]:
            print(f"  - {format_node_line(node)}")
        return 7

    if same_gpu_only:
        print("Fit verdict: WAIT_OR_REDUCE_MEMORY")
        print(
            f"- nodes with at least {request.gpus}x{request.gpu_type} exist, "
            f"but none have enough free memory for {request.mem_text}"
        )
        print("- candidate nodes:")
        for node in sorted(same_gpu_only, key=lambda item: item.free_mem_mb, reverse=True)[: args.show_top]:
            print(f"  - {format_node_line(node)}")
        return 3

    print("Fit verdict: WAIT_FOR_GPUS")
    print(f"- no current node in {request.partition} has {request.gpus} free {request.gpu_type} GPUs")
    print("- top nodes by free GPU count:")
    for node in sorted(nodes, key=lambda item: (item.free_gpus, item.free_cpus), reverse=True)[: args.show_top]:
        print(f"  - {format_node_line(node)}")
    return 6


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
