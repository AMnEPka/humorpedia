import hashlib
import importlib.util
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "prepare-show-frames.py"
if not SCRIPT.is_file():
    pytest.skip("Media CLI tests run from the full checkout, outside the backend-only image", allow_module_level=True)
spec = importlib.util.spec_from_file_location("prepare_show_frames", SCRIPT)
prepare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare)


def test_timestamp_selection_prefers_question_cues_and_stays_bounded():
    segments = [
        {"start": 100 + index * 80, "end": 101 + index * 80, "text": f"Вопрос {index}?"}
        for index in range(30)
    ]

    selected = prepare.select_timestamps(segments, 3600)

    assert 18 <= len(selected) <= 30
    assert selected == sorted(set(selected))
    assert min(right - left for left, right in zip(selected, selected[1:])) >= 20
    assert all(0 <= seconds < 3600 for seconds in selected)
    assert len(selected) <= 36


def test_measured_audio_padding_is_allowed_only_with_exact_source_binding(tmp_path):
    directory = tmp_path / '-203677279_456242734'
    directory.mkdir()
    metadata = {'id': directory.name, 'sourceURL': f'https://vkvideo.ru/video{directory.name}',
                'archiveKey': 'gromkiy-vopros', 'duration': 1200}
    transcript = {'segments': [{'start': 1190, 'end': 1200.8, 'text': 'Конец'}],
        'duration_seconds': 1200.85, 'source_video_id': directory.name, 'source_url': metadata['sourceURL'],
        'audio_sha256': 'a' * 64, 'source_metadata_sha256': hashlib.sha256(json.dumps(metadata,
            ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()}
    (directory / 'metadata.json').write_text(json.dumps(metadata), encoding='utf-8')
    (directory / 'transcript.json').write_text(json.dumps(transcript), encoding='utf-8')
    assert prepare.load_inputs(directory)[3] == 1200  # Frame sampling stays inside video metadata duration.
    transcript['duration_seconds'] = 1250
    (directory / 'transcript.json').write_text(json.dumps(transcript), encoding='utf-8')
    with pytest.raises(ValueError, match='bound to the source'):
        prepare.load_inputs(directory)


def test_timestamp_selection_uses_uniform_fallback_when_transcript_has_no_cues():
    selected = prepare.select_timestamps(
        [{"start": 0, "end": 1, "text": "обычная реплика"}], 3600
    )

    assert len(selected) == 24
    assert selected[0] > 0
    assert selected[-1] < 3600
    assert selected == prepare.select_timestamps(
        [{"start": 0, "end": 1, "text": "обычная реплика"}], 3600
    )


def test_source_binding_rejects_other_archive_owner(tmp_path):
    video_dir = tmp_path / "-213802301_456241388"
    video_dir.mkdir()
    metadata = {
        "id": video_dir.name,
        "sourceURL": f"https://vkvideo.ru/video{video_dir.name}",
        "archiveKey": "gromkiy-vopros",
        "duration": 100,
    }
    (video_dir / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
    (video_dir / "transcript.json").write_text('{"segments": []}', encoding="utf-8")

    with pytest.raises(ValueError, match="pinned Gromkiy source"):
        prepare.load_inputs(video_dir)


def test_source_binding_rejects_directory_id_mismatch(tmp_path):
    metadata = {
        "id": "-203677279_456242734",
        "sourceURL": "https://vkvideo.ru/video-203677279_456242734",
        "archiveKey": "gromkiy-vopros",
        "duration": 100,
    }
    (tmp_path / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
    (tmp_path / "transcript.json").write_text('{"segments": []}', encoding="utf-8")

    with pytest.raises(ValueError, match="directory name"):
        prepare.load_inputs(tmp_path)


def test_resume_reuses_frame_and_preserves_its_hash(tmp_path, monkeypatch):
    video_dir = tmp_path / "-203677279_456242734"
    video_dir.mkdir()
    metadata = {
        "id": video_dir.name,
        "sourceURL": f"https://vkvideo.ru/video{video_dir.name}",
        "archiveKey": "gromkiy-vopros",
        "duration": 1200,
    }
    (video_dir / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
    transcript_bytes = json.dumps(
        {"segments": [{"start": 10, "end": 11, "text": "Вопрос"}]},
        ensure_ascii=False,
    ).encode("utf-8")
    (video_dir / "transcript.json").write_bytes(transcript_bytes)
    frame_path = video_dir / "visual-evidence" / "frames" / "frame-000010000ms.jpg"
    frame_path.parent.mkdir(parents=True)
    frame_path.write_bytes(b"old-frame")
    frame_hash = hashlib.sha256(b"old-frame").hexdigest()
    transcript_hash = hashlib.sha256(transcript_bytes).hexdigest()
    evidence_path = video_dir / "visual-evidence.json"
    evidence_path.write_text(
        json.dumps(
            {
                "method_version": 2,
                "source_video_id": video_dir.name,
                "source_url": metadata["sourceURL"],
                "transcript_hash": transcript_hash,
                "selected_timestamps_seconds": [10.0],
                "frames": [
                    {
                        "seconds": 10.0,
                        "relative_image_path": "visual-evidence/frames/frame-000010000ms.jpg",
                        "sha256": frame_hash,
                        "ocr_text": "старый текст",
                        "ocr_status": "ok",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(prepare, "_video_info", lambda _video_id: pytest.fail("must resume"))
    monkeypatch.setattr(prepare, "extract_frame_at", lambda *_args: pytest.fail("must resume"))
    monkeypatch.setattr(prepare, "recognize_frame", lambda *_args: pytest.fail("must resume"))
    monkeypatch.setattr(prepare, "select_timestamps", lambda *_args: [10.0])

    result = prepare.prepare_video(video_dir)

    assert result["frames"][0]["sha256"] == frame_hash
    assert result["frames"][0]["ocr_text"] == "старый текст"
    assert json.loads(evidence_path.read_text(encoding="utf-8"))["frames"][0]["sha256"] == frame_hash


def test_resume_rejects_transcript_change_without_replacing_evidence(tmp_path):
    video_dir = tmp_path / "-203677279_456242734"
    video_dir.mkdir()
    metadata = {
        "id": video_dir.name,
        "sourceURL": f"https://vkvideo.ru/video{video_dir.name}",
        "archiveKey": "gromkiy-vopros",
        "duration": 1200,
    }
    (video_dir / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
    (video_dir / "transcript.json").write_text('{"segments": []}', encoding="utf-8")
    evidence_path = video_dir / "visual-evidence.json"
    original = json.dumps({
        "source_video_id": video_dir.name,
        "source_url": metadata["sourceURL"],
        "transcript_hash": "stale",
        "frames": [],
    })
    evidence_path.write_text(original, encoding="utf-8")

    with pytest.raises(ValueError, match="transcript hash"):
        prepare.prepare_video(video_dir)

    assert evidence_path.read_text(encoding="utf-8") == original


def test_malformed_transcript_timestamp_is_rejected(tmp_path):
    video_dir = tmp_path / "-203677279_456242734"
    video_dir.mkdir()
    metadata = {
        "id": video_dir.name,
        "sourceURL": f"https://vkvideo.ru/video{video_dir.name}",
        "archiveKey": "gromkiy-vopros",
        "duration": 1200,
    }
    (video_dir / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
    (video_dir / "transcript.json").write_text(
        '{"segments":[{"start":"bad","end":2,"text":"Вопрос"}]}', encoding="utf-8"
    )

    with pytest.raises(ValueError, match="invalid start timestamp"):
        prepare.load_inputs(video_dir)


def test_frame_failures_are_written_and_do_not_report_successful_ocr(tmp_path, monkeypatch):
    video_dir = tmp_path / "-203677279_456242734"
    video_dir.mkdir()
    metadata = {
        "id": video_dir.name,
        "sourceURL": f"https://vkvideo.ru/video{video_dir.name}",
        "archiveKey": "gromkiy-vopros",
        "duration": 1200,
    }
    (video_dir / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
    (video_dir / "transcript.json").write_text(
        json.dumps({"segments": [{"start": 10, "end": 11, "text": "Вопрос"}]}),
        encoding="utf-8",
    )
    monkeypatch.setattr(prepare, "_video_info", lambda _video_id: {"formats": []})
    monkeypatch.setattr(prepare, "select_timestamps", lambda *_args: [10.0])
    monkeypatch.setattr(prepare, "extract_frame_at", lambda *_args: (_ for _ in ()).throw(RuntimeError("private url")))

    result = prepare.prepare_video(video_dir)

    assert result["frames"][0]["ocr_status"] == "frame_error"
    assert "private url" not in json.dumps(result)
    assert (video_dir / "visual-evidence.json").is_file()


def test_resume_retries_only_failed_frame_and_keeps_successful_hashes(tmp_path, monkeypatch):
    video_dir = tmp_path / "-203677279_456242734"
    video_dir.mkdir()
    metadata = {
        "id": video_dir.name,
        "sourceURL": f"https://vkvideo.ru/video{video_dir.name}",
        "archiveKey": "gromkiy-vopros",
        "duration": 1200,
    }
    (video_dir / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
    transcript_bytes = b'{"segments":[]}'
    (video_dir / "transcript.json").write_bytes(transcript_bytes)
    monkeypatch.setattr(prepare, "select_timestamps", lambda *_args: [10.0, 40.0, 70.0])
    monkeypatch.setattr(prepare, "_video_info", lambda _video_id: {"formats": []})
    monkeypatch.setattr(prepare, "crop_bottom_40", lambda frame: b"crop:" + frame)
    monkeypatch.setattr(prepare, "recognize_frame", lambda frame: frame.decode("ascii"))
    failed_once = {40.0: True}
    extracted = []

    def extract(_info, seconds):
        extracted.append(seconds)
        if seconds == 40.0 and failed_once[seconds]:
            failed_once[seconds] = False
            raise RuntimeError("remote seek failure")
        return f"frame:{seconds}".encode("ascii")

    monkeypatch.setattr(prepare, "extract_frame_at", extract)
    first = prepare.prepare_video(video_dir)
    successful_hashes = {
        frame["seconds"]: frame["sha256"] for frame in first["frames"] if frame["sha256"]
    }
    assert first["frames"][1]["ocr_status"] == "frame_error"
    assert sorted(extracted) == [10.0, 40.0, 70.0]

    extracted.clear()
    second = prepare.prepare_video(video_dir)

    assert extracted == [40.0]
    assert {frame["seconds"]: frame["sha256"] for frame in second["frames"] if frame["sha256"]} == {
        **successful_hashes,
        40.0: hashlib.sha256(b"frame:40.0").hexdigest(),
    }
    assert second["frames"][0]["ocr_text"].startswith("Полный кадр:")
    assert "\n\nНижняя область:\ncrop:" in second["frames"][0]["ocr_text"]


def test_old_bottom_crop_evidence_reuses_jpeg_but_repeats_full_and_crop_ocr(tmp_path, monkeypatch):
    video_dir = tmp_path / "-203677279_456242734"
    video_dir.mkdir()
    metadata = {
        "id": video_dir.name,
        "sourceURL": f"https://vkvideo.ru/video{video_dir.name}",
        "archiveKey": "gromkiy-vopros",
        "duration": 1200,
    }
    (video_dir / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
    transcript_bytes = b'{"segments":[]}'
    (video_dir / "transcript.json").write_bytes(transcript_bytes)
    monkeypatch.setattr(prepare, "select_timestamps", lambda *_args: [10.0])
    image_path = video_dir / "visual-evidence" / "frames" / "frame-000000010000ms.jpg"
    image_path.parent.mkdir(parents=True)
    image_path.write_bytes(b"cached jpeg")
    evidence_path = video_dir / "visual-evidence.json"
    evidence_path.write_text(json.dumps({
        "method_version": 1,
        "source_video_id": video_dir.name,
        "source_url": metadata["sourceURL"],
        "transcript_hash": hashlib.sha256(transcript_bytes).hexdigest(),
        "selected_timestamps_seconds": [10.0],
        "frames": [{
            "seconds": 10.0,
            "relative_image_path": "visual-evidence/frames/frame-000000010000ms.jpg",
            "sha256": hashlib.sha256(b"cached jpeg").hexdigest(),
            "ocr_text": "cached lower-only text",
            "ocr_status": "ok",
        }],
    }), encoding="utf-8")
    monkeypatch.setattr(prepare, "extract_frame_at", lambda *_args: pytest.fail("cached image must be reused"))
    monkeypatch.setattr(prepare, "crop_bottom_40", lambda frame: b"crop:" + frame)
    ocr_calls = []

    def recognize(frame):
        ocr_calls.append(frame)
        return "full result" if frame.startswith(b"cached jpeg") else "lower result"

    monkeypatch.setattr(prepare, "recognize_frame", recognize)

    result = prepare.prepare_video(video_dir)

    assert len(ocr_calls) == 2
    assert result["frames"][0]["sha256"] == hashlib.sha256(b"cached jpeg").hexdigest()
    assert result["frames"][0]["ocr_text"] == "Полный кадр:\nfull result\n\nНижняя область:\nlower result"
