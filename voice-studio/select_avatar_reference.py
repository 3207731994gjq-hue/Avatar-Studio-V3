#!/usr/bin/env python3
"""Choose a clear, steady, neutral-ish identity frame from a short video.

This helper intentionally uses only OpenCV, which is already present in the
MuseTalk runtime. It never edits the source video. A small JSON sidecar is
written next to the selected frame so a job remains diagnosable.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def read_frame(capture: cv2.VideoCapture, seconds: float) -> np.ndarray | None:
    capture.set(cv2.CAP_PROP_POS_MSEC, max(0.0, seconds) * 1000.0)
    ok, frame = capture.read()
    return frame if ok and frame is not None else None


def score_candidate(
    capture: cv2.VideoCapture,
    frame: np.ndarray,
    seconds: float,
    face_detector: cv2.CascadeClassifier,
    eye_detector: cv2.CascadeClassifier,
    smile_detector: cv2.CascadeClassifier,
) -> dict:
    height, width = frame.shape[:2]
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    faces = face_detector.detectMultiScale(
        gray,
        scaleFactor=1.08,
        minNeighbors=5,
        minSize=(max(36, width // 12), max(36, height // 12)),
    )
    if len(faces) == 0:
        return {"time": round(seconds, 3), "score": -100.0, "reason": "no_face"}

    x, y, face_width, face_height = max(faces, key=lambda item: int(item[2]) * int(item[3]))
    face_gray = gray[y : y + face_height, x : x + face_width]
    if face_gray.size == 0:
        return {"time": round(seconds, 3), "score": -100.0, "reason": "empty_face"}

    sharpness_raw = float(cv2.Laplacian(face_gray, cv2.CV_64F).var())
    sharpness = clamp(math.log1p(sharpness_raw) / math.log1p(1400.0), 0.0, 1.0)

    face_center_x = (x + face_width / 2.0) / width
    face_center_y = (y + face_height / 2.0) / height
    center_distance = math.sqrt(((face_center_x - 0.5) / 0.5) ** 2 + ((face_center_y - 0.40) / 0.6) ** 2)
    centered = clamp(1.0 - center_distance, 0.0, 1.0)
    face_ratio = face_height / height
    # A sudden large face usually means the speaker has leaned toward the
    # camera for emphasis. Prefer the normal medium shot used during most of a
    # reference clip, while still accepting tighter source material.
    face_scale = clamp(1.0 - abs(face_ratio - 0.215) / 0.13, 0.0, 1.0)
    oversize_penalty = clamp((face_ratio - 0.255) / 0.09, 0.0, 1.0)

    upper_face = face_gray[: max(1, int(face_height * 0.60)), :]
    eyes = eye_detector.detectMultiScale(
        upper_face,
        scaleFactor=1.08,
        minNeighbors=5,
        minSize=(max(8, face_width // 12), max(6, face_height // 14)),
    )
    eye_score = 1.0 if len(eyes) >= 2 else (0.35 if len(eyes) == 1 else 0.0)

    # An open mouth creates a comparatively large dark region in the central
    # lower face. Penalising that region strongly avoids using a mid-phoneme
    # frame as the identity reference.
    mouth = face_gray[
        int(face_height * 0.60) : int(face_height * 0.90),
        int(face_width * 0.18) : int(face_width * 0.82),
    ]
    dark_threshold = min(78.0, float(np.mean(face_gray)) * 0.48)
    mouth_dark_ratio = float(np.mean(mouth < dark_threshold)) if mouth.size else 1.0
    bright_threshold = min(245.0, float(np.mean(face_gray)) + 48.0)
    mouth_bright_ratio = float(np.mean(mouth > bright_threshold)) if mouth.size else 1.0
    smiles = smile_detector.detectMultiScale(
        mouth,
        scaleFactor=1.15,
        minNeighbors=18,
        minSize=(max(12, face_width // 5), max(6, face_height // 12)),
    ) if mouth.size else ()
    wide_smile_penalty = 0.10 if len(smiles) else 0.0

    # Prefer a moment with little short-term facial movement. This reduces the
    # chance of selecting motion blur or an extreme expression transition.
    movement_samples = []
    face_size = (face_width, face_height)
    for offset in (-0.08, 0.08):
        nearby = read_frame(capture, seconds + offset)
        if nearby is None:
            continue
        nearby_gray = cv2.cvtColor(nearby, cv2.COLOR_BGR2GRAY)
        nearby_face = nearby_gray[y : y + face_height, x : x + face_width]
        if nearby_face.shape[:2] != (face_height, face_width):
            continue
        nearby_face = cv2.resize(nearby_face, face_size)
        movement_samples.append(float(cv2.absdiff(face_gray, nearby_face).mean()) / 255.0)
    movement = float(np.mean(movement_samples)) if movement_samples else 0.15

    brightness = float(np.mean(face_gray)) / 255.0
    exposure = clamp(1.0 - abs(brightness - 0.58) / 0.58, 0.0, 1.0)
    score = (
        2.2 * sharpness
        + 2.0 * centered
        + 1.4 * face_scale
        + 1.3 * eye_score
        + 0.8 * exposure
        - 8.5 * mouth_dark_ratio
        - 4.0 * mouth_bright_ratio
        - 4.0 * movement
        - 1.4 * oversize_penalty
        - wide_smile_penalty
    )
    return {
        "time": round(seconds, 3),
        "score": round(score, 5),
        "sharpness": round(sharpness_raw, 3),
        "eyes": int(len(eyes)),
        "smiles": int(len(smiles)),
        "mouthDarkRatio": round(mouth_dark_ratio, 5),
        "mouthBrightRatio": round(mouth_bright_ratio, 5),
        "movement": round(movement, 5),
        "face": [int(x), int(y), int(face_width), int(face_height)],
    }


def add_landmark_expression_scores(candidates: list[dict], frames: dict, musetalk_root: Path) -> None:
    """Use MuseTalk's already-installed DWPose model to reject tense frames."""
    config = musetalk_root / "musetalk" / "utils" / "dwpose" / "rtmpose-l_8xb32-270e_coco-ubody-wholebody-384x288.py"
    checkpoint = musetalk_root / "models" / "dwpose" / "dw-ll_ucoco_384.pth"
    if not config.exists() or not checkpoint.exists():
        return

    original_cwd = Path.cwd()
    try:
        os.chdir(musetalk_root)
        sys.path.insert(0, str(musetalk_root))
        import torch
        from mmpose.apis import inference_topdown, init_model
        from mmpose.structures import merge_data_samples
        from musetalk.utils.dwpose import cspnext_lite  # noqa: F401

        # Relative paths avoid a Windows limitation in MMEngine's file loader
        # when the installation path contains Chinese characters.
        model = init_model(
            "./musetalk/utils/dwpose/rtmpose-l_8xb32-270e_coco-ubody-wholebody-384x288.py",
            "./models/dwpose/dw-ll_ucoco_384.pth",
            device="cuda:0" if torch.cuda.is_available() else "cpu",
        )
        for candidate in candidates:
            if candidate.get("score", -100.0) <= -90.0:
                continue
            frame = frames.get(candidate["time"])
            if frame is None:
                continue
            result = merge_data_samples(inference_topdown(model, frame))
            landmarks = result.pred_instances.keypoints[0][23:91]
            face_height = max(1.0, float(np.ptp(landmarks[:, 1])))
            face_width = max(1.0, float(np.ptp(landmarks[:, 0])))
            mouth_open = float(np.mean([
                np.linalg.norm(landmarks[61] - landmarks[67]),
                np.linalg.norm(landmarks[62] - landmarks[66]),
                np.linalg.norm(landmarks[63] - landmarks[65]),
            ])) / face_height
            eye_open = float(np.mean([
                np.linalg.norm(landmarks[37] - landmarks[41]),
                np.linalg.norm(landmarks[38] - landmarks[40]),
                np.linalg.norm(landmarks[43] - landmarks[47]),
                np.linalg.norm(landmarks[44] - landmarks[46]),
            ])) / face_height
            brow_gap = float(np.linalg.norm(landmarks[21] - landmarks[22])) / face_width
            brow_eye = float(np.mean(landmarks[36:48, 1]) - np.mean(landmarks[17:27, 1])) / face_height

            frown_penalty = clamp((0.202 - brow_gap) / 0.035, 0.0, 1.0)
            mouth_penalty = clamp(mouth_open / 0.12, 0.0, 1.0)
            eye_penalty = clamp(abs(eye_open - 0.060) / 0.055, 0.0, 1.0)
            surprise_penalty = clamp((brow_eye - 0.175) / 0.055, 0.0, 1.0)
            relaxed_brow = clamp((brow_gap - 0.182) / 0.040, 0.0, 1.0)
            relaxed_forehead = clamp((brow_eye - 0.110) / 0.055, 0.0, 1.0)
            expression_adjustment = (
                1.25 * relaxed_brow
                + 0.75 * relaxed_forehead
                - 1.25 * mouth_penalty
                - 1.10 * frown_penalty
                - 0.55 * eye_penalty
                - 0.35 * surprise_penalty
            )
            candidate["score"] = round(float(candidate["score"]) + expression_adjustment, 5)
            candidate["landmarks"] = {
                "mouthOpen": round(mouth_open, 5),
                "eyeOpen": round(eye_open, 5),
                "browGap": round(brow_gap, 5),
                "browEye": round(brow_eye, 5),
                "adjustment": round(expression_adjustment, 5),
            }
        del model
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception as exc:
        # Haar-based selection remains a safe fallback on partial installs.
        print(f"DWPose expression scoring unavailable: {exc}", file=sys.stderr)
    finally:
        os.chdir(original_cwd)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--video", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--samples", type=int, default=12)
    parser.add_argument("--musetalk-root", default="")
    args = parser.parse_args()

    video_path = Path(args.video).resolve()
    output_path = Path(args.output).resolve()
    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        raise RuntimeError(f"Unable to open reference video: {video_path}")

    fps = float(capture.get(cv2.CAP_PROP_FPS) or 25.0)
    frame_count = float(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0)
    duration = frame_count / fps if frame_count > 0 and fps > 0 else 10.0
    start = min(max(0.65, duration * 0.10), max(0.0, duration - 0.2))
    end = max(start, duration - min(0.35, duration * 0.06))
    sample_count = max(6, min(24, int(args.samples)))
    times = np.linspace(start, end, sample_count).tolist() if end > start else [start]

    data_root = Path(cv2.data.haarcascades)
    # OpenCV's Windows FileStorage cannot open classifier XML files through a
    # path containing non-ASCII characters. Copy only these small, read-only
    # definitions to the per-user temporary directory before loading them.
    detector_root = Path(tempfile.gettempdir()) / "avatar-studio-cv2"
    detector_root.mkdir(parents=True, exist_ok=True)

    def detector(name: str) -> cv2.CascadeClassifier:
        source = data_root / name
        target = detector_root / name
        if not target.exists() or target.stat().st_size != source.stat().st_size:
            shutil.copy2(source, target)
        loaded = cv2.CascadeClassifier(str(target))
        if loaded.empty():
            raise RuntimeError(f"Unable to load OpenCV detector: {name}")
        return loaded

    face_detector = detector("haarcascade_frontalface_default.xml")
    eye_detector = detector("haarcascade_eye_tree_eyeglasses.xml")
    smile_detector = detector("haarcascade_smile.xml")

    candidates = []
    frames = {}
    for seconds in times:
        frame = read_frame(capture, float(seconds))
        if frame is None:
            continue
        candidate = score_candidate(
            capture,
            frame,
            float(seconds),
            face_detector,
            eye_detector,
            smile_detector,
        )
        candidates.append(candidate)
        frames[candidate["time"]] = frame

    capture.release()
    musetalk_root = Path(args.musetalk_root).resolve() if args.musetalk_root else None
    if musetalk_root and musetalk_root.exists():
        add_landmark_expression_scores(candidates, frames, musetalk_root)

    usable = [item for item in candidates if item.get("score", -100.0) > -90.0]
    if not usable:
        raise RuntimeError("No clear frontal face was found in the selected reference clip")
    selected = max(usable, key=lambda item: float(item["score"]))
    selected_frame = frames[selected["time"]]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    encoded, image_bytes = cv2.imencode(".jpg", selected_frame, [cv2.IMWRITE_JPEG_QUALITY, 96])
    if not encoded:
        raise RuntimeError(f"Unable to write selected frame: {output_path}")
    # NumPy's tofile supports Unicode Windows paths; cv2.imwrite does not in
    # some OpenCV wheels.
    image_bytes.tofile(str(output_path))

    diagnostics = {
        "video": str(video_path),
        "selectedTime": selected["time"],
        "selectedScore": selected["score"],
        "candidates": candidates,
    }
    diagnostics_path = output_path.with_suffix(".selection.json")
    diagnostics_path.write_text(json.dumps(diagnostics, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(diagnostics, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
