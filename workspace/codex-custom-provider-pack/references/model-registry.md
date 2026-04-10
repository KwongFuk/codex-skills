# Model Registry

Refresh this file when remote offerings or local cache state changes.

## Hosted Models

The following hosted models were provided by the user note for the `https://api.mol.us.ci/v1` endpoint.

| Model | Category | Source |
| --- | --- | --- |
| `gpt-5.1` | hosted | user note |
| `gpt-5.1-codex` | hosted | user note |
| `gpt-5.1-codex-mini` | hosted | user note |
| `gpt-5.1-codex-max` | hosted | user note |
| `gpt-5.2` | hosted | user note |
| `gpt-5.2-codex` | hosted | user note |
| `gpt-5.3-codex` | hosted | user note |
| `gpt-5.4` | hosted | user note |

Use the helper script to confirm what the live `/models` endpoint currently returns:

```bash
python /home/gguo/code/.codex/skills/codex-custom-provider-pack/scripts/codex_provider_helper.py list-models
```

## Local Hugging Face Cache Rules

- Default cache root: `/scratch/gguo/.hf_cache/hub`
- Hugging Face repo cache directories typically map `org/name` to `models--org--name`
- The cache root is useful for discovery.
- The resolved `snapshots/<commit>` directory is usually the safer runtime path for local inference frameworks.

## Current Local Models

Scanned from `/scratch/gguo/.hf_cache/hub` on `2026-03-27T00:59:42Z`.

| Repo ID | Cache Dir | Runtime Snapshot Dir | Shards | Index |
| --- | --- | --- | --- | --- |
| `FreedomIntelligence/HuatuoGPT-Vision-7B-Qwen2.5VL` | `/scratch/gguo/.hf_cache/hub/models--FreedomIntelligence--HuatuoGPT-Vision-7B-Qwen2.5VL` | `/scratch/gguo/.hf_cache/hub/models--FreedomIntelligence--HuatuoGPT-Vision-7B-Qwen2.5VL/snapshots/451ac32400e36cfd07b41b62cbe63e6894895b38` | `0` | `no` |
| `General-Medical-AI/UniMedVL` | `/scratch/gguo/.hf_cache/hub/models--General-Medical-AI--UniMedVL` | `/scratch/gguo/.hf_cache/hub/models--General-Medical-AI--UniMedVL/snapshots/29918cef3ce94a13fe1670145c32a3d1198aec7d` | `0` | `no` |
| `Qwen/Qwen2-7B-Instruct` | `/scratch/gguo/.hf_cache/hub/models--Qwen--Qwen2-7B-Instruct` | `/scratch/gguo/.hf_cache/hub/models--Qwen--Qwen2-7B-Instruct/snapshots/f2826a00ceef68f0f2b946d945ecc0477ce4450c` | `4` | `yes` |
| `Qwen/Qwen2.5-0.5B` | `/scratch/gguo/.hf_cache/hub/models--Qwen--Qwen2.5-0.5B` | `/scratch/gguo/.hf_cache/hub/models--Qwen--Qwen2.5-0.5B/snapshots/060db6499f32faf8b98477b0a26969ef7d8b9987` | `0` | `no` |
| `Qwen/Qwen2.5-14B-Instruct` | `/scratch/gguo/.hf_cache/hub/models--Qwen--Qwen2.5-14B-Instruct` | `/scratch/gguo/.hf_cache/hub/models--Qwen--Qwen2.5-14B-Instruct/snapshots/cf98f3b3bbb457ad9e2bb7baf9a0125b6b88caa8` | `8` | `yes` |
| `Qwen/Qwen2.5-3B` | `/scratch/gguo/.hf_cache/hub/models--Qwen--Qwen2.5-3B` | `/scratch/gguo/.hf_cache/hub/models--Qwen--Qwen2.5-3B/snapshots/3aab1f1954e9cc14eb9509a215f9e5ca08227a9b` | `2` | `yes` |
| `Qwen/Qwen2.5-7B` | `/scratch/gguo/.hf_cache/hub/models--Qwen--Qwen2.5-7B` | `/scratch/gguo/.hf_cache/hub/models--Qwen--Qwen2.5-7B/snapshots/d149729398750b98c0af14eb82c78cfe92750796` | `4` | `yes` |
| `Qwen/Qwen2.5-7B-Instruct` | `/scratch/gguo/.hf_cache/hub/models--Qwen--Qwen2.5-7B-Instruct` | `/scratch/gguo/.hf_cache/hub/models--Qwen--Qwen2.5-7B-Instruct/snapshots/a09a35458c702b33eeacc393d103063234e8bc28` | `4` | `yes` |
| `Qwen/Qwen3-Next-80B-A3B-Instruct` | `/scratch/gguo/.hf_cache/hub/models--Qwen--Qwen3-Next-80B-A3B-Instruct` | `/scratch/gguo/.hf_cache/hub/models--Qwen--Qwen3-Next-80B-A3B-Instruct/snapshots/9c7f2fbe84465e40164a94cc16cd30b6999b0cc7` | `41` | `yes` |
| `Qwen/Qwen3-Next-80B-A3B-Thinking-FP8` | `/scratch/gguo/.hf_cache/hub/models--Qwen--Qwen3-Next-80B-A3B-Thinking-FP8` | `/scratch/gguo/.hf_cache/hub/models--Qwen--Qwen3-Next-80B-A3B-Thinking-FP8/snapshots/1a28d48a94e799860201879be67616b9e21c4bd2` | `8` | `yes` |
| `Qwen/Qwen3-VL-32B-Instruct` | `/scratch/gguo/.hf_cache/hub/models--Qwen--Qwen3-VL-32B-Instruct` | `/scratch/gguo/.hf_cache/hub/models--Qwen--Qwen3-VL-32B-Instruct/snapshots/0cfaf48183f594c314753d30a4c4974bc75f3ccb` | `14` | `yes` |
| `Qwen/Qwen3-VL-8B-Instruct` | `/scratch/gguo/.hf_cache/hub/models--Qwen--Qwen3-VL-8B-Instruct` | `/scratch/gguo/.hf_cache/hub/models--Qwen--Qwen3-VL-8B-Instruct/snapshots/0c351dd01ed87e9c1b53cbc748cba10e6187ff3b` | `4` | `yes` |
| `Qwen/Qwen3-VL-Embedding-8B` | `/scratch/gguo/.hf_cache/hub/models--Qwen--Qwen3-VL-Embedding-8B` | `/scratch/gguo/.hf_cache/hub/models--Qwen--Qwen3-VL-Embedding-8B/snapshots/418d03899aeb9d954e776dfa762006616519a914` | `4` | `yes` |
| `ZJU-AI4H/Hulu-Med-7B` | `/scratch/gguo/.hf_cache/hub/models--ZJU-AI4H--Hulu-Med-7B` | `/scratch/gguo/.hf_cache/hub/models--ZJU-AI4H--Hulu-Med-7B/snapshots/258594714a0d3835eb2c9e4cc165a4242e606d71` | `0` | `no` |
| `deepseek-ai/deepseek-vl2` | `/scratch/gguo/.hf_cache/hub/models--deepseek-ai--deepseek-vl2` | `/scratch/gguo/.hf_cache/hub/models--deepseek-ai--deepseek-vl2/snapshots/f363772d1c47f4239dd844015b4bd53beb87951b` | `0` | `no` |
| `facebook/nllb-moe-54b` | `/scratch/gguo/.hf_cache/hub/models--facebook--nllb-moe-54b` | `/scratch/gguo/.hf_cache/hub/models--facebook--nllb-moe-54b/snapshots/5a753becf6f2aec7393f2df9defa511d96a4e8ec` | `0` | `no` |
| `gsarti/biobert-nli` | `/scratch/gguo/.hf_cache/hub/models--gsarti--biobert-nli` | `/scratch/gguo/.hf_cache/hub/models--gsarti--biobert-nli/snapshots/4fe2765eca1ae00a266615626313a94192701870` | `0` | `no` |
| `laion/CLIP-ViT-B-32-laion2B-s34B-b79K` | `/scratch/gguo/.hf_cache/hub/models--laion--CLIP-ViT-B-32-laion2B-s34B-b79K` | `/scratch/gguo/.hf_cache/hub/models--laion--CLIP-ViT-B-32-laion2B-s34B-b79K/snapshots/1a25a446712ba5ee05982a381eed697ef9b435cf` | `0` | `no` |
| `sshleifer/tiny-gpt2` | `/scratch/gguo/.hf_cache/hub/models--sshleifer--tiny-gpt2` | `/scratch/gguo/.hf_cache/hub/models--sshleifer--tiny-gpt2/snapshots/5f91d94bd9cd7190a9f3216ff93cd1dd95f2c7be` | `0` | `no` |
| `timm/ViT-SO400M-14-SigLIP-384` | `/scratch/gguo/.hf_cache/hub/models--timm--ViT-SO400M-14-SigLIP-384` | `/scratch/gguo/.hf_cache/hub/models--timm--ViT-SO400M-14-SigLIP-384/snapshots/ac16108d567c4389e6cd2b11c9b8585f7474435b` | `0` | `no` |
| `timm/vit_large_patch14_clip_224.openai` | `/scratch/gguo/.hf_cache/hub/models--timm--vit_large_patch14_clip_224.openai` | `/scratch/gguo/.hf_cache/hub/models--timm--vit_large_patch14_clip_224.openai/snapshots/18d0535469bb561bf468d76c1d73aa35156c922b` | `0` | `no` |
| `xlm-roberta-base` | `/scratch/gguo/.hf_cache/hub/models--xlm-roberta-base` | `/scratch/gguo/.hf_cache/hub/models--xlm-roberta-base/snapshots/e73636d4f797dec63c3081bb6ed5c7b0bb3f2089` | `0` | `no` |

## Refresh Commands

Print a readable table:

```bash
python /home/gguo/code/.codex/skills/codex-custom-provider-pack/scripts/codex_provider_helper.py local-models --format markdown
```

Print JSON for other tooling:

```bash
python /home/gguo/code/.codex/skills/codex-custom-provider-pack/scripts/codex_provider_helper.py local-models --format json
```
