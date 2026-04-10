# Palmetto Env + GPU/CUDA Checklist

1. Confirm env path uses `/scratch/$USER/envs/<env_name>`.
2. Confirm node class (`login` vs `compute`).
3. Check `nvidia-smi -L` for visible GPUs.
4. Check `nvcc --version` for toolkit visibility (optional for runtime-only setups).
5. Check framework GPU runtime (for PyTorch: `torch.cuda.is_available()`).
6. If mismatch persists, compare driver CUDA version from `nvidia-smi` with framework build.
