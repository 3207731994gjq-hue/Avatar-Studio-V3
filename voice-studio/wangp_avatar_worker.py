#!/usr/bin/env python3
"""Run a high-quality local avatar job through WanGP.

The worker is intentionally a separate process.  WanGP and the existing
EchoMimic/MuseTalk stacks use different pinned CUDA environments, and keeping
them isolated avoids dependency conflicts while also releasing GPU memory
cleanly between stages.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path


def emit(event: str, **payload: object) -> None:
    message = {"event": event, "timestamp": time.time(), **payload}
    print("AVATAR_STUDIO_EVENT=" + json.dumps(message, ensure_ascii=False, default=str), flush=True)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="WanGP high-quality avatar worker")
    parser.add_argument("--wangp-root", required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("--audio", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--negative-prompt", default="")
    parser.add_argument("--model-type", default="longcat_avatar_v1_5")
    parser.add_argument("--duration", type=float, default=0.0)
    parser.add_argument("--resolution", default="480x832")
    parser.add_argument("--seed", type=int, default=43)
    parser.add_argument("--motion-amplitude", type=float, default=1.0)
    parser.add_argument("--output-name", default="avatar-studio-pro")
    parser.add_argument("--profile", type=int, default=4)
    parser.add_argument("--attention", default="sage2")
    return parser.parse_args()


class ProgressCallbacks:
    def on_status(self, text: str) -> None:
        if text:
            emit("status", message=str(text))

    def on_info(self, text: str) -> None:
        if text:
            emit("info", message=str(text))

    def on_progress(self, update: object) -> None:
        emit(
            "progress",
            phase=str(getattr(update, "phase", "generation") or "generation"),
            progress=float(getattr(update, "progress", 0.0) or 0.0),
            current_step=int(getattr(update, "current_step", 0) or 0),
            total_steps=int(getattr(update, "total_steps", 0) or 0),
            message=str(getattr(update, "status", "") or ""),
        )

    def on_error(self, error: object) -> None:
        emit("error", message=str(getattr(error, "message", error)))


def build_settings(session: object, args: argparse.Namespace) -> dict[str, object]:
    settings = dict(session.get_default_settings(args.model_type))

    duration = max(1.0, float(args.duration or 0.0))
    negative = args.negative_prompt.strip() or (
        "static pose, frozen shoulders, repeated mechanical gesture, distorted body, "
        "twisted arms, malformed hands, extra fingers, fused fingers, distorted mouth, "
        "extra teeth, identity drift, changing face, changing age, blurry face, camera shake"
    )

    settings.update(
        {
            "model_type": args.model_type,
            "prompt": args.prompt.strip(),
            "negative_prompt": negative,
            "image_start": str(Path(args.image).resolve()),
            "audio_guide": str(Path(args.audio).resolve()),
            "audio_prompt_type": "A",
            "resolution": args.resolution,
            "video_length": f"{duration:.3f}s",
            "force_fps": 25,
            "seed": int(args.seed),
            "motion_amplitude": max(0.5, min(1.6, float(args.motion_amplitude))),
            "output_filename": args.output_name,
            "override_profile": int(args.profile),
            "override_attention": args.attention,
            "image_refs_relative_size": 100,
            "remove_background_images_ref": 0,
            "film_grain_intensity": 0,
            "spatial_upsampling": "",
            "temporal_upsampling": "",
            "postprocess_audio": "",
        }
    )

    if args.model_type == "longcat_avatar_v1_5":
        settings.update(
            {
                "image_prompt_type": "S",
                # LongCat 1.5 requires an explicit identity anchor even for
                # image-to-video.  Reusing the clean start frame as the
                # reference gives the transformer both exact first-frame
                # composition and a persistent identity condition.
                "image_refs": [str(Path(args.image).resolve())],
                "video_prompt_type": "KI",
                "sample_solver": "distill",
                "num_inference_steps": 8,
                "guidance_scale": 1.0,
                "audio_guidance_scale": 1.0,
                "sliding_window_size": 93,
                "sliding_window_overlap": 13,
            }
        )
    elif args.model_type == "hunyuan_avatar":
        settings.update(
            {
                "image_prompt_type": "",
                "image_start": None,
                "image_refs": [str(Path(args.image).resolve())],
                "video_prompt_type": "KI",
                "num_inference_steps": 30,
                "guidance_scale": 7.5,
                "audio_guidance_scale": 1.0,
            }
        )

    return settings


def main() -> int:
    args = parse_args()
    wangp_root = Path(args.wangp_root).resolve()
    image_path = Path(args.image).resolve()
    audio_path = Path(args.audio).resolve()
    output_dir = Path(args.output_dir).resolve()

    for label, path in (("WanGP", wangp_root), ("reference image", image_path), ("audio", audio_path)):
        if not path.exists():
            raise FileNotFoundError(f"Missing {label}: {path}")

    output_dir.mkdir(parents=True, exist_ok=True)
    os.chdir(wangp_root)
    sys.path.insert(0, str(wangp_root))

    emit("initializing", model=args.model_type, message="正在启动 WanGP 高质量数字人引擎")
    from shared.api import init  # imported after WanGP is placed on sys.path

    callbacks = ProgressCallbacks()
    session = init(
        root=wangp_root,
        config_path=wangp_root / "wgp_config.json",
        output_dir=output_dir,
        callbacks=callbacks,
        cli_args=["--attention", args.attention, "--profile", str(args.profile)],
        # Structured callbacks are forwarded to Avatar Studio. Disabling the
        # terminal progress bars avoids carriage-return noise and keeps the
        # parent pipeline's progress stream deterministic.
        console_output=False,
    )

    settings = build_settings(session, args)
    emit(
        "settings",
        model=args.model_type,
        resolution=args.resolution,
        duration=args.duration,
        prompt=args.prompt,
    )
    result = session.run_task(settings, callbacks=callbacks)
    files = [str(Path(path).resolve()) for path in result.generated_files]
    errors = [str(getattr(error, "message", error)) for error in result.errors]
    emit("complete", success=bool(result.success), files=files, errors=errors)
    if not result.success:
        for message in errors:
            print(message, file=sys.stderr, flush=True)
        return 1
    if not files:
        print("WanGP completed without returning a generated file", file=sys.stderr, flush=True)
        return 2
    print("AVATAR_STUDIO_RESULT=" + json.dumps({"files": files}, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
