#!/usr/bin/env python3
"""
Summarize Palmetto GPU usage and give immediate card-count suggestions.
"""

from __future__ import annotations

import argparse
import glob
import os
import re
import subprocess
import sys
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterable, List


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
class Node:
    name: str
    partitions: List[str]
    state: str
    gpu_type: str
    total_gpus: int
    alloc_gpus: int
    total_cpus: int
    alloc_cpus: int
    total_mem_mb: int
    alloc_mem_mb: int

    @property
    def free_gpus(self) -> int:
        return max(0, self.total_gpus - self.alloc_gpus)

    @property
    def free_cpus(self) -> int:
        return max(0, self.total_cpus - self.alloc_cpus)

    @property
    def free_mem_mb(self) -> int:
        return max(0, self.total_mem_mb - self.alloc_mem_mb)


def run(cmd: List[str], env: Dict[str, str]) -> str:
    result = subprocess.run(cmd, check=True, capture_output=True, text=True, env=env)
    return result.stdout


def ensure_scontrol_env() -> Dict[str, str]:
    env = os.environ.copy()
    try:
        run(["scontrol", "show", "config"], env)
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
    env["LD_LIBRARY_PATH"] = f"{hack_dir}:/usr/lib64:{env.get('LD_LIBRARY_PATH', '')}".rstrip(":")
    run(["scontrol", "show", "config"], env)
    return env


def parse_state(text: str) -> str:
    state = text.split("+", 1)[0].upper()
    state = state.split("*", 1)[0]
    return state


def parse_gres(text: str) -> tuple[str, int]:
    if text == "(null)":
        return "", 0
    match = re.search(r"gpu:([a-zA-Z0-9_]+):(\d+)", text)
    if not match:
        return "", 0
    return match.group(1).lower(), int(match.group(2))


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


def parse_nodes(raw: str) -> List[Node]:
    blocks = [block.strip() for block in raw.split("\n\n") if block.strip()]
    nodes: List[Node] = []
    for block in blocks:
        data = "\n".join(line.rstrip() for line in block.splitlines())
        name_match = re.search(r"NodeName=(\S+)", data)
        if not name_match:
            continue
        gres_match = re.search(r"Gres=(\S+)", data)
        gpu_type, total_gpus = parse_gres(gres_match.group(1) if gres_match else "(null)")
        if not gpu_type or total_gpus <= 0:
            continue
        partitions = re.search(r"Partitions=(\S+)", data).group(1).split(",")
        state = parse_state(re.search(r"State=(\S+)", data).group(1))
        total_cpus = int(re.search(r"CPUTot=(\d+)", data).group(1))
        alloc_cpus = int(re.search(r"CPUAlloc=(\d+)", data).group(1))
        total_mem_mb = int(re.search(r"RealMemory=(\d+)", data).group(1))
        alloc_mem_mb = int(re.search(r"AllocMem=(\d+)", data).group(1))
        alloc_tres_text = re.search(r"AllocTRES=(.*)", data).group(1).strip()
        alloc_tres = parse_tres_map(alloc_tres_text)
        alloc_gpus = alloc_tres.get(f"gres/gpu:{gpu_type}", alloc_tres.get("gres/gpu", 0))
        nodes.append(
            Node(
                name=name_match.group(1),
                partitions=partitions,
                state=state,
                gpu_type=gpu_type,
                total_gpus=total_gpus,
                alloc_gpus=alloc_gpus,
                total_cpus=total_cpus,
                alloc_cpus=alloc_cpus,
                total_mem_mb=total_mem_mb,
                alloc_mem_mb=alloc_mem_mb,
            )
        )
    return nodes


@lru_cache(maxsize=512)
def expand_hostlist(nodelist: str, ld_library_path: str) -> tuple[str, ...]:
    env = os.environ.copy()
    if ld_library_path:
        env["LD_LIBRARY_PATH"] = ld_library_path
    output = run(["scontrol", "show", "hostnames", nodelist], env)
    return tuple(line.strip() for line in output.splitlines() if line.strip())


def collect_running_alloc(partition: str, gpu_type: str, env: Dict[str, str]) -> Dict[str, int]:
    output = run(
        ["squeue", "-h", "-p", partition, "-t", "R", "-O", "nodelist:64,tres-per-node:48,tres-alloc:64"],
        env,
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
        hosts = list(expand_hostlist(nodelist, env.get("LD_LIBRARY_PATH", "")))
        if not hosts:
            continue
        if per_node_gpu == 0 and total_gpu % len(hosts) == 0:
            per_node_gpu = total_gpu // len(hosts)
        if per_node_gpu == 0:
            continue
        for host in hosts:
            alloc[host] = alloc.get(host, 0) + per_node_gpu
    return alloc


def mem_mb_to_text(mem_mb: int) -> str:
    if mem_mb % 1024 == 0:
        return f"{mem_mb // 1024}G"
    return f"{mem_mb}M"


def format_node(node: Node) -> str:
    return (
        f"{node.name}: free {node.free_gpus}/{node.total_gpus} {node.gpu_type}, "
        f"{node.free_cpus} CPU, {mem_mb_to_text(node.free_mem_mb)} mem, state={node.state}"
    )


def advise_for_request(nodes: List[Node], gpu_count: int) -> str:
    candidates = [node for node in nodes if node.free_gpus >= gpu_count]
    if not candidates:
        return f"{gpu_count} GPU: no single-node fit right now"
    candidates.sort(
        key=lambda node: (
            node.free_gpus == node.total_gpus,
            node.free_gpus,
            node.free_cpus,
            node.free_mem_mb,
        ),
        reverse=True,
    )
    best = candidates[0]
    gpu_type = best.gpu_type
    idle = "idle" if best.free_gpus == best.total_gpus else "fragmented"
    return (
        f"{gpu_count} GPU: prefer {gpu_type} now; best visible node is {best.name} "
        f"with {best.free_gpus} free GPUs ({idle})"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Summarize Palmetto GPU usage and advise current card choices.")
    parser.add_argument("--partition", default="work1", help="Partition to inspect. Default: work1")
    parser.add_argument("--show-top", type=int, default=3, help="How many candidate nodes to show per GPU type")
    args = parser.parse_args()

    env = ensure_scontrol_env()
    nodes = [node for node in parse_nodes(run(["scontrol", "show", "nodes"], env)) if args.partition in node.partitions]
    if not nodes:
        print(f"No GPU nodes found in partition {args.partition}.")
        return 1

    gpu_types = sorted({node.gpu_type for node in nodes})
    for gpu_type in gpu_types:
        alloc = collect_running_alloc(args.partition, gpu_type, env)
        for node in nodes:
            if node.gpu_type == gpu_type:
                node.alloc_gpus = max(node.alloc_gpus, alloc.get(node.name, 0))

    by_type: Dict[str, List[Node]] = defaultdict(list)
    for node in nodes:
        if node.state in UNFIT_STATES:
            continue
        by_type[node.gpu_type].append(node)

    print(f"Palmetto GPU usage summary for partition {args.partition}")
    print("")
    for gpu_type in sorted(by_type):
        group = by_type[gpu_type]
        total_nodes = len(group)
        idle_nodes = sum(1 for node in group if node.free_gpus == node.total_gpus)
        full_nodes = sum(1 for node in group if node.free_gpus == 0)
        mixed_nodes = total_nodes - idle_nodes - full_nodes
        total_gpus = sum(node.total_gpus for node in group)
        free_gpus = sum(node.free_gpus for node in group)
        fit1 = sum(1 for node in group if node.free_gpus >= 1)
        fit2 = sum(1 for node in group if node.free_gpus >= 2)
        fit4 = sum(1 for node in group if node.free_gpus >= 4)
        fit8 = sum(1 for node in group if node.free_gpus >= 8)
        max_free = max(node.free_gpus for node in group)
        print(f"{gpu_type.upper()}")
        print(
            f"- nodes={total_nodes} idle={idle_nodes} mixed={mixed_nodes} full={full_nodes} "
            f"total_gpu={total_gpus} free_gpu={free_gpus} max_free_on_one_node={max_free}"
        )
        print(f"- single-node fits: >=1:{fit1} >=2:{fit2} >=4:{fit4} >=8:{fit8}")
        candidates = sorted(group, key=lambda node: (node.free_gpus, node.free_cpus, node.free_mem_mb), reverse=True)
        for node in candidates[: args.show_top]:
            print(f"  - {format_node(node)}")
        print("")

    all_nodes = [node for group in by_type.values() for node in group]
    print("Current card suggestions")
    for gpu_count in (1, 2, 4, 8):
        print(f"- {advise_for_request(all_nodes, gpu_count)}")

    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
