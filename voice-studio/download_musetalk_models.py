#!/usr/bin/env python3
"""Download the MuseTalk 1.5 inference models reliably and verify each file."""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

# Avoid the Xet transport that can leave zero-byte downloads on some Windows
# networks. These variables must be set before huggingface_hub is imported.
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "45")
os.environ.setdefault("HF_HUB_ETAG_TIMEOUT", "20")
os.environ.setdefault("HF_HUB_ENABLE_HF_TRANSFER", "0")

from huggingface_hub import snapshot_download


TASKS = (
    {
        "label": "MuseTalk 1.5",
        "repo": "TMElyralab/MuseTalk",
        "folder": ".",
        "patterns": ("musetalkV15/musetalk.json", "musetalkV15/unet.pth"),
        "required": ("musetalkV15/musetalk.json", "musetalkV15/unet.pth"),
    },
    {
        "label": "SD VAE",
        "repo": "stabilityai/sd-vae-ft-mse",
        "folder": "sd-vae",
        "patterns": ("config.json", "diffusion_pytorch_model.bin"),
        "required": ("config.json", "diffusion_pytorch_model.bin"),
    },
    {
        "label": "Whisper Tiny",
        "repo": "openai/whisper-tiny",
        "folder": "whisper",
        "patterns": ("config.json", "pytorch_model.bin", "preprocessor_config.json"),
        "required": ("config.json", "pytorch_model.bin", "preprocessor_config.json"),
    },
    {
        "label": "DWPose",
        "repo": "yzd-v/DWPose",
        "folder": "dwpose",
        "patterns": ("dw-ll_ucoco_384.pth",),
        "required": ("dw-ll_ucoco_384.pth",),
    },
    {
        "label": "Face parser",
        "repo": "ManyOtherFunctions/face-parse-bisent",
        "folder": "face-parse-bisent",
        "patterns": ("79999_iter.pth", "resnet18-5c106cde.pth"),
        "required": ("79999_iter.pth", "resnet18-5c106cde.pth"),
    },
)


def file_ready(path: Path) -> bool:
    return path.is_file() and path.stat().st_size > 0


def task_ready(models_dir: Path, task: dict) -> bool:
    target = models_dir / task["folder"]
    return all(file_ready(target / name) for name in task["required"])


def show_verified(models_dir: Path, task: dict) -> None:
    target = models_dir / task["folder"]
    for name in task["required"]:
        path = target / name
        size_mb = path.stat().st_size / (1024 * 1024)
        print(f"  verified {path.relative_to(models_dir)} ({size_mb:.1f} MB)", flush=True)


def download_task(models_dir: Path, task: dict, endpoints: list[str]) -> None:
    if task_ready(models_dir, task):
        print(f"[ready] {task['label']}", flush=True)
        show_verified(models_dir, task)
        return

    target = models_dir / task["folder"]
    target.mkdir(parents=True, exist_ok=True)
    last_error: BaseException | None = None
    for endpoint in endpoints:
        for attempt in range(1, 3):
            print(
                f"[download] {task['label']} from {endpoint} (attempt {attempt}/2)",
                flush=True,
            )
            try:
                snapshot_download(
                    repo_id=task["repo"],
                    local_dir=str(target),
                    allow_patterns=list(task["patterns"]),
                    endpoint=endpoint,
                    max_workers=1,
                )
                if not task_ready(models_dir, task):
                    missing = [
                        name
                        for name in task["required"]
                        if not file_ready(target / name)
                    ]
                    raise RuntimeError("download returned without required files: " + ", ".join(missing))
                print(f"[complete] {task['label']}", flush=True)
                show_verified(models_dir, task)
                return
            except (Exception, KeyboardInterrupt) as exc:
                if isinstance(exc, KeyboardInterrupt):
                    raise
                last_error = exc
                print(f"[retry] {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
                time.sleep(min(5 * attempt, 15))
    raise RuntimeError(f"Unable to download {task['label']}: {last_error}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--models-dir", required=True)
    parser.add_argument(
        "--primary-endpoint",
        default="https://hf-mirror.com",
        help="Primary endpoint used by MuseTalk's official Windows downloader",
    )
    parser.add_argument(
        "--fallback-endpoint",
        default="https://huggingface.co",
        help="Official Hugging Face fallback endpoint",
    )
    args = parser.parse_args()

    models_dir = Path(args.models_dir).resolve()
    models_dir.mkdir(parents=True, exist_ok=True)
    endpoints = []
    for endpoint in (args.primary_endpoint, args.fallback_endpoint):
        endpoint = endpoint.rstrip("/")
        if endpoint and endpoint not in endpoints:
            endpoints.append(endpoint)

    print(f"MuseTalk models directory: {models_dir}", flush=True)
    print("Xet transport disabled; downloads are sequential and resumable.", flush=True)
    for task in TASKS:
        download_task(models_dir, task, endpoints)

    print("ALL_MUSETALK_MODELS_VERIFIED", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
