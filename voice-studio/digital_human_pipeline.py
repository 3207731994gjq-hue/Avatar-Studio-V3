#!/usr/bin/env python3
"""Local AI talking-avatar pipeline.

Preview mode only needs FFmpeg. Full mode adds F5-TTS voice cloning and a
supported lip-sync engine (MuseTalk preferred, Wav2Lip fallback). Avatar
Studio V3 can generate new audio-driven upper-body motion with either
LongCat Avatar 1.5 Pro or EchoMimicV3 Flash before final export.
"""

from __future__ import annotations

import argparse
import gc
import inspect
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
import wave
from pathlib import Path


def emit(event_type: str, **payload) -> None:
    print(json.dumps({"type": event_type, **payload}, ensure_ascii=False), flush=True)


def progress(stage: str, value: int, message: str) -> None:
    emit("progress", stage=stage, progress=max(0, min(100, int(value))), message=message)


def run(command: list[str], cwd: Path | None = None, capture: bool = True) -> subprocess.CompletedProcess:
    printable = " ".join(str(part) for part in command[:4])
    print(f"[执行] {printable}{' ...' if len(command) > 4 else ''}", file=sys.stderr, flush=True)
    cache_root = Path(__file__).resolve().parent / "cache"
    runtime_env = os.environ.copy()
    runtime_env.setdefault("MPLCONFIGDIR", str(cache_root / "matplotlib"))
    runtime_env.setdefault("HF_HOME", str(cache_root / "huggingface"))
    runtime_env.setdefault("HUGGINGFACE_HUB_CACHE", str(cache_root / "huggingface" / "hub"))
    runtime_env.setdefault("TORCH_HOME", str(cache_root / "torch"))
    for cache_path in (
        runtime_env["MPLCONFIGDIR"],
        runtime_env["HF_HOME"],
        runtime_env["HUGGINGFACE_HUB_CACHE"],
        runtime_env["TORCH_HOME"],
    ):
        Path(cache_path).mkdir(parents=True, exist_ok=True)
    completed = subprocess.run(
        [str(part) for part in command],
        cwd=str(cwd) if cwd else None,
        env=runtime_env,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip().splitlines()[-12:]
        raise RuntimeError("命令执行失败：" + " | ".join(detail))
    return completed


def safe_name(value: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", str(value or "Seedance数字人")).strip(" ._")
    return (cleaned or "Seedance数字人")[:80]


def ffmpeg_filter_path(value: Path) -> str:
    return str(value).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")


def get_media_duration(ffmpeg: Path, media_path: Path) -> float:
    completed = subprocess.run(
        [str(ffmpeg), "-hide_banner", "-i", str(media_path), "-f", "null", "NUL" if os.name == "nt" else "/dev/null"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    match = re.search(r"Duration:\s*(\d+):(\d+):([0-9.]+)", completed.stderr or "")
    if match:
        return int(match.group(1)) * 3600 + int(match.group(2)) * 60 + float(match.group(3))
    try:
        with wave.open(str(media_path), "rb") as source:
            return source.getnframes() / float(source.getframerate())
    except Exception as exc:
        raise RuntimeError(f"无法读取媒体时长：{media_path}") from exc


def get_video_size(ffprobe: Path, video_path: Path) -> tuple[int, int]:
    completed = subprocess.run(
        [
            str(ffprobe), "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height", "-of", "json", str(video_path),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if completed.returncode == 0:
        try:
            stream = json.loads(completed.stdout or "{}").get("streams", [])[0]
            width = int(stream.get("width", 0))
            height = int(stream.get("height", 0))
            if width > 0 and height > 0:
                return width, height
        except (ValueError, IndexError, TypeError):
            pass
    raise RuntimeError("无法读取参考视频分辨率。")


def estimate_natural_speech_duration(text: str) -> tuple[float, int, int]:
    english_words = len(re.findall(r"[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)?", text or ""))
    chinese_chars = len(re.findall(r"[\u3400-\u9fff]", text or ""))
    # 185 English words/minute and 240 Chinese characters/minute keep an ad or
    # presenter read energetic without the rushed 250+ WPM failure mode.
    seconds = english_words / 185.0 * 60.0 + chinese_chars / 240.0 * 60.0
    return seconds, english_words, chinese_chars


def translate_motion_instructions(value: str) -> str:
    """Add deterministic English controls for common Chinese motion wording."""
    text = str(value or "").strip()
    if not text:
        return ""
    rules = (
        (("起始时", "开始时", "起始姿势"), "begin in the requested relaxed starting pose before speaking"),
        (("普通句", "平常说话", "一般说话"), "during ordinary phrases use only subtle breathing and small speech-timed motion"),
        (("重点句", "重点词", "讲到重点", "重点处"), "perform the requested emphasis gesture once at the emphasized phrase"),
        (("句末", "结束时", "说完后"), "at the sentence ending briefly settle before returning to center"),
        (("正面站立", "保持正面", "面向镜头"), "keep a front-facing upright posture"),
        (("看镜头", "直视镜头", "眼神看镜头"), "maintain steady eye contact with the camera"),
        (("肩膀放松", "放松肩膀"), "keep both shoulders relaxed and level"),
        (("轻微点头", "小幅点头"), "use occasional small and slow nods"),
        (("点头",), "nod gently at natural sentence accents"),
        (("右手", "右前臂", "右臂"), "use the right forearm for the requested emphasis"),
        (("左手", "左前臂", "左臂"), "use the left forearm for the requested emphasis"),
        (("抬手", "抬起", "举手"), "raise the forearm slowly only to chest height"),
        (("开放手势", "打开手掌", "摊手"), "make one simple open-palm gesture with still fingers"),
        (("单次", "一次", "只做一次"), "perform exactly one emphasis gesture, then keep both hands at rest"),
        (("缓慢", "慢慢"), "move with smooth slow acceleration and deceleration"),
        (("1 秒", "1秒", "一秒"), "use roughly one second for the requested movement phase"),
        (("半秒", "0.5 秒", "0.5秒"), "hold the requested pose for about half a second"),
        (("停顿", "停留"), "briefly hold the pose at sentence boundaries"),
        (("回到自然", "恢复自然", "平稳放下", "自然垂手"), "return smoothly to the relaxed starting pose"),
        (("轻微前倾", "略微前倾"), "lean forward only slightly and then return to center"),
        (("重心变化", "身体摆动"), "use only subtle slow upper-body weight shifts"),
        (("手势克制", "克制手势", "小幅手势"), "keep gestures restrained and within the torso width"),
        (("避免转身", "不要转身", "不转身"), "do not turn away from the camera"),
        (("避免大幅", "不要大幅", "不大幅"), "avoid large-amplitude body motion"),
        (("快速挥手", "不要挥手", "避免挥手"), "do not wave or move the hands rapidly"),
        (("复杂手指", "手指动作"), "avoid finger articulation and keep fingers together"),
        (("仅头肩", "只做头肩"), "limit motion to the head, shoulders, and upper arms"),
        (("自然眨眼", "眨眼"), "blink naturally at a calm rate"),
        (("自然呼吸", "呼吸动作"), "show subtle natural breathing through the chest and shoulders"),
    )
    controls = []
    for keywords, instruction in rules:
        if any(keyword in text for keyword in keywords) and instruction not in controls:
            controls.append(instruction)
    return "; ".join(controls)


def select_motion_reference(spec: dict, forward_video: Path, work_dir: Path) -> Path:
    ffmpeg = Path(spec["ffmpegPath"])
    reference_image = work_dir / "echomimic_reference.jpg"
    source_duration = max(0.1, get_media_duration(ffmpeg, forward_video))
    requested_time = float(spec.get("motionReferenceTime", -1))
    if requested_time >= 0:
        selected_time = min(requested_time, max(0.0, source_duration - 0.05))
        run([
            str(ffmpeg), "-y", "-hide_banner", "-loglevel", "error",
            "-ss", f"{selected_time:.3f}", "-i", str(forward_video),
            "-frames:v", "1", "-q:v", "2", str(reference_image),
        ])
        progress("ai_body_motion", 65, f"已使用指定的 {selected_time:.1f} 秒动作参考帧")
        return reference_image

    digital_human_root = Path(spec["digitalHumanRoot"])
    selector = Path(__file__).resolve().parent / "select_avatar_reference.py"
    muse_python = digital_human_root / ".venv-musetalk" / "Scripts" / "python.exe"
    musetalk_root = digital_human_root / "engines" / "MuseTalk"
    if selector.exists() and muse_python.exists():
        try:
            completed = run([
                str(muse_python), str(selector), "--video", str(forward_video),
                "--output", str(reference_image), "--samples", "18",
                "--musetalk-root", str(musetalk_root),
            ])
            payload = json.loads((completed.stdout or "{}").strip().splitlines()[-1])
            selected_time = float(payload.get("selectedTime", 0))
            progress("ai_body_motion", 65, f"已自动选择 {selected_time:.1f} 秒的清晰稳定动作参考帧")
            return reference_image
        except Exception as exc:
            print(f"[参考帧自动选择回退] {exc}", file=sys.stderr, flush=True)

    # Portable fallback for installations where the MuseTalk OpenCV runtime is
    # not ready yet. Avoid the first second, which often contains a strong
    # opening expression or camera settling motion.
    selected_time = min(max(1.2, source_duration * 0.45), max(0.0, source_duration - 0.1))
    run([
        str(ffmpeg), "-y", "-hide_banner", "-loglevel", "error",
        "-ss", f"{selected_time:.3f}", "-i", str(forward_video),
        "-frames:v", "1", "-q:v", "2", str(reference_image),
    ])
    progress("ai_body_motion", 65, f"已选择 {selected_time:.1f} 秒动作参考帧")
    return reference_image


def prepare_reference(spec: dict, work_dir: Path) -> tuple[Path, Path]:
    ffmpeg = Path(spec["ffmpegPath"])
    source = Path(spec["referenceVideo"])
    start = float(spec.get("referenceStart", 0))
    duration = float(spec.get("referenceDuration", 10))
    reference_audio = work_dir / "reference_voice.wav"
    forward_video = work_dir / "reference_forward.mp4"

    progress("reference", 8, "正在提取并清理Seedance参考声音")
    quality = spec.get("qualityPreset", "studio")
    video_preset = "medium" if quality == "studio" else "veryfast"
    video_crf = "16" if quality == "studio" else "20"
    run([
        str(ffmpeg), "-y", "-hide_banner", "-loglevel", "error",
        "-ss", f"{start:.3f}", "-t", f"{duration:.3f}", "-i", str(source),
        "-vn", "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le",
        "-af", "highpass=f=65,lowpass=f=12000,afftdn=nf=-24,loudnorm=I=-16:TP=-1.5:LRA=7",
        str(reference_audio),
    ])

    progress("reference", 16, "正在准备恒定帧率角色底片")
    run([
        str(ffmpeg), "-y", "-hide_banner", "-loglevel", "error",
        "-ss", f"{start:.3f}", "-t", f"{duration:.3f}", "-i", str(source),
        "-an", "-vf", "fps=30,scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p",
        "-c:v", "libx264", "-preset", video_preset, "-crf", video_crf, "-movflags", "+faststart",
        str(forward_video),
    ])
    return reference_audio, forward_video


def create_motion_bed(spec: dict, forward_video: Path, work_dir: Path, public_preview: Path) -> Path:
    ffmpeg = Path(spec["ffmpegPath"])
    target = float(spec.get("targetDuration", 50))
    motion_mode = spec.get("motionMode", "natural")
    motion_video = work_dir / "motion_bed.mp4"
    quality = spec.get("qualityPreset", "studio")
    video_preset = "medium" if quality == "studio" else "veryfast"
    video_crf = "16" if quality == "studio" else "20"
    motion_start_progress = 64 if spec.get("mode") == "full" else 24
    motion_finish_progress = 66 if spec.get("mode") == "full" else 34

    if motion_mode == "hold":
        progress("motion", motion_start_progress, "正在制作稳定定帧数字人底片")
        still = work_dir / "reference_still.jpg"
        run([
            str(ffmpeg), "-y", "-hide_banner", "-loglevel", "error",
            "-ss", "1", "-i", str(forward_video), "-frames:v", "1", "-q:v", "2", str(still),
        ])
        run([
            str(ffmpeg), "-y", "-hide_banner", "-loglevel", "error",
            "-loop", "1", "-i", str(still), "-t", f"{target:.3f}",
            "-vf", "fps=30,scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p",
            "-an", "-c:v", "libx264", "-preset", video_preset, "-crf", video_crf, "-movflags", "+faststart",
            str(motion_video),
        ])
    elif motion_mode == "natural":
        progress("motion", motion_start_progress, "正在分析动作节奏并构建自然变化片段")
        source_duration = max(0.1, get_media_duration(ffmpeg, forward_video))
        reverse_video = work_dir / "reference_reverse.mp4"
        run([
            str(ffmpeg), "-y", "-hide_banner", "-loglevel", "error", "-i", str(forward_video),
            "-vf", "reverse,setpts=N/(30*TB),format=yuv420p", "-an",
            "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-movflags", "+faststart",
            str(reverse_video),
        ])

        # Every pass meets the preceding pass on the same endpoint frame, so
        # the character never jumps. Irregular speed and pause patterns avoid
        # the mechanical rhythm of an identical fixed-length loop.
        speeds = (0.92, 1.05, 0.97, 1.09, 0.89, 1.02, 0.95, 1.07)
        pauses = (0.12, 0.00, 0.24, 0.04, 0.16, 0.00, 0.09, 0.20)
        offset = int(spec.get("seed", 42)) % len(speeds)
        segment_paths: list[Path] = []
        estimated_duration = 0.0
        segment_index = 0
        while estimated_duration < target + min(source_duration, 2.0):
            pattern_index = (segment_index + offset) % len(speeds)
            speed = speeds[pattern_index]
            pause = pauses[pattern_index]
            source = forward_video if segment_index % 2 == 0 else reverse_video
            segment = work_dir / f"natural_pass_{segment_index:02d}.mp4"
            filters = []
            if segment_index:
                filters.append("trim=start_frame=1")
            filters.extend([
                f"setpts=(PTS-STARTPTS)/{speed:.6f}",
                "fps=30",
            ])
            if pause > 0:
                filters.append(f"tpad=stop_mode=clone:stop_duration={pause:.3f}")
            filters.append("format=yuv420p")
            run([
                str(ffmpeg), "-y", "-hide_banner", "-loglevel", "error", "-i", str(source),
                "-an", "-vf", ",".join(filters), "-r", "30",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-movflags", "+faststart",
                str(segment),
            ])
            segment_paths.append(segment)
            estimated_duration += max(0.1, source_duration - (1 / 30 if segment_index else 0)) / speed + pause
            segment_index += 1
            if segment_index > 100:
                raise RuntimeError("自然变化片段数量异常，请增加参考视频长度。")

        concat_list = work_dir / "natural_passes.txt"
        concat_lines = []
        for path in segment_paths:
            normalized_path = str(path).replace("\\", "/")
            concat_lines.append(f"file '{normalized_path}'\n")
        concat_list.write_text(
            "".join(concat_lines),
            encoding="utf-8",
        )
        progress("motion", motion_finish_progress, f"正在合成为{target:g}秒非重复感连续角色底片")
        camera_filter = (
            "scale=trunc((iw+64)/2)*2:trunc((ih+36)/2)*2,"
            "crop=iw-64:ih-36:"
            "(iw-ow)/2+(iw-ow)*0.30*sin(2*PI*t/19):"
            "(ih-oh)/2+(ih-oh)*0.24*sin(2*PI*t/27+0.7),"
            "eq=brightness=0.0035*sin(2*PI*t/29):"
            "contrast=1+0.007*sin(2*PI*t/37+0.9):"
            "saturation=1+0.005*sin(2*PI*t/41+0.3):eval=frame,"
            "fps=30,format=yuv420p"
        )
        run([
            str(ffmpeg), "-y", "-hide_banner", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_list), "-t", f"{target:.3f}",
            "-an", "-vf", camera_filter,
            "-c:v", "libx264", "-preset", video_preset, "-crf", video_crf,
            "-movflags", "+faststart", str(motion_video),
        ])
    else:
        progress("motion", motion_start_progress, "正在构建无跳帧往返运动循环")
        pingpong = work_dir / "reference_pingpong.mp4"
        run([
            str(ffmpeg), "-y", "-hide_banner", "-loglevel", "error", "-i", str(forward_video),
            "-filter_complex",
            "[0:v]split=2[forward][reversein];[reversein]reverse[reverse];"
            "[forward][reverse]concat=n=2:v=1:a=0,setpts=N/(30*TB),format=yuv420p[outv]",
            "-map", "[outv]", "-an", "-c:v", "libx264", "-preset", video_preset, "-crf", video_crf,
            "-movflags", "+faststart", str(pingpong),
        ])
        progress("motion", motion_finish_progress, f"正在延展为{target:g}秒连续角色底片")
        run([
            str(ffmpeg), "-y", "-hide_banner", "-loglevel", "error",
            "-stream_loop", "-1", "-i", str(pingpong), "-t", f"{target:.3f}",
            "-an", "-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-preset", video_preset, "-crf", video_crf,
            "-movflags", "+faststart", str(motion_video),
        ])

    public_preview.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(motion_video, public_preview)
    return motion_video


def synthesize_voice(spec: dict, reference_audio: Path, work_dir: Path) -> Path:
    ffmpeg_dir = str(Path(spec["ffmpegPath"]).resolve().parent)
    path_entries = os.environ.get("PATH", "").split(os.pathsep)
    if ffmpeg_dir not in path_entries:
        os.environ["PATH"] = ffmpeg_dir + os.pathsep + os.environ.get("PATH", "")
    progress("voice", 42, "正在加载F5-TTS音色克隆模型")
    try:
        from f5_tts.api import F5TTS
    except Exception as exc:
        raise RuntimeError("缺少F5-TTS。请先安装本地音色克隆组件。") from exc

    constructor_signature = inspect.signature(F5TTS)
    constructor_kwargs = {}
    if "model" in constructor_signature.parameters:
        constructor_kwargs["model"] = "F5TTS_v1_Base"
    if "device" in constructor_signature.parameters:
        constructor_kwargs["device"] = "cuda"
    if "hf_cache_dir" in constructor_signature.parameters:
        constructor_kwargs["hf_cache_dir"] = str(Path(spec["digitalHumanRoot"]) / "models" / "f5-huggingface")

    tts = F5TTS(**constructor_kwargs)
    output_raw = work_dir / "voice_raw.wav"
    infer_signature = inspect.signature(tts.infer)
    quality = spec.get("qualityPreset", "studio")
    candidate_kwargs = {
        "ref_file": str(reference_audio),
        "ref_audio": str(reference_audio),
        "ref_text": spec.get("referenceText", ""),
        "gen_text": spec.get("scriptText", ""),
        "text": spec.get("scriptText", ""),
        "file_wave": str(output_raw),
        "output_file": str(output_raw),
        "seed": int(spec.get("seed", 42)),
        "speed": float(spec.get("voiceSpeed", 1.0)),
        "nfe_step": 32 if quality == "studio" else 24,
        "cfg_strength": 2.0,
        "remove_silence": False,
    }
    infer_kwargs = {key: value for key, value in candidate_kwargs.items() if key in infer_signature.parameters}
    progress("voice", 50, "正在生成统一Seedance参考音色")
    result = tts.infer(**infer_kwargs)

    if not output_raw.exists() and isinstance(result, (tuple, list)) and len(result) >= 2:
        try:
            import soundfile as sf

            waveform, sample_rate = result[0], int(result[1])
            sf.write(str(output_raw), waveform, sample_rate)
        except Exception as exc:
            raise RuntimeError("F5-TTS已返回音频，但无法写入WAV文件。") from exc
    if not output_raw.exists():
        raise RuntimeError("F5-TTS未生成预期的声音文件。")

    ffmpeg = Path(spec["ffmpegPath"])
    target_duration = float(spec.get("targetDuration", 50))
    source_duration = get_media_duration(ffmpeg, output_raw)
    output_fitted = work_dir / "voice_final.wav"
    filters = []
    fixed_duration = spec.get("durationMode", "fixed" if spec.get("exactDuration", True) else "natural") == "fixed"
    if fixed_duration:
        factor = source_duration / target_duration
        if factor < 0.5 or factor > 2.0:
            raise RuntimeError(
                f"文案生成时长为{source_duration:.1f}秒，与目标{target_duration:.1f}秒差距过大。"
                "请调整文案长度后重试。"
            )
        filters.append(build_atempo(factor))
    else:
        estimated_duration, english_words, chinese_chars = estimate_natural_speech_duration(spec.get("scriptText", ""))
        natural_factor = 1.0
        if estimated_duration >= 3.0 and source_duration < estimated_duration * 0.97:
            natural_factor = max(0.75, min(1.0, source_duration / estimated_duration))
            if natural_factor < 0.985:
                filters.append(build_atempo(natural_factor))
        expected_duration = source_duration / natural_factor
        report = {
            "rawDuration": round(source_duration, 3),
            "finalDuration": round(expected_duration, 3),
            "atempo": round(natural_factor, 6),
            "englishWords": english_words,
            "chineseCharacters": chinese_chars,
            "englishWpm": round(english_words / expected_duration * 60.0, 2) if english_words else 0,
            "chineseCpm": round(chinese_chars / expected_duration * 60.0, 2) if chinese_chars else 0,
        }
        (work_dir / "voice_speed_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        if natural_factor < 0.985:
            progress(
                "voice",
                60,
                f"检测到配音过快，已从 {source_duration:.1f} 秒自然放缓到约 {expected_duration:.1f} 秒",
            )
    filters.append("loudnorm=I=-16:TP=-1.5:LRA=7")
    if fixed_duration:
        filters.append(f"apad=pad_dur={target_duration:.3f}")
    progress("voice", 62, "正在优化自然语速和播出响度")
    command = [
        str(ffmpeg), "-y", "-hide_banner", "-loglevel", "error", "-i", str(output_raw),
        "-af", ",".join(filters),
    ]
    if fixed_duration:
        command.extend(["-t", f"{target_duration:.3f}"])
    command.extend(["-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(output_fitted)])
    run(command)
    # The EchoMimic worker uses the same GPU after F5-TTS. Release the parent
    # process' unused CUDA cache so the 12 GB card has the maximum headroom.
    try:
        del tts
        del result
        gc.collect()
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass
    return output_fitted


def generate_ai_body_motion(
    spec: dict,
    forward_video: Path,
    voice_audio: Path,
    work_dir: Path,
    public_preview: Path,
) -> Path:
    digital_human_root = Path(spec["digitalHumanRoot"])
    engine_root = digital_human_root / "engines" / "EchoMimicV3"
    python = digital_human_root / ".venv-echomimic-v3" / "Scripts" / "python.exe"
    model_root = digital_human_root / "models" / "echomimic-v3"
    wan_model = model_root / "Wan2.1-Fun-V1.1-1.3B-InP"
    flash_model = model_root / "EchoMimicV3" / "echomimicv3-flash-pro" / "diffusion_pytorch_model.safetensors"
    wav2vec_model = model_root / "chinese-wav2vec2-base"
    inference_script = engine_root / "infer_flash.py"
    required = (
        python,
        inference_script,
        wan_model / "config.json",
        wan_model / "Wan2.1_VAE.pth",
        wan_model / "models_t5_umt5-xxl-enc-bf16.pth",
        wan_model / "models_clip_open-clip-xlm-roberta-large-vit-huge-14.pth",
        flash_model,
        wav2vec_model / "config.json",
        wav2vec_model / "preprocessor_config.json",
        wav2vec_model / "pytorch_model.bin",
    )
    missing = [path.name for path in required if not path.exists()]
    if missing:
        raise RuntimeError("EchoMimicV3 半身动作模型未完整安装：" + "、".join(missing))

    intensity = str(spec.get("motionIntensity", "natural"))
    intensity_profiles = {
        "subtle": {
            "steps": 8,
            "audio_scale": 0.88,
            "description": "subtle restrained presenter motion, calm shoulders, and small natural head movement",
        },
        "natural": {
            "steps": 12,
            "audio_scale": 1.0,
            "description": "natural explanatory motion, relaxed shoulders, and occasional clear upper-arm emphasis",
        },
        "expressive": {
            "steps": 16,
            "audio_scale": 1.12,
            "description": "expressive confident presentation motion with smooth but realistic arm movement",
        },
    }
    profile = intensity_profiles.get(intensity, intensity_profiles["natural"])
    if spec.get("qualityPreset") == "fast":
        profile = {**profile, "steps": 8}

    reference_image = select_motion_reference(spec, forward_video, work_dir)

    motion_style = str(spec.get("motionStyle", "presenter"))
    style_profiles = {
        "presenter": "calm professional presenter motion, controlled pacing, one gesture at a time",
        "product": "friendly product presenter motion, modest forward interest, clear but measured emphasis",
        "restrained": "restrained business presentation, minimal symmetrical shoulder and upper-arm motion",
        "expressive": "confident expressive presentation with smooth medium-amplitude upper-body accents",
        "head_shoulders": "head-and-shoulders presentation only, subtle nods and relaxed shoulder movement",
    }
    hand_safety = str(spec.get("handSafety", "safe"))
    hand_profiles = {
        "safe": (
            "keep hands close to or below the lower frame edge; if a hand becomes visible, use only one simple "
            "open-palm pose with fingers together and no finger articulation"
        ),
        "hidden": "keep both hands and all fingers outside the frame; motion is limited to head, shoulders, and upper arms",
        "simple": (
            "allow at most one visible hand at a time, moving slowly in one simple open-palm gesture; "
            "keep fingers together and still"
        ),
    }
    default_prompt = (
        "A realistic adult presenter speaks directly to the camera, starting from a relaxed front-facing posture, "
        "with steady eye contact, natural blinking, a calm pleasant expression, and level relaxed shoulders. "
        f"Use {profile['description']}; {style_profiles.get(motion_style, style_profiles['presenter'])}; "
        f"{hand_profiles.get(hand_safety, hand_profiles['safe'])}. Motion follows the speech rhythm with smooth "
        "acceleration, brief emphasis holds, and a gentle return to the starting pose. Preserve the exact same "
        "person, face shape, eye size, age, hairstyle, clothing, camera, background, and body proportions."
    )
    custom_prompt = str(spec.get("motionPrompt", "")).strip()
    translated_prompt = translate_motion_instructions(custom_prompt)
    limb_constraint = ""
    asks_right = any(word in custom_prompt for word in ("右手", "右前臂", "右臂"))
    asks_left = any(word in custom_prompt for word in ("左手", "左前臂", "左臂"))
    if asks_right and not asks_left:
        limb_constraint = "Keep the left arm relaxed and the left hand out of frame; perform the described gesture only with the right forearm and right hand"
    elif asks_left and not asks_right:
        limb_constraint = "Keep the right arm relaxed and the right hand out of frame; perform the described gesture only with the left forearm and left hand"
    prompt_text = " ".join(part for part in (default_prompt, custom_prompt, translated_prompt, limb_constraint) if part).strip()
    hand_negative = (
        "visible hands, visible fingers, emerging hands, "
        if hand_safety == "hidden"
        else "complex finger motion, emerging hands, "
    )
    negative_prompt = (
        "Frozen body, static shoulders, bad anatomy, deformed body, identity drift, face drift, changing age, "
        "changing face shape, enlarged eyes, upward eye roll, crossed eyes, fixed angry expression, exaggerated "
        "eyebrow motion, twisted arms, missing arms, " + hand_negative +
        "twisted hands, fused fingers, extra fingers, missing fingers, hand morphing, rapid waving, jitter, flicker, "
        "pose jump, camera shake, zoom, blur."
    )
    resolution = int(spec.get("motionResolution", 512))
    resolution = 576 if resolution == 576 else 512
    duration = float(spec.get("targetDuration", get_media_duration(Path(spec["ffmpegPath"]), voice_audio)))
    video_length = max(5, int(math.ceil(duration * 25)))
    partial_length = 49
    save_dir = work_dir / "echomimic_result"
    save_dir.mkdir(parents=True, exist_ok=True)

    progress(
        "ai_body_motion",
        66,
        f"正在用 EchoMimicV3 Flash 生成{duration:.1f}秒头肩、手臂与上半身动作",
    )
    run([
        str(python), str(inference_script),
        "--image_path", str(reference_image),
        "--audio_path", str(voice_audio),
        "--prompt", prompt_text,
        "--negative_prompt", negative_prompt,
        "--num_inference_steps", str(profile["steps"]),
        "--config_path", str(engine_root / "config" / "config.yaml"),
        "--model_name", str(wan_model),
        "--transformer_path", str(flash_model),
        "--save_path", str(save_dir),
        "--wav2vec_model_dir", str(wav2vec_model),
        "--sampler_name", "Flow_Unipc",
        "--video_length", str(video_length),
        "--partial_video_length", str(partial_length),
        "--chunk_overlap_frames", "8",
        "--guidance_scale", "5.0",
        "--audio_guidance_scale", "2.6",
        "--audio_scale", str(profile["audio_scale"]),
        "--seed", str(int(spec.get("motionSeed", spec.get("seed", 43)))),
        "--teacache_threshold", "0.08",
        "--num_skip_start_steps", "2",
        "--teacache_offload",
        "--GPU_memory_mode", "sequential_cpu_offload",
        "--weight_dtype", "bfloat16",
        "--sample_size", str(resolution), str(resolution),
        "--fps", "25",
        "--shift", "5.0",
    ], cwd=engine_root, capture=True)

    generated = save_dir / f"{reference_image.stem}_output.mp4"
    if not generated.exists():
        candidates = sorted(save_dir.glob("*_output.mp4"), key=lambda item: item.stat().st_mtime, reverse=True)
        if not candidates:
            raise RuntimeError("EchoMimicV3 运行完成，但没有找到半身动作视频。")
        generated = candidates[0]

    width, height = get_video_size(Path(spec.get("ffprobePath", "ffprobe")), forward_video)
    motion_video = work_dir / "ai_body_motion.mp4"
    progress("ai_body_motion", 84, "AI肢体动作已生成，正在恢复原始画幅并准备口型精修")
    run([
        str(spec["ffmpegPath"]), "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(generated), "-an",
        "-vf", f"scale={width}:{height}:flags=lanczos,fps=30,format=yuv420p",
        "-c:v", "libx264", "-preset", "medium" if spec.get("qualityPreset") == "studio" else "veryfast",
        "-crf", "16" if spec.get("qualityPreset") == "studio" else "20",
        "-movflags", "+faststart", str(motion_video),
    ])
    public_preview.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(motion_video, public_preview)
    return motion_video


def build_pro_avatar_prompt(spec: dict) -> tuple[str, str]:
    intensity = str(spec.get("motionIntensity", "natural"))
    intensity_profiles = {
        "subtle": "restrained presenter motion with subtle breathing, small slow nods, and minimal arm travel",
        "natural": "natural presenter motion with relaxed breathing, occasional head nods, and one measured gesture at a time",
        "expressive": "confident medium-amplitude presenter motion with clear but physically plausible arm emphasis",
    }
    motion_style = str(spec.get("motionStyle", "presenter"))
    style_profiles = {
        "presenter": "calm professional delivery, steady eye contact, controlled pacing, and a centered upright posture",
        "product": "friendly product explanation, a slight forward lean for interest, and restrained open-palm emphasis",
        "restrained": "formal business delivery with minimal asymmetrical motion and level relaxed shoulders",
        "expressive": "energetic but realistic delivery with smooth acceleration, brief emphasis holds, and gentle recovery",
        "head_shoulders": "motion limited to natural blinking, head, shoulders, breathing, and small upper-arm shifts",
    }
    hand_safety = str(spec.get("handSafety", "safe"))
    hand_profiles = {
        "safe": "keep hands near the lower frame edge; show at most one simple open palm with fingers together and still",
        "hidden": "keep both hands and all fingers outside the frame, limiting motion to the head, shoulders, and upper arms",
        "simple": "allow at most one visible hand at a time in one slow open-palm gesture with still joined fingers",
    }
    custom_prompt = str(spec.get("motionPrompt", "")).strip()
    translated_prompt = translate_motion_instructions(custom_prompt)
    limb_constraint = ""
    asks_right = any(word in custom_prompt for word in ("右手", "右前臂", "右臂"))
    asks_left = any(word in custom_prompt for word in ("左手", "左前臂", "左臂"))
    if asks_right and not asks_left:
        limb_constraint = "Keep the left arm relaxed and the left hand out of frame; perform the described gesture only with the right forearm and right hand"
    elif asks_left and not asks_right:
        limb_constraint = "Keep the right arm relaxed and the right hand out of frame; perform the described gesture only with the left forearm and left hand"
    prompt_parts = [
        "A photorealistic adult presenter framed from the waist up speaks directly to the camera in a stable locked shot.",
        "Preserve the exact same identity, face shape, eye size, age, skin texture, hairstyle, clothing, body proportions, camera, lighting, and background throughout the entire video.",
        intensity_profiles.get(intensity, intensity_profiles["natural"]),
        style_profiles.get(motion_style, style_profiles["presenter"]),
        hand_profiles.get(hand_safety, hand_profiles["safe"]),
        limb_constraint,
        "Speech drives accurate lip articulation, natural facial micro-expressions, blinking, breathing, shoulders, and upper-body timing. Every gesture starts smoothly, holds briefly only when requested, then returns smoothly to a relaxed centered pose.",
        custom_prompt,
        translated_prompt,
        "Physically plausible arms and hands, realistic fabric response, natural motion continuity across the complete shot, commercial presenter video quality.",
    ]
    hand_negative = (
        "visible hands, visible fingers, emerging hands, "
        if hand_safety == "hidden"
        else "complex finger articulation, rapidly emerging hands, "
    )
    negative_prompt = (
        "static frozen body, mechanical repeated gesture, bad anatomy, distorted torso, twisted arms, missing arms, "
        + hand_negative
        + "malformed hands, fused fingers, extra fingers, missing fingers, hand morphing, rapid waving, identity drift, "
        "changing face, changing age, enlarged eyes, crossed eyes, eye roll, distorted mouth, extra teeth, lip jitter, "
        "fixed expression, motion jump, discontinuous pose, flicker, camera shake, zoom, blur, low detail"
    )
    prompt_text = ". ".join(part.strip().rstrip(".") for part in prompt_parts if part and part.strip()).strip() + "."
    return prompt_text, negative_prompt


def run_wangp_worker(command: list[str], cwd: Path) -> Path:
    print(f"[执行] {command[0]} {command[1]} ...", file=sys.stderr, flush=True)
    creation_flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW") else 0
    worker_env = os.environ.copy()
    worker_env["PYTHONUTF8"] = "1"
    worker_env["PYTHONIOENCODING"] = "utf-8"
    process = subprocess.Popen(
        [str(part) for part in command],
        cwd=str(cwd),
        env=worker_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=creation_flags,
    )
    result_files: list[str] = []
    log_tail: list[str] = []
    assert process.stdout is not None
    for raw_line in process.stdout:
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("AVATAR_STUDIO_EVENT="):
            try:
                event = json.loads(line.split("=", 1)[1])
                event_type = str(event.get("event", ""))
                message = str(event.get("message", "")).strip()
                if event_type == "progress":
                    worker_value = float(event.get("progress", 0) or 0)
                    if 0 <= worker_value <= 1:
                        worker_value *= 100
                    mapped = 69 + int(max(0, min(100, worker_value)) * 0.16)
                    progress("pro_body_motion", mapped, message or "LongCat Pro 正在生成身体动作与原生口型")
                elif event_type in {"initializing", "settings", "status", "info"} and message:
                    progress("pro_body_motion", 68, message[:180])
                elif event_type == "complete":
                    result_files.extend(str(item) for item in event.get("files", []) if item)
            except (ValueError, TypeError, json.JSONDecodeError):
                log_tail.append(line)
            continue
        if line.startswith("AVATAR_STUDIO_RESULT="):
            try:
                payload = json.loads(line.split("=", 1)[1])
                result_files.extend(str(item) for item in payload.get("files", []) if item)
            except json.JSONDecodeError:
                log_tail.append(line)
            continue
        log_tail.append(line)
        log_tail = log_tail[-40:]
        print(f"[WanGP] {line}", file=sys.stderr, flush=True)
    return_code = process.wait()
    if return_code != 0:
        raise RuntimeError("LongCat Avatar Pro 生成失败：" + " | ".join(log_tail[-12:]))
    for item in reversed(result_files):
        candidate = Path(item)
        if candidate.exists() and candidate.is_file():
            return candidate
    raise RuntimeError("LongCat Avatar Pro 已结束，但没有返回可用的视频文件。")


def generate_pro_avatar_motion(
    spec: dict,
    forward_video: Path,
    voice_audio: Path,
    work_dir: Path,
    public_preview: Path,
) -> Path:
    digital_human_root = Path(spec["digitalHumanRoot"])
    wangp_root = digital_human_root / "engines" / "Wan2GP"
    python = wangp_root / "env_venv" / "Scripts" / "python.exe"
    worker = Path(__file__).resolve().parent / "wangp_avatar_worker.py"
    required = (python, worker, wangp_root / "wgp.py", wangp_root / "shared" / "api.py", wangp_root / "wgp_config.json")
    missing = [str(path) for path in required if not path.exists()]
    if missing:
        raise RuntimeError("LongCat Avatar 1.5 Pro 环境未完整安装：" + "、".join(missing))

    reference_image = select_motion_reference(spec, forward_video, work_dir)
    duration = float(spec.get("targetDuration", get_media_duration(Path(spec["ffmpegPath"]), voice_audio)))
    prompt_text, negative_prompt = build_pro_avatar_prompt(spec)
    intensity = str(spec.get("motionIntensity", "natural"))
    amplitude = {"subtle": 0.86, "natural": 1.0, "expressive": 1.14}.get(intensity, 1.0)
    selected_resolution = str(spec.get("proResolution", "480x832"))
    resolution_fallbacks = {
        "480x832": ["480x832", "416x736", "384x672"],
        "416x736": ["416x736", "384x672"],
        "384x672": ["384x672"],
        "832x480": ["832x480", "736x416", "672x384"],
        "736x416": ["736x416", "672x384"],
        "672x384": ["672x384"],
    }
    resolutions = resolution_fallbacks.get(selected_resolution, ["480x832", "416x736", "384x672"])
    pro_output = work_dir / "longcat_result"
    pro_output.mkdir(parents=True, exist_ok=True)
    generated: Path | None = None
    last_error: Exception | None = None
    for attempt, resolution in enumerate(resolutions, start=1):
        if attempt == 1:
            progress("pro_body_motion", 67, f"正在用 LongCat Avatar 1.5 Pro 生成 {duration:.1f} 秒肢体动作与原生口型")
        else:
            progress("pro_body_motion", 67, f"显存不足，正在自动降至 {resolution} 重试；已有任务文件会保留")
        attempt_dir = pro_output / f"attempt_{attempt}_{resolution}"
        attempt_dir.mkdir(parents=True, exist_ok=True)
        command = [
            str(python), "-X", "utf8", str(worker),
            "--wangp-root", str(wangp_root),
            "--image", str(reference_image),
            "--audio", str(voice_audio),
            "--output-dir", str(attempt_dir),
            "--prompt", prompt_text,
            "--negative-prompt", negative_prompt,
            "--model-type", "longcat_avatar_v1_5",
            "--duration", f"{duration:.3f}",
            "--resolution", resolution,
            "--seed", str(int(spec.get("motionSeed", spec.get("seed", 43)))),
            "--motion-amplitude", str(amplitude),
            "--output-name", f"avatar-studio-pro-{safe_name(spec.get('jobId', 'job'))}-{resolution}",
            "--profile", "4",
            "--attention", "sage2",
        ]
        try:
            generated = run_wangp_worker(command, wangp_root)
            break
        except Exception as exc:
            last_error = exc
            message = str(exc).lower()
            memory_error = any(token in message for token in ("out of memory", "insufficient", "unsufficient", "cuda error", "allocation"))
            if not memory_error or attempt >= len(resolutions):
                raise
    if generated is None:
        raise RuntimeError(str(last_error or "LongCat Avatar Pro 未生成视频"))

    motion_video = work_dir / "pro_body_motion.mp4"
    progress("pro_body_motion", 86, "Pro 肢体动作与原生口型已生成，正在标准化画面")
    run([
        str(spec["ffmpegPath"]), "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(generated), "-map", "0:v:0", "-an", "-r", "25",
        "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", str(motion_video),
    ])
    public_preview.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(motion_video, public_preview)
    return motion_video


def build_atempo(factor: float) -> str:
    values = []
    current = float(factor)
    while current > 2.0:
        values.append(2.0)
        current /= 2.0
    while current < 0.5:
        values.append(0.5)
        current /= 0.5
    values.append(current)
    return ",".join(f"atempo={value:.6f}" for value in values)


def find_file(root: Path, names: tuple[str, ...]) -> Path | None:
    if not root.exists():
        return None
    lower_names = {name.lower() for name in names}
    for candidate in root.rglob("*"):
        if candidate.is_file() and candidate.name.lower() in lower_names:
            return candidate
    return None


def run_lip_sync(spec: dict, motion_video: Path, voice_audio: Path, work_dir: Path) -> Path:
    engine_root = Path(spec["digitalHumanRoot"]) / "engines"
    muse_talk_python = Path(spec["digitalHumanRoot"]) / ".venv-musetalk" / "Scripts" / "python.exe"
    python = muse_talk_python if muse_talk_python.exists() else Path(sys.executable)
    muse_talk = next(
        (candidate for candidate in (engine_root / "MuseTalk", engine_root / "musetalk") if (candidate / "scripts" / "inference.py").exists()),
        None,
    )
    wav2lip = next(
        (candidate for candidate in (engine_root / "Wav2Lip", engine_root / "wav2lip") if (candidate / "inference.py").exists()),
        None,
    )
    lip_video = work_dir / "lipsync_video.mp4"

    if muse_talk:
        target_label = f"{float(spec.get('targetDuration', 50)):g}秒"
        generated_motion = spec.get("motionEngine") in {"ai_body", "longcat_pro"}
        lip_progress = 87 if generated_motion else 68
        progress("lipsync", lip_progress, f"正在使用MuseTalk精修{target_label}口型")
        result_dir = work_dir / "musetalk_result"
        result_dir.mkdir(parents=True, exist_ok=True)
        config_path = work_dir / "musetalk_task.yaml"
        motion_yaml_path = str(motion_video).replace("\\", "/")
        audio_yaml_path = str(voice_audio).replace("\\", "/")
        config_path.write_text(
            "task_0:\n"
            f"  video_path: '{motion_yaml_path}'\n"
            f"  audio_path: '{audio_yaml_path}'\n",
            encoding="utf-8",
        )
        command = [
            str(python), "-m", "scripts.inference",
            "--inference_config", str(config_path),
            "--result_dir", str(result_dir),
            "--ffmpeg_path", str(Path(spec["ffmpegPath"]).parent),
            "--whisper_dir", str(muse_talk / "models" / "whisper"),
            "--vae_type", "sd-vae",
            "--fps", "25" if spec.get("motionEngine") == "longcat_pro" else "30",
            "--batch_size", "2",
            "--extra_margin", "12" if spec.get("qualityPreset", "studio") == "studio" else "10",
            "--parsing_mode", "jaw",
            "--use_float16",
        ]
        model_dir = muse_talk / "models" / "musetalkV15"
        if not model_dir.exists():
            model_dir = Path(spec["digitalHumanRoot"]) / "models" / "musetalkV15"
        unet_path = find_file(model_dir, ("unet.pth",))
        unet_config = find_file(model_dir, ("musetalk.json",))
        if unet_path and unet_config:
            command.extend(["--unet_model_path", str(unet_path), "--unet_config", str(unet_config), "--version", "v15"])
        run(command, cwd=muse_talk, capture=True)
        generated = sorted(result_dir.rglob("*.mp4"), key=lambda item: item.stat().st_mtime, reverse=True)
        if not generated:
            raise RuntimeError("MuseTalk运行完成，但没有找到输出MP4。")
        shutil.copy2(generated[0], lip_video)
        return lip_video

    if wav2lip:
        target_label = f"{float(spec.get('targetDuration', 50)):g}秒"
        lip_progress = 87 if spec.get("motionEngine") in {"ai_body", "longcat_pro"} else 68
        progress("lipsync", lip_progress, f"正在使用Wav2Lip精修{target_label}口型")
        checkpoint = find_file(
            Path(spec["digitalHumanRoot"]) / "models",
            ("wav2lip_gan.pth", "wav2lip.pth"),
        )
        if not checkpoint:
            checkpoint = find_file(wav2lip, ("wav2lip_gan.pth", "wav2lip.pth"))
        if not checkpoint:
            raise RuntimeError("已找到Wav2Lip程序，但缺少wav2lip_gan.pth模型权重。")
        run([
            str(python), str(wav2lip / "inference.py"),
            "--checkpoint_path", str(checkpoint),
            "--face", str(motion_video),
            "--audio", str(voice_audio),
            "--outfile", str(lip_video),
        ], cwd=wav2lip, capture=True)
        if not lip_video.exists():
            raise RuntimeError("Wav2Lip未生成预期的口型视频。")
        return lip_video

    raise RuntimeError(
        "缺少口型同步引擎。无跳帧运动预览已经生成；安装MuseTalk或Wav2Lip后即可完成最终数字人。"
    )


def split_subtitle_segments(text: str) -> list[str]:
    sentences = [part.strip() for part in re.split(r"(?<=[。！？!?；;])|(?<=[.])\s+|\n+", text) if part.strip()]
    segments: list[str] = []
    for sentence in sentences:
        if re.search(r"[\u3400-\u9fff]", sentence):
            segments.extend(sentence[index:index + 22] for index in range(0, len(sentence), 22))
        else:
            words = sentence.split()
            segments.extend(" ".join(words[index:index + 9]) for index in range(0, len(words), 9))
    return [segment.strip() for segment in segments if segment.strip()]


def srt_timestamp(seconds: float) -> str:
    milliseconds = max(0, int(round(seconds * 1000)))
    hours, milliseconds = divmod(milliseconds, 3_600_000)
    minutes, milliseconds = divmod(milliseconds, 60_000)
    whole_seconds, milliseconds = divmod(milliseconds, 1000)
    return f"{hours:02d}:{minutes:02d}:{whole_seconds:02d},{milliseconds:03d}"


def create_subtitles(spec: dict, duration: float, output_dir: Path, base_name: str, stamp: str) -> Path | None:
    if spec.get("subtitleMode", "off") == "off":
        return None
    segments = split_subtitle_segments(str(spec.get("scriptText", "")))
    if not segments:
        return None
    weights = [max(1, len(re.sub(r"\s+", "", segment))) for segment in segments]
    total_weight = sum(weights)
    cursor = 0.0
    blocks = []
    for index, (segment, weight) in enumerate(zip(segments, weights), start=1):
        segment_duration = duration * weight / total_weight
        end = duration if index == len(segments) else cursor + segment_duration
        blocks.append(f"{index}\n{srt_timestamp(cursor)} --> {srt_timestamp(end)}\n{segment}\n")
        cursor = end
    subtitle_path = output_dir / f"{base_name}_{stamp}_字幕.srt"
    subtitle_path.write_text("\n".join(blocks), encoding="utf-8-sig")
    return subtitle_path


def mux_final(spec: dict, lip_video: Path, voice_audio: Path, output_path: Path, subtitle_path: Path | None) -> None:
    ffmpeg = Path(spec["ffmpegPath"])
    target = float(spec.get("targetDuration", 50))
    progress("export", 92, "正在合成最终数字人视频")
    quality = spec.get("qualityPreset", "studio")
    command = [
        str(ffmpeg), "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(lip_video), "-i", str(voice_audio),
        "-map", "0:v:0", "-map", "1:a:0", "-t", f"{target:.3f}",
    ]
    if subtitle_path and spec.get("subtitleMode") == "burned":
        subtitle_filter = ffmpeg_filter_path(subtitle_path)
        command.extend(["-vf", f"subtitles='{subtitle_filter}':force_style='FontName=Microsoft YaHei,FontSize=18,Outline=2,Shadow=0,MarginV=42'"])
    command.extend([
        "-c:v", "libx264", "-preset", "medium" if quality == "studio" else "veryfast",
        "-crf", "16" if quality == "studio" else "20",
        "-c:a", "aac", "-b:a", "256k" if quality == "studio" else "192k", "-ar", "48000",
        "-movflags", "+faststart", "-shortest", str(output_path),
    ])
    run(command)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--spec", required=True)
    args = parser.parse_args()
    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))

    job_dir = Path(spec["jobDir"])
    work_dir = job_dir / "work"
    output_dir = Path(spec["outputDir"])
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    base_name = safe_name(spec.get("outputName", "Seedance数字人"))
    motion_engine = spec.get("motionEngine")
    if spec.get("mode") == "full" and motion_engine == "longcat_pro":
        preview_label = "LongCat-Pro动作预览"
    elif spec.get("mode") == "full" and motion_engine == "ai_body":
        preview_label = "AI半身动作预览"
    else:
        preview_label = "无跳帧预览"
    preview_path = output_dir / f"{base_name}_{stamp}_{preview_label}.mp4"

    try:
        reference_audio, forward_video = prepare_reference(spec, work_dir)

        if spec.get("mode") != "full":
            motion_video = create_motion_bed(spec, forward_video, work_dir, preview_path)
            progress("complete", 100, "无跳帧运动预览已生成")
            emit(
                "result",
                previewPath=str(preview_path),
                outputPath="",
                message="无跳帧运动预览已生成；生成完整数字人时可选择AI半身动作或保留参考动作。",
            )
            return 0

        voice_audio = synthesize_voice(spec, reference_audio, work_dir)
        if spec.get("durationMode", "fixed") == "natural":
            natural_duration = get_media_duration(Path(spec["ffmpegPath"]), voice_audio)
            spec["targetDuration"] = max(0.5, min(300.0, natural_duration))
            progress("motion", 64, f"自然语速成片时长为{spec['targetDuration']:.1f}秒")
        if spec.get("motionEngine") == "longcat_pro":
            motion_video = generate_pro_avatar_motion(spec, forward_video, voice_audio, work_dir, preview_path)
        elif spec.get("motionEngine") == "ai_body":
            motion_video = generate_ai_body_motion(spec, forward_video, voice_audio, work_dir, preview_path)
        else:
            motion_video = create_motion_bed(spec, forward_video, work_dir, preview_path)
        if spec.get("motionEngine") == "longcat_pro" and spec.get("proLipSync", "native") == "native":
            progress("lipsync", 89, "正在保留 LongCat 原生口型和脸部细节")
            lip_video = motion_video
        else:
            lip_video = run_lip_sync(spec, motion_video, voice_audio, work_dir)
        output_path = output_dir / f"{base_name}_{stamp}_数字人成片.mp4"
        subtitle_path = create_subtitles(spec, float(spec.get("targetDuration", 50)), output_dir, base_name, stamp)
        mux_final(spec, lip_video, voice_audio, output_path, subtitle_path)
        profile_label = "Studio高质量" if spec.get("qualityPreset", "studio") == "studio" else "快速"
        if spec.get("motionEngine") == "longcat_pro":
            motion_label = "LongCat Avatar 1.5 Pro + "
        elif spec.get("motionEngine") == "ai_body":
            motion_label = "EchoMimicV3 快速动作 + "
        else:
            motion_label = ""
        completion_message = f"{profile_label}{motion_label}数字人成片已生成"
        progress("complete", 100, completion_message)
        emit(
            "result",
            previewPath=str(preview_path),
            outputPath=str(output_path),
            subtitlePath=str(subtitle_path) if subtitle_path else "",
            message=completion_message,
        )
        return 0
    except Exception as exc:
        emit("error", message=str(exc), previewPath=str(preview_path) if preview_path.exists() else "")
        traceback.print_exc(file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
