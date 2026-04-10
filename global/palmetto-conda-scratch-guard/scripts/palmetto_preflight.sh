#!/usr/bin/env bash
set -euo pipefail

host="$(hostname 2>/dev/null || true)"
node_class="unknown"
case "$host" in
  slogin*|login*) node_class="login" ;;
  node*|*compute*|c* ) node_class="compute" ;;
  * ) node_class="unknown" ;;
esac

echo "HOSTNAME=$host"
echo "NODE_CLASS=$node_class"

if command -v nvidia-smi >/dev/null 2>&1; then
  gpu_count="$(nvidia-smi -L 2>/dev/null | wc -l | tr -d ' ')"
  echo "NVIDIA_SMI=present"
  echo "GPU_COUNT=$gpu_count"
  nvidia-smi --query-gpu=name,driver_version,cuda_version --format=csv,noheader 2>/dev/null || true
else
  echo "NVIDIA_SMI=missing"
  echo "GPU_COUNT=0"
fi

if command -v nvcc >/dev/null 2>&1; then
  echo "NVCC=present"
  nvcc --version | tail -n 1
else
  echo "NVCC=missing"
fi

if command -v python >/dev/null 2>&1; then
  python - <<'PY'
import sys
print(f"PYTHON={sys.version.split()[0]}")
try:
    import torch
    print(f"TORCH={torch.__version__}")
    print(f"TORCH_CUDA_AVAILABLE={torch.cuda.is_available()}")
    if torch.cuda.is_available():
        print(f"TORCH_GPU_COUNT={torch.cuda.device_count()}")
except Exception as e:
    print(f"TORCH_CHECK_ERROR={e}")
PY
else
  echo "PYTHON=missing"
fi

echo "CONDA_DEFAULT_ENV=${CONDA_DEFAULT_ENV:-}"
echo "CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-}"
