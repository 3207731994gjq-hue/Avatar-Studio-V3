#!/usr/bin/env python3
"""Download the core LongCat Avatar 1.5 INT8 files used by WanGP.

Model files are written into WanGP's ``ckpts`` directory and the distilled
LoRA into its ``loras`` directory. Hugging Face Hub keeps partial downloads
and resumes them, so rerunning the installer never discards an existing
multi-gigabyte transfer.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from huggingface_hub import hf_hub_download


MODEL_FILES = (
    ("ckpts", "DeepBeepMeep/LongCat", "longcat_avatar_v1_5_quanto_bf16_int8.safetensors", 14_000_000_000),
    ("loras", "DeepBeepMeep/LongCat", "longcat_avatar_v1_5/dmd_lora.safetensors", 2_000_000_000),
    ("ckpts", "DeepBeepMeep/LongCat", "whisper-large-v3/config.json", 100),
    ("ckpts", "DeepBeepMeep/LongCat", "whisper-large-v3/generation_config.json", 100),
    ("ckpts", "DeepBeepMeep/LongCat", "whisper-large-v3/model.safetensors", 1_000_000_000),
    ("ckpts", "DeepBeepMeep/LongCat", "whisper-large-v3/preprocessor_config.json", 100),
    ("ckpts", "DeepBeepMeep/Wan2.1", "umt5-xxl/special_tokens_map.json", 100),
    ("ckpts", "DeepBeepMeep/Wan2.1", "umt5-xxl/spiece.model", 100_000),
    ("ckpts", "DeepBeepMeep/Wan2.1", "umt5-xxl/tokenizer.json", 100_000),
    ("ckpts", "DeepBeepMeep/Wan2.1", "umt5-xxl/tokenizer_config.json", 100),
    ("ckpts", "DeepBeepMeep/Wan2.1", "umt5-xxl/models_t5_umt5-xxl-enc-quanto_int8.safetensors", 1_000_000_000),
    ("ckpts", "DeepBeepMeep/Wan2.1", "Wan2.1_VAE_bf16.safetensors", 100_000_000),
)


def is_complete(root: Path, filename: str, minimum: int) -> bool:
    path = root / Path(filename)
    return path.is_file() and path.stat().st_size >= minimum


def main() -> int:
    parser = argparse.ArgumentParser(description="Download LongCat Avatar 1.5 Pro model files")
    parser.add_argument("--wangp-root", required=True)
    args = parser.parse_args()
    wangp_root = Path(args.wangp_root).resolve()
    ckpts = wangp_root / "ckpts"
    ckpts.mkdir(parents=True, exist_ok=True)

    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
    os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "180")
    os.environ.setdefault("HF_HUB_ETAG_TIMEOUT", "30")

    destinations = {"ckpts": ckpts, "loras": wangp_root / "loras"}
    for destination in destinations.values():
        destination.mkdir(parents=True, exist_ok=True)
    for index, (destination_name, repo_id, filename, minimum) in enumerate(MODEL_FILES, start=1):
        destination = destinations[destination_name]
        target = destination / Path(filename)
        if is_complete(destination, filename, minimum):
            print(f"[{index}/{len(MODEL_FILES)}] Reusing {target}", flush=True)
            continue
        print(f"[{index}/{len(MODEL_FILES)}] Downloading {repo_id}/{filename}", flush=True)
        hf_hub_download(repo_id=repo_id, filename=filename, local_dir=destination)
        if not is_complete(destination, filename, minimum):
            raise RuntimeError(f"Downloaded file is incomplete: {target}")

    print("LongCat Avatar 1.5 Pro core model set is complete.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
