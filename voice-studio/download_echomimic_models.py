from __future__ import annotations

import argparse
from pathlib import Path

from huggingface_hub import snapshot_download


EXPECTED = {
    "Wan2.1-Fun-V1.1-1.3B-InP/Wan2.1_VAE.pth": 500_000_000,
    "Wan2.1-Fun-V1.1-1.3B-InP/models_t5_umt5-xxl-enc-bf16.pth": 11_000_000_000,
    "Wan2.1-Fun-V1.1-1.3B-InP/models_clip_open-clip-xlm-roberta-large-vit-huge-14.pth": 4_700_000_000,
    "EchoMimicV3/echomimicv3-flash-pro/diffusion_pytorch_model.safetensors": 3_700_000_000,
    "chinese-wav2vec2-base/pytorch_model.bin": 350_000_000,
}


def complete(root: Path, relative: str, minimum: int) -> bool:
    file = root / relative
    return file.is_file() and file.stat().st_size >= minimum


def main() -> int:
    parser = argparse.ArgumentParser(description="Download EchoMimicV3 Flash model files")
    parser.add_argument("--models-dir", required=True)
    args = parser.parse_args()
    root = Path(args.models_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)

    base_paths = {
        relative: minimum
        for relative, minimum in EXPECTED.items()
        if relative.startswith("Wan2.1-Fun-V1.1-1.3B-InP/")
    }
    if any(not complete(root, relative, minimum) for relative, minimum in base_paths.items()):
        snapshot_download(
            repo_id="alibaba-pai/Wan2.1-Fun-V1.1-1.3B-InP",
            local_dir=root / "Wan2.1-Fun-V1.1-1.3B-InP",
            allow_patterns=[
                "config.json",
                "configuration.json",
                "Wan2.1_VAE.pth",
                "models_t5_umt5-xxl-enc-bf16.pth",
                "models_clip_open-clip-xlm-roberta-large-vit-huge-14.pth",
                "google/umt5-xxl/*",
            ],
        )
    else:
        print("Wan2.1 base weights already complete; skipping.")

    flash_relative = "EchoMimicV3/echomimicv3-flash-pro/diffusion_pytorch_model.safetensors"
    if not complete(root, flash_relative, EXPECTED[flash_relative]):
        snapshot_download(
            repo_id="BadToBest/EchoMimicV3",
            local_dir=root / "EchoMimicV3",
            allow_patterns=["echomimicv3-flash-pro/diffusion_pytorch_model.safetensors"],
        )
    else:
        print("EchoMimicV3 Flash checkpoint already complete; skipping.")

    wav_relative = "chinese-wav2vec2-base/pytorch_model.bin"
    if not complete(root, wav_relative, EXPECTED[wav_relative]):
        snapshot_download(
            repo_id="TencentGameMate/chinese-wav2vec2-base",
            local_dir=root / "chinese-wav2vec2-base",
            allow_patterns=["config.json", "preprocessor_config.json", "pytorch_model.bin"],
        )
    else:
        print("Chinese wav2vec2 weights already complete; skipping.")

    bad = [relative for relative, minimum in EXPECTED.items() if not complete(root, relative, minimum)]
    if bad:
        raise RuntimeError("Incomplete EchoMimicV3 model files: " + ", ".join(bad))
    print("EchoMimicV3 Flash model set is complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
