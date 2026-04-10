# Palmetto Core

## Login

```bash
ssh <username>@slogin.palmetto.clemson.edu
```

Use `#` for comments in `~/.ssh/config` (not `%`):

```sshconfig
Host palmetto
  HostName slogin.palmetto.clemson.edu
  User <username>
  PreferredAuthentications keyboard-interactive,password
  ServerAliveInterval 30
  ServerAliveCountMax 4
  ControlMaster auto
  ControlPersist 600
  ControlPath ~/.ssh/cm-%C
```

## Slurm Basics

Interactive allocation:

```bash
salloc --gpus a100:1 --cpus-per-task 4 --mem 16G --time 02:00:00
```

Interactive shell with `srun`:

```bash
srun --gpus a100:1 --cpus-per-task 4 --mem 16G --time 01:00:00 --pty bash
```

GPU visibility:

```bash
sinfo -O "NodeList:20,CPUs:8,Memory:10,Gres:20,GresUsed:30"
```

Batch submission:

```bash
sbatch train.sbatch
squeue -u "$USER"
```

## Environment Setup Pattern

```bash
module load anaconda3
conda create -n <env> python=3.10 -y
conda activate <env>
pip install -U pip
```

If cluster provides Miniforge instead:

```bash
module load miniforge3
source activate /path/to/env
```

## File Sync Patterns

From laptop to cluster:

```bash
scp -r ./ <username>@login.palmetto.clemson.edu:~/workshop/
```

From cluster to laptop:

```bash
scp -r <username>@login.palmetto.clemson.edu:~/workshop/results ./
```

## Guardrails

- Keep login node light: edit, submit, monitor, sync.
- Run installs and compute-heavy work on allocated compute nodes when possible.
- Store large artifacts in `$SCRATCH`, not `$HOME`.
