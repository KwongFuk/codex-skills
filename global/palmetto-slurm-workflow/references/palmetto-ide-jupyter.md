# Palmetto IDE and Jupyter

## PyCharm Remote Interpreter via Slurm Wrapper

Example wrapper script (`pygpu`):

```bash
#!/usr/bin/env bash
PARTITION=interact
GRES="gpu:h100:1"
MEM=32G
TIME=02:00:00
PYTHON="/scratch/<username>/envs/<env>/bin/python"

if [ $# -lt 1 ]; then
  echo "Usage: $0 /abs/path/to/script.py [args...]"
  exit 1
fi

SCRIPT="$1"; shift
exec srun -p "$PARTITION" --gres="$GRES" --mem="$MEM" -t "$TIME" \
  "$PYTHON" "$SCRIPT" "$@"
```

Then:

```bash
chmod +x pygpu
```

Use this wrapper as interpreter launcher in PyCharm remote settings.

## Jupyter on Compute Node

Allocate node:

```bash
salloc --gpus a100:2 --cpus-per-task 4 --mem 64G --time 12:00:00
```

Start Jupyter on allocated node:

```bash
module load anaconda3
conda activate /scratch/<username>/envs/<env>
jupyter lab --no-browser --ip=127.0.0.1 --port=8888
```

Local SSH tunnel from laptop:

```bash
ssh -J <username>@slogin.palmetto.clemson.edu \
  <username>@<compute-node>.palmetto.clemson.edu \
  -L 8888:127.0.0.1:8888 \
  -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=60 -o ServerAliveCountMax=3
```

Open `http://127.0.0.1:8888/lab?token=...` locally.

## Failure Checks

- Port already used: change local side (`-L 8890:127.0.0.1:8888`).
- Token rejected: restart Jupyter and use fresh URL.
- No GPU in notebook: verify you are on allocated compute node, not login node.
