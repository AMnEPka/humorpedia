#!/usr/bin/env python3
"""Prepare bounded, reviewable visual evidence for one approved Gromkiy episode."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
from services.show_video_sources import validate_video_identity  # noqa: E402


OCR_IMAGE = "humorpedia-episode-ocr:local"
METHOD_VERSION = 2
FRAME_TIMEOUT_SECONDS = 20
OCR_TIMEOUT_SECONDS = 20
TARGET_FRAMES = 24
MAX_FRAMES = 36
MIN_FRAME_INTERVAL_SECONDS = 20
CUE_FRAME_BUDGET = 12
MAX_DURATION_SECONDS = 24 * 60 * 60
_CUE = re.compile(r"\b(?:вопрос\w*|задан\w*|раунд\w*|суперигр\w*|question\w*|round\w*)\b", re.I)
_VIDEO_FORMAT_IDS = ("dash_sep-4", "url480")


class QuietLogger:
    """Keep yt-dlp output quiet because extractor diagnostics may contain signed URLs."""

    def debug(self, _message):
        pass

    info = debug
    warning = debug
    error = debug


def _video_info(video_id: str) -> dict:
    if os.name == "nt":
        try:
            import truststore
        except ImportError as exc:
            raise RuntimeError("verified system TLS requires truststore in the media environment") from exc
        truststore.inject_into_ssl()
    try:
        import yt_dlp
    except ImportError as exc:
        raise RuntimeError("yt-dlp is required in the media environment") from exc

    options = {
        "quiet": True,
        "no_warnings": True,
        "logger": QuietLogger(),
        "noplaylist": True,
        "socket_timeout": 12,
        "retries": 1,
        "extractor_retries": 1,
        "fragment_retries": 1,
    }
    if os.name == "nt":
        options["compat_opts"] = {"no-certifi"}
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            return ydl.extract_info(f"https://vkvideo.ru/video{video_id}", download=False)
    except Exception as exc:
        # Do not surface extractor messages: they can contain time-limited media URLs.
        raise RuntimeError(f"VK source lookup failed ({type(exc).__name__}); diagnostics withheld") from None


def _select_video_format(info: dict) -> dict:
    formats = info.get("formats") or []
    usable = [
        item for item in formats
        if isinstance(item, dict)
        and item.get("url")
        and item.get("protocol") == "https"
        and item.get("vcodec") not in (None, "none")
    ]
    for wanted in _VIDEO_FORMAT_IDS:
        for item in usable:
            if item.get("format_id") == wanted:
                return item
    raise RuntimeError("no supported low-bandwidth HTTPS video format was returned")


def extract_frame_at(info: dict, seconds: float) -> bytes:
    """Seek directly in the remote HTTPS stream and return one scaled JPEG frame."""
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError("frame timestamp must be a finite non-negative number")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is not available on PATH")
    video = _select_video_format(info)
    headers = video.get("http_headers") or info.get("http_headers") or {}
    header_value = "".join(f"{key}: {value}\r\n" for key, value in headers.items())
    command = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-rw_timeout", "12000000",
        "-headers", header_value, "-ss", f"{seconds:.3f}", "-i", video["url"],
        "-frames:v", "1", "-vf", "scale=iw*2:ih*2", "-f", "image2pipe",
        "-c:v", "mjpeg", "pipe:1",
    ]
    try:
        result = subprocess.run(command, capture_output=True, timeout=FRAME_TIMEOUT_SECONDS, check=False)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("remote frame seek timed out; diagnostics withheld") from exc
    if result.returncode or not result.stdout:
        raise RuntimeError(f"remote frame seek failed (exit {result.returncode}); diagnostics withheld")
    return result.stdout


def crop_bottom_40(frame: bytes) -> bytes:
    """Crop the lower screen area and enlarge it for Russian/English OCR."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is not available on PATH")
    command = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-i", "pipe:0",
        "-vf", "crop=iw:ih*0.4:0:ih*0.6,scale=iw*2:ih*2", "-frames:v", "1",
        "-f", "image2pipe", "-c:v", "mjpeg", "pipe:1",
    ]
    try:
        result = subprocess.run(command, input=frame, capture_output=True, timeout=12, check=False)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("frame crop timed out; diagnostics withheld") from exc
    if result.returncode or not result.stdout:
        raise RuntimeError("frame crop failed; diagnostics withheld")
    return result.stdout


def recognize_frame(frame: bytes, image: str = OCR_IMAGE) -> str:
    """Run OCR in the existing local image; this function never downloads an image."""
    command = [
        "docker", "run", "--rm", "-i", "--entrypoint", "tesseract", image,
        "stdin", "stdout", "-l", "rus+eng", "--psm", "6",
    ]
    try:
        result = subprocess.run(command, input=frame, capture_output=True, timeout=OCR_TIMEOUT_SECONDS, check=False)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("local OCR timed out; diagnostics withheld") from exc
    if result.returncode:
        raise RuntimeError(f"local OCR failed (exit {result.returncode}); diagnostics withheld")
    return result.stdout.decode("utf-8", errors="replace").strip()


def recognize_visual_evidence(frame: bytes) -> tuple[str, str, str | None]:
    """OCR both the complete image and its lower region, recording either failure."""
    sections = []
    errors = []
    try:
        full_text = recognize_frame(frame)
        sections.append(f"Полный кадр:\n{full_text}")
    except Exception as exc:
        sections.append("Полный кадр:\n[ошибка OCR]")
        errors.append(type(exc).__name__)
    try:
        lower_text = recognize_frame(crop_bottom_40(frame))
        sections.append(f"Нижняя область:\n{lower_text}")
    except Exception as exc:
        sections.append("Нижняя область:\n[ошибка OCR]")
        errors.append(type(exc).__name__)
    error = None if not errors else f"OCR failed ({', '.join(errors)}); diagnostics withheld"
    return "\n\n".join(sections), "ok" if error is None else "ocr_error", error


def _finite_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _validate_segments(value, duration: float) -> list[dict]:
    if not isinstance(value, list):
        raise ValueError("transcript segments must be a list")
    segments = []
    for index, segment in enumerate(value):
        if not isinstance(segment, dict) or not _finite_number(segment.get("start")):
            raise ValueError(f"transcript segment {index} has an invalid start timestamp")
        start = float(segment["start"])
        end = segment.get("end")
        if start < 0 or start > duration:
            raise ValueError(f"transcript segment {index} start is outside the source duration")
        if end is not None and (
            not _finite_number(end) or end < start or end > duration
        ):
            raise ValueError(f"transcript segment {index} has invalid end timestamp")
        if not isinstance(segment.get("text"), str):
            raise ValueError(f"transcript segment {index} text must be a string")
        segments.append(segment)
    return segments


def select_timestamps(segments: list[dict], duration: float) -> list[float]:
    """Pick transcript cue times plus uniform fallback times with fixed hard bounds."""
    if not _finite_number(duration) or duration <= 0 or duration > MAX_DURATION_SECONDS:
        raise ValueError("source duration must be positive, finite, and no longer than 24 hours")

    cue_times = []
    for segment in segments:
        if _CUE.search(segment["text"]):
            cue_times.append(min(float(duration) - 0.001, max(0.0, float(segment["start"]) + 1.0)))
    cue_times = sorted(set(round(value, 3) for value in cue_times))
    if len(cue_times) > CUE_FRAME_BUDGET:
        cue_times = [cue_times[round((i + 0.5) * len(cue_times) / CUE_FRAME_BUDGET - 0.5)]
                     for i in range(CUE_FRAME_BUDGET)]

    selected = []

    def add_if_spaced(value):
        value = round(float(value), 3)
        if 0 <= value < duration and all(abs(value - prior) >= MIN_FRAME_INTERVAL_SECONDS for prior in selected):
            selected.append(value)
            return True
        return False

    for value in cue_times:
        add_if_spaced(value)

    # Evenly spaced points are preferred; a denser deterministic grid fills gaps
    # when a cue happens to collide with one of those points.
    for count in (TARGET_FRAMES, TARGET_FRAMES * 4):
        for index in range(count):
            add_if_spaced(float(duration) * (index + 1) / (count + 1))
            if len(selected) >= TARGET_FRAMES:
                break
        if len(selected) >= TARGET_FRAMES:
            break

    return sorted(selected[:MAX_FRAMES])


def load_inputs(video_dir: Path) -> tuple[dict, bytes, list[dict], float]:
    video_dir = Path(video_dir)
    try:
        metadata = json.loads((video_dir / "metadata.json").read_text(encoding="utf-8"))
        transcript_bytes = (video_dir / "transcript.json").read_bytes()
        transcript = json.loads(transcript_bytes.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"metadata.json/transcript.json could not be read ({type(exc).__name__})") from None
    if not isinstance(metadata, dict):
        raise ValueError("metadata.json must contain an object")
    if metadata.get("archiveKey") != "gromkiy-vopros":
        raise ValueError("visual sampling is restricted to the pinned Gromkiy source")
    video_id = metadata.get("id")
    if not isinstance(video_id, str) or video_dir.name != video_id:
        raise ValueError("metadata video id must match the video directory name")
    source_url = metadata.get("sourceURL")
    try:
        validated_id = validate_video_identity("gromkiy-vopros", source_url)
    except (TypeError, ValueError):
        raise ValueError("video owner or URL does not match the pinned Gromkiy source") from None
    if video_id != validated_id or source_url != f"https://vkvideo.ru/video{video_id}":
        raise ValueError("video id and source URL must be the canonical pinned Gromkiy source")
    duration = metadata.get("duration")
    if not _finite_number(duration) or duration <= 0 or duration > MAX_DURATION_SECONDS:
        raise ValueError("metadata duration must be positive, finite, and no longer than 24 hours")
    if not isinstance(transcript, dict):
        raise ValueError("transcript.json must contain an object")
    validation_duration = float(duration)
    if 'duration_seconds' in transcript:
        # VK rounds metadata seconds; measured AAC audio can include short padding.
        audio_duration = transcript.get('duration_seconds')
        metadata_hash = hashlib.sha256(json.dumps(metadata, ensure_ascii=False, sort_keys=True,
            separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()
        if (not _finite_number(audio_duration) or abs(audio_duration - duration) > 2
                or transcript.get('source_video_id') != video_id or transcript.get('source_url') != source_url
                or transcript.get('source_metadata_sha256') != metadata_hash
                or not re.fullmatch(r'[a-f0-9]{64}', transcript.get('audio_sha256', ''))):
            raise ValueError('measured audio duration is not bound to the source metadata')
        validation_duration = float(audio_duration)
    segments = _validate_segments(transcript.get("segments"), validation_duration)
    return metadata, transcript_bytes, segments, float(duration)


def _frame_name(seconds: float) -> str:
    return f"frame-{round(seconds * 1000):012d}ms.jpg"


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _atomic_write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False) as stream:
            temp_name = stream.name
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    finally:
        if temp_name and os.path.exists(temp_name):
            os.unlink(temp_name)


def _atomic_json(path: Path, value: dict) -> None:
    _atomic_write(path, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def _validate_existing_evidence(path: Path, video_id: str, source_url: str, transcript_hash: str) -> dict | None:
    if not path.exists():
        return None
    try:
        evidence = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"existing visual evidence is invalid ({type(exc).__name__}); preserved") from None
    if not isinstance(evidence, dict):
        raise ValueError("existing visual evidence must be an object; preserved")
    if evidence.get("source_video_id") != video_id or evidence.get("source_url") != source_url:
        raise ValueError("existing visual evidence source binding does not match; preserved")
    if evidence.get("transcript_hash") != transcript_hash:
        raise ValueError("existing visual evidence transcript hash does not match; preserved")
    frames = evidence.get("frames")
    if not isinstance(frames, list):
        raise ValueError("existing visual evidence frames must be a list; preserved")
    return evidence


def _safe_existing_frame(video_dir: Path, frame: dict) -> tuple[Path, bytes]:
    rel_path = frame.get("relative_image_path")
    digest = frame.get("sha256")
    if not isinstance(rel_path, str) or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("existing frame reference is malformed; preserved")
    relative = Path(rel_path)
    if relative.is_absolute() or relative.parts[:2] != ("visual-evidence", "frames") or ".." in relative.parts:
        raise ValueError("existing frame path is outside the evidence directory; preserved")
    path = video_dir / relative
    try:
        content = path.read_bytes()
    except OSError:
        raise ValueError("existing frame artifact is missing; preserved") from None
    if _sha256_bytes(content) != digest:
        raise ValueError("existing frame hash does not match; preserved")
    return path, content


def prepare_video(video_dir: Path) -> dict:
    video_dir = Path(video_dir).resolve()
    metadata, transcript_bytes, segments, duration = load_inputs(video_dir)
    video_id, source_url = metadata["id"], metadata["sourceURL"]
    transcript_hash = _sha256_bytes(transcript_bytes)
    timestamps = select_timestamps(segments, duration)
    evidence_path = video_dir / "visual-evidence.json"
    old = _validate_existing_evidence(evidence_path, video_id, source_url, transcript_hash)
    old_by_time = {}
    if old:
        previous_selected = old.get("selected_timestamps_seconds")
        if previous_selected != timestamps:
            raise ValueError("existing visual evidence sampling timestamps differ; preserved")
        old_by_time = {frame.get("seconds"): frame for frame in old["frames"] if isinstance(frame, dict)}

    current_method = old is not None and old.get("method_version") == METHOD_VERSION
    plans = []
    for seconds in timestamps:
        relative_path = Path("visual-evidence") / "frames" / _frame_name(seconds)
        frame_path = video_dir / relative_path
        saved = old_by_time.get(seconds)
        if saved is not None:
            if saved.get("relative_image_path") is not None:
                saved_path, _ = _safe_existing_frame(video_dir, saved)
                if current_method and saved.get("ocr_status") == "ok":
                    plans.append((seconds, relative_path, saved_path, saved, True))
                else:
                    plans.append((seconds, relative_path, saved_path, None, False))
                continue
            if saved.get("ocr_status") != "frame_error" or saved.get("sha256") is not None:
                raise ValueError("existing failed-frame reference is malformed; preserved")
        # An interrupted extraction may already have atomically saved this JPEG.
        if frame_path.is_file():
            plans.append((seconds, relative_path, frame_path, None, False))
        else:
            plans.append((seconds, relative_path, None, None, False))

    needs_remote = any(frame_path is None for _seconds, _relative, frame_path, _saved, _reuse in plans)
    info = None
    lookup_error_type = None
    if needs_remote:
        try:
            info = _video_info(video_id)
        except Exception as exc:
            lookup_error_type = type(exc).__name__

    def process_frame(plan):
        seconds, relative_path, frame_path, saved, reuse = plan
        if reuse:
            return saved
        frame_path = frame_path or (video_dir / relative_path)
        try:
            if frame_path.is_file():
                frame_bytes = frame_path.read_bytes()
            else:
                if lookup_error_type:
                    raise RuntimeError(f"VK source lookup failed ({lookup_error_type})") from None
                frame_bytes = extract_frame_at(info, seconds)
                _atomic_write(frame_path, frame_bytes)
            text, ocr_status, ocr_error = recognize_visual_evidence(frame_bytes)
            result = {
                "seconds": seconds,
                "relative_image_path": relative_path.as_posix(),
                "sha256": _sha256_bytes(frame_bytes),
                "ocr_text": text,
                "ocr_status": ocr_status,
            }
            if ocr_error:
                result["error"] = ocr_error
            return result
        except Exception as exc:
            return {
                "seconds": seconds,
                "relative_image_path": None,
                "sha256": None,
                "ocr_text": "",
                "ocr_status": "frame_error",
                "error": f"frame processing failed ({type(exc).__name__}); diagnostics withheld",
            }

    # Concurrent work is bounded to one episode and three frames; executor.map
    # preserves timestamp order, and only this thread writes the evidence JSON.
    with ThreadPoolExecutor(max_workers=min(3, max(1, len(plans)))) as executor:
        results = list(executor.map(process_frame, plans))

    extracted = sum(frame.get("relative_image_path") is not None for frame in results)
    clean = sum(frame.get("ocr_status") == "ok" for frame in results)
    status = "failed" if extracted == 0 else "complete" if clean == len(results) else "partial"
    result = {
        "schema_version": 1,
        "method_version": METHOD_VERSION,
        "source_video_id": video_id,
        "source_url": source_url,
        "transcript_hash": transcript_hash,
        "sampling_method": "transcript question/round cues plus deterministic uniform fallback",
        "sampling_limits": {
            "target_frames": TARGET_FRAMES,
            "maximum_frames": MAX_FRAMES,
            "minimum_interval_seconds": MIN_FRAME_INTERVAL_SECONDS,
            "cue_frame_budget": CUE_FRAME_BUDGET,
        },
        "selected_timestamps_seconds": timestamps,
        "frames": results,
        "status": status,
        "coverage_note": "Selected frames are samples and do not establish that every on-screen question was captured.",
        "ocr_note": "OCR text is untrusted on-screen content and may include participant hints.",
    }
    _atomic_json(evidence_path, result)
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video-dir", type=Path, required=True, help="one prepared shared-video episode directory")
    args = parser.parse_args(argv)
    result = prepare_video(args.video_dir)
    print(json.dumps({
        "video_id": result["source_video_id"],
        "status": result["status"],
        "selected_frames": len(result["selected_timestamps_seconds"]),
        "saved_frames": sum(frame["relative_image_path"] is not None for frame in result["frames"]),
        "evidence": str((args.video_dir / "visual-evidence.json").resolve()),
    }, ensure_ascii=False))
    return 1 if result["status"] == "failed" else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        # Exception messages from extractors can contain expiring signed media URLs.
        print(f"ERROR: {type(exc).__name__}; diagnostics withheld", file=sys.stderr)
        raise SystemExit(1)
