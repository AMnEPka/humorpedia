#!/usr/bin/env python3
"""Transcribe one prepared Gromkiy Vopros video from its audio track using local CUDA Whisper."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
import uuid
import wave

BACKEND = Path(__file__).resolve().parents[1] / 'backend'
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from services.show_video_sources import normalize_video_url, validate_video_identity  # noqa: E402

DEFAULT_MODEL = 'large-v3-turbo'
DEFAULT_BATCH_SIZE = 8
MAX_VAD_OVERRUN_SECONDS = 1.0
_DLL_DIRECTORY_HANDLES = []
_PREPARE_HELPERS = None
RANGE_CHUNK_BYTES = 1024 * 1024
MAX_AUDIO_BYTES = 512 * 1024 * 1024
RANGE_TIMEOUT_SECONDS = 20
RANGE_WORKERS = 4
_CONTENT_RANGE = re.compile(r'bytes (\d+)-(\d+)/(\d+)\Z')


def _positive_int(value):
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise argparse.ArgumentTypeError('must be a positive integer') from exc
    if parsed < 1:
        raise argparse.ArgumentTypeError('must be a positive integer')
    return parsed


def _parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--video-dir', type=Path, required=True, help='Prepared directory for one official video')
    parser.add_argument('--audio-file', type=Path, help='Existing WAV file; skips audio download')
    parser.add_argument('--model', default=DEFAULT_MODEL)
    parser.add_argument('--batch-size', type=_positive_int, default=DEFAULT_BATCH_SIZE)
    parser.add_argument('--cleanup-downloaded-audio', action='store_true',
                        help='Remove only the audio WAV downloaded by this run after both transcript outputs validate')
    return parser


def _load_prepare_helpers():
    global _PREPARE_HELPERS
    if _PREPARE_HELPERS is None:
        path = Path(__file__).resolve().with_name('prepare-show-video.py')
        namespace = {'__file__': str(path), '__name__': 'prepare_show_video_audio_helpers'}
        exec(compile(path.read_text(encoding='utf-8'), str(path), 'exec'), namespace)
        _PREPARE_HELPERS = namespace
    return _PREPARE_HELPERS


def _load_source_metadata(video_dir):
    video_dir = Path(video_dir).resolve()
    metadata_path = video_dir / 'metadata.json'
    try:
        metadata = json.loads(metadata_path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError('video directory must contain readable metadata.json') from exc
    if not isinstance(metadata, dict):
        raise ValueError('metadata.json must contain an object')
    if metadata.get('archiveKey') != 'gromkiy-vopros':
        raise ValueError('this command only supports the official Gromkiy archive')
    video_id = metadata.get('id')
    source_url = metadata.get('sourceURL')
    try:
        validated_id = validate_video_identity('gromkiy-vopros', source_url)
        canonical_url = normalize_video_url(source_url)
    except (TypeError, ValueError) as exc:
        raise ValueError('metadata source is not an official Gromkiy VK video') from exc
    if video_id != validated_id or video_dir.name != video_id.replace('/', '_'):
        raise ValueError('video directory and metadata source ID do not match')
    if source_url != canonical_url:
        raise ValueError('metadata source URL must be canonical')
    duration = metadata.get('duration')
    if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not math.isfinite(duration) or duration <= 0:
        raise ValueError('metadata must contain a finite positive source duration')
    return metadata


def _validate_wav(path, source_duration):
    path = Path(path).resolve()
    try:
        with wave.open(str(path), 'rb') as audio:
            frames = audio.getnframes()
            rate = audio.getframerate()
            channels = audio.getnchannels()
            if frames < 1 or rate < 1 or channels < 1:
                raise ValueError('WAV must contain non-empty audio frames')
            duration = frames / rate
    except (OSError, EOFError, wave.Error) as exc:
        raise ValueError('audio input must be a readable WAV file') from exc
    if not math.isfinite(duration) or abs(duration - float(source_duration)) > 2.0:
        raise ValueError('audio duration differs from source metadata by more than 2 seconds')
    return duration


def _sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as source:
        for block in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def _metadata_sha256(metadata):
    payload = json.dumps(metadata, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def _segment_value(segment, key):
    if isinstance(segment, dict):
        return segment.get(key)
    return getattr(segment, key, None)


def _normalize_segments(segments, duration):
    if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not math.isfinite(duration) or duration <= 0:
        raise ValueError('audio duration must be finite and positive')
    normalized = []
    for segment in segments:
        start = _segment_value(segment, 'start')
        end = _segment_value(segment, 'end')
        text = _segment_value(segment, 'text')
        if (isinstance(start, bool) or isinstance(end, bool)
                or not isinstance(start, (int, float)) or not isinstance(end, (int, float))
                or not math.isfinite(start) or not math.isfinite(end)
                or start < 0 or end <= start or start >= duration
                or end > duration + MAX_VAD_OVERRUN_SECONDS):
            raise ValueError('segment timing exceeds audio duration or is invalid')
        if end > duration:
            end = duration
        clean_text = text.strip() if isinstance(text, str) else ''
        if not clean_text:
            continue
        if end <= start:
            raise ValueError('segment timing exceeds audio duration or is invalid')
        normalized.append({'start': float(start), 'end': float(end), 'text': clean_text})
    normalized.sort(key=lambda item: (item['start'], item['end']))
    return normalized


def _format_time(seconds):
    total_ms = max(0, round(float(seconds) * 1000))
    hours, remainder = divmod(total_ms, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f'{hours:02d}:{minutes:02d}:{secs:02d}.{millis:03d}'


def _render_text(segments):
    lines = [f"[{_format_time(item['start'])}–{_format_time(item['end'])}] {item['text']}" for item in segments]
    return '\n'.join(lines) + ('\n' if lines else '')


def _tool_version():
    try:
        return importlib.metadata.version('faster-whisper')
    except importlib.metadata.PackageNotFoundError as exc:
        raise RuntimeError('install faster-whisper in the isolated media venv') from exc


def _settings(batch_size):
    return {
        'batch_size': batch_size,
        'language': 'ru',
        'vad_filter': True,
        'condition_on_previous_text': False,
    }


def _existing_outputs(video_dir, metadata, model_name, batch_size, tool_version, audio_sha256=None):
    json_path = video_dir / 'transcript.audio.json'
    text_path = video_dir / 'transcript.audio.txt'
    if not json_path.exists() and not text_path.exists():
        return None
    if not json_path.is_file() or not text_path.is_file():
        raise FileExistsError('incomplete audio transcript outputs; preserve and inspect them before retrying')
    try:
        transcript = json.loads(json_path.read_text(encoding='utf-8'))
        text = text_path.read_text(encoding='utf-8')
    except (OSError, json.JSONDecodeError, UnicodeError) as exc:
        raise FileExistsError('existing audio transcript outputs are incomplete or invalid') from exc
    if not isinstance(transcript, dict) or not isinstance(transcript.get('segments'), list):
        raise FileExistsError('existing audio transcript outputs are incomplete or invalid')
    required = {
        'source_video_id': metadata['id'],
        'source_url': metadata['sourceURL'],
        'source_metadata_sha256': _metadata_sha256(metadata),
        'model': model_name,
        'device': 'cuda',
        'compute_type': 'float16',
        'settings': _settings(batch_size),
        'tool_version': tool_version,
    }
    if any(transcript.get(key) != value for key, value in required.items()):
        raise FileExistsError('existing audio transcript settings do not match this request')
    duration = transcript.get('duration_seconds')
    digest = transcript.get('audio_sha256')
    if (isinstance(duration, bool) or not isinstance(duration, (int, float)) or not math.isfinite(duration)
            or duration <= 0 or abs(duration - metadata['duration']) > 2.0
            or not isinstance(digest, str) or len(digest) != 64
            or any(character not in '0123456789abcdef' for character in digest)):
        raise FileExistsError('existing audio transcript metadata is invalid')
    if audio_sha256 is not None and audio_sha256 != digest:
        raise FileExistsError('existing audio transcript is bound to different metadata or audio')
    try:
        segments = _normalize_segments(transcript['segments'], duration)
    except (TypeError, ValueError) as exc:
        raise FileExistsError('existing audio transcript segments are invalid') from exc
    if segments != transcript['segments'] or text != _render_text(segments):
        raise FileExistsError('existing audio transcript outputs do not match their stored segments')
    return {'status': 'unchanged', 'transcript': transcript, 'text': text}


def _configure_cuda_dll_paths():
    if os.name != 'nt':
        return
    nvidia_root = Path(sys.prefix) / 'Lib' / 'site-packages' / 'nvidia'
    directories = sorted(path for path in nvidia_root.glob('*/bin') if path.is_dir()) if nvidia_root.is_dir() else []
    existing = os.environ.get('PATH', '').split(os.pathsep)
    normalized = {os.path.normcase(os.path.abspath(item)) for item in existing if item}
    prepend = []
    for directory in directories:
        value = str(directory.resolve())
        key = os.path.normcase(value)
        if key in normalized:
            continue
        try:
            _DLL_DIRECTORY_HANDLES.append(os.add_dll_directory(value))
        except OSError:
            continue
        normalized.add(key)
        prepend.append(value)
    if prepend:
        os.environ['PATH'] = os.pathsep.join([*prepend, os.environ.get('PATH', '')])


def _transcribe_wav(audio_path, model_name, batch_size, duration, video_id):
    _configure_cuda_dll_paths()
    try:
        import faster_whisper
        from faster_whisper import BatchedInferencePipeline, WhisperModel
    except ImportError as exc:
        raise RuntimeError('install faster-whisper in the isolated media venv') from exc
    model = WhisperModel(model_name, device='cuda', compute_type='float16', num_workers=1)
    pipeline = BatchedInferencePipeline(model=model)
    raw_segments, _info = pipeline.transcribe(
        str(audio_path), batch_size=batch_size, language='ru', vad_filter=True,
        condition_on_previous_text=False,
    )
    result = []
    next_progress = 300
    for segment in raw_segments:
        end = _segment_value(segment, 'end')
        if isinstance(end, (int, float)) and not isinstance(end, bool) and math.isfinite(end) and end >= next_progress:
            print(json.dumps({'stage': 'transcribing', 'video_id': video_id,
                              'processed_seconds': round(min(float(end), duration), 1)}), flush=True)
            next_progress = (int(end) // 300 + 1) * 300
        result.append(segment)
    return result


def _safe_https_url(value):
    try:
        parsed = urlsplit(value)
        return (parsed.scheme == 'https' and bool(parsed.hostname)
                and parsed.username is None and parsed.password is None
                and parsed.port in (None, 443))
    except (TypeError, ValueError):
        return False


def _range_request(url, start, end):
    request = Request(url, headers={
        'Range': f'bytes={start}-{end}',
        'Accept-Encoding': 'identity',
        'User-Agent': 'Mozilla/5.0',
    })
    last_error = None
    for attempt in range(2):
        try:
            with urlopen(request, timeout=RANGE_TIMEOUT_SECONDS) as response:
                status = response.getcode()
                final_url = response.geturl()
                content_range = response.headers.get('Content-Range', '')
                payload = response.read(end - start + 2)
            if status != 206 or not _safe_https_url(final_url):
                raise ValueError('range response is not a safe partial response')
            match = _CONTENT_RANGE.fullmatch(content_range)
            if not match or tuple(map(int, match.groups()[:2])) != (start, end):
                raise ValueError('range response has an unexpected Content-Range')
            if len(payload) != end - start + 1:
                raise ValueError('range response has an unexpected byte count')
            return payload, int(match.group(3))
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
            last_error = exc
            if attempt:
                break
    raise RuntimeError('bounded audio range request failed') from last_error


def _atomic_json(path, value):
    temporary = path.with_name(f'.{path.name}.{uuid.uuid4().hex}.tmp')
    try:
        with temporary.open('x', encoding='utf-8') as stream:
            json.dump(value, stream, sort_keys=True, separators=(',', ':'))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _extract_audio_format(metadata, ydl_factory, helpers):
    options = helpers['_ydl_options'](skip_download=True, noplaylist=True, socket_timeout=RANGE_TIMEOUT_SECONDS)
    with ydl_factory(options) as ydl:
        info = ydl.extract_info(metadata['sourceURL'], download=False)
    if not isinstance(info, dict) or str(info.get('id')) != metadata['id']:
        raise ValueError('audio extraction did not match the prepared source video')
    candidates = info.get('formats') or info.get('requested_formats') or []
    if isinstance(candidates, dict):
        candidates = [candidates]
    valid = []
    for item in candidates:
        if not isinstance(item, dict):
            continue
        abr = item.get('abr')
        if (item.get('protocol') != 'https' or item.get('ext') != 'm4a'
                or isinstance(abr, bool) or not isinstance(abr, (int, float)) or abr > 132
                or item.get('vcodec') not in (None, 'none')
                or not _safe_https_url(item.get('url'))):
            continue
        valid.append(item)
    if not valid:
        raise ValueError('no direct HTTPS AAC track at or below 132 kbps was found')
    valid.sort(key=lambda item: (float(item['abr']), str(item.get('format_id', ''))))
    selected = valid[-1]
    return selected['url'], {
        'format_id': str(selected.get('format_id') or ''),
        'ext': 'm4a',
        'abr': float(selected['abr']),
    }


def _download_ranges(url, audio_dir, metadata, format_info):
    if not _safe_https_url(url):
        raise ValueError('selected audio URL is not HTTPS or contains credentials')
    probe, total = _range_request(url, 0, 0)
    if len(probe) != 1 or total < 1 or total > MAX_AUDIO_BYTES:
        raise ValueError('audio range size is outside the supported limit')
    source_hash = _metadata_sha256(metadata)
    format_hash = hashlib.sha256(json.dumps(format_info, sort_keys=True).encode()).hexdigest()[:16]
    task_dir = audio_dir / f'.range-{format_hash}-{source_hash[:16]}'
    task_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = task_dir / 'manifest.json'
    part_dir = task_dir / 'parts'
    part_dir.mkdir(exist_ok=True)
    chunks = [(start, min(start + RANGE_CHUNK_BYTES, total) - 1)
              for start in range(0, total, RANGE_CHUNK_BYTES)]
    manifest = {
        'source_id': metadata['id'], 'source_metadata_sha256': source_hash,
        'format': format_info, 'total_bytes': total,
        'chunks': [{'start': start, 'end': end, 'sha256': None} for start, end in chunks],
    }
    try:
        existing = json.loads(manifest_path.read_text(encoding='utf-8'))
        if (existing.get('source_id') == metadata['id']
                and existing.get('source_metadata_sha256') == source_hash
                and existing.get('format') == format_info
                and existing.get('total_bytes') == total
                and len(existing.get('chunks', [])) == len(chunks)):
            manifest = existing
    except (OSError, json.JSONDecodeError, AttributeError):
        pass
    _atomic_json(manifest_path, manifest)

    def fetch(index, start, end):
        part = part_dir / f'{index:06d}.part'
        record = manifest['chunks'][index]
        if (record.get('start') == start and record.get('end') == end
                and isinstance(record.get('sha256'), str) and part.is_file()
                and part.stat().st_size == end - start + 1
                and _sha256_file(part) == record['sha256']):
            return index, part, record['sha256']
        payload, response_total = _range_request(url, start, end)
        if response_total != total:
            raise ValueError('audio total size changed during ranged download')
        digest = hashlib.sha256(payload).hexdigest()
        temporary = part.with_suffix('.tmp')
        with temporary.open('wb') as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, part)
        return index, part, digest

    results = {}
    with ThreadPoolExecutor(max_workers=RANGE_WORKERS) as pool:
        futures = [pool.submit(fetch, index, start, end)
                   for index, (start, end) in enumerate(chunks)]
        for future in as_completed(futures):
            index, part, digest = future.result()
            results[index] = (part, digest)
            manifest['chunks'][index]['sha256'] = digest
            _atomic_json(manifest_path, manifest)

    audio_path = audio_dir / f"{metadata['id']}.{format_hash}-{source_hash[:16]}.range.m4a"
    expected_hash = hashlib.sha256()
    temporary_audio = audio_dir / f'.{metadata["id"]}.{uuid.uuid4().hex}.m4a.tmp'
    try:
        with temporary_audio.open('xb') as output:
            for index, (start, end) in enumerate(chunks):
                part, digest = results[index]
                if part.stat().st_size != end - start + 1 or _sha256_file(part) != digest:
                    raise ValueError('verified range part changed before assembly')
                with part.open('rb') as stream:
                    for block in iter(lambda: stream.read(1024 * 1024), b''):
                        output.write(block)
                        expected_hash.update(block)
            output.flush()
            os.fsync(output.fileno())
        if temporary_audio.stat().st_size != total:
            raise ValueError('assembled audio has an unexpected byte count')
        if audio_path.exists():
            if audio_path.stat().st_size != total or _sha256_file(audio_path) != expected_hash.hexdigest():
                raise FileExistsError('a different ranged audio output already exists; refusing to overwrite it')
        else:
            os.rename(temporary_audio, audio_path)
    finally:
        temporary_audio.unlink(missing_ok=True)
    manifest['assembled_sha256'] = expected_hash.hexdigest()
    _atomic_json(manifest_path, manifest)
    return audio_path, [manifest_path, *part_dir.glob('*.part'), audio_path]


def _decode_audio(audio_path, wav_path, duration):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        raise RuntimeError('ffmpeg is required to decode the downloaded audio')
    temporary = wav_path.with_name(f'.{wav_path.name}.{uuid.uuid4().hex}.tmp.wav')
    try:
        subprocess.run([
            ffmpeg, '-nostdin', '-v', 'error', '-y', '-i', str(audio_path), '-vn',
            '-ac', '1', '-ar', '16000', '-c:a', 'pcm_s16le', str(temporary),
        ], check=True, timeout=max(120, min(1200, float(duration) * 4)))
        _validate_wav(temporary, duration)
        if wav_path.exists():
            raise FileExistsError('audio WAV already exists; refusing to overwrite it')
        os.rename(temporary, wav_path)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError('audio decode exceeded its time limit') from exc
    finally:
        temporary.unlink(missing_ok=True)


def _download_audio(metadata, video_dir, ydl_factory=None):
    helpers = _load_prepare_helpers()
    helpers['_network_tls_setup']()
    if ydl_factory is None:
        try:
            import yt_dlp
        except ImportError as exc:
            raise RuntimeError('install yt-dlp in the isolated media venv') from exc
        ydl_factory = yt_dlp.YoutubeDL
    audio_dir = (video_dir / 'audio-work').resolve()
    audio_dir.mkdir(parents=True, exist_ok=True)
    wav_path = audio_dir / f"{metadata['id']}.wav"
    if wav_path.exists():
        _validate_wav(wav_path, metadata['duration'])
        return wav_path, False, []
    try:
        url, format_info = _extract_audio_format(metadata, ydl_factory, helpers)
        audio_path, cleanup_paths = _download_ranges(url, audio_dir, metadata, format_info)
        _decode_audio(audio_path, wav_path, metadata['duration'])
        return wav_path, True, cleanup_paths
    except Exception:
        # Direct ranged transfer is an optimization. Any unsupported or invalid
        # response falls back to yt-dlp's normal bounded downloader.
        options = helpers['_ydl_options'](
            format='bestaudio[protocol=https][ext=m4a][abr<=132]/bestaudio[protocol=https]/bestaudio/best',
            outtmpl=str(audio_dir / f"{metadata['id']}.%(ext)s"),
            skip_download=False, noplaylist=True, socket_timeout=RANGE_TIMEOUT_SECONDS,
            http_chunk_size=4 * 1024 * 1024,
            retries=2, extractor_retries=2, fragment_retries=2, file_access_retries=1,
            postprocessors=[{'key': 'FFmpegExtractAudio', 'preferredcodec': 'wav', 'preferredquality': '0'}],
            postprocessor_args={'ffmpeg': ['-ar', '16000', '-ac', '1']}, keepvideo=False,
        )
        try:
            with ydl_factory(options) as ydl:
                ydl.download([metadata['sourceURL']])
        except Exception:
            raise RuntimeError('audio download failed; source URLs are hidden') from None
        if not wav_path.is_file():
            raise RuntimeError('yt-dlp/FFmpeg did not produce the expected audio-only WAV')
        _validate_wav(wav_path, metadata['duration'])
        return wav_path, True, [wav_path]


def _atomic_write_outputs(video_dir, transcript, text):
    payloads = {
        video_dir / 'transcript.audio.json': (json.dumps(transcript, ensure_ascii=False, indent=2) + '\n').encode('utf-8'),
        video_dir / 'transcript.audio.txt': text.encode('utf-8'),
    }
    temporary_paths = []
    installed_paths = []
    try:
        for final_path, content in payloads.items():
            temporary = video_dir / f'.{final_path.name}.{uuid.uuid4().hex}.tmp'
            with temporary.open('xb') as target:
                target.write(content)
                target.flush()
                os.fsync(target.fileno())
            temporary_paths.append(temporary)
        for temporary, final_path in zip(temporary_paths, payloads):
            if os.name == 'nt':
                # Windows rename is atomic and refuses to replace an existing target.
                os.rename(temporary, final_path)
            else:
                os.link(temporary, final_path)
            installed_paths.append(final_path)
        return list(payloads)
    except Exception:
        for path in installed_paths:
            try:
                path.unlink()
            except OSError:
                pass
        raise
    finally:
        for path in temporary_paths:
            try:
                path.unlink()
            except OSError:
                pass


def _cleanup_downloaded_audio(audio_path, video_dir):
    resolved_video_dir = video_dir.resolve()
    resolved_audio_dir = (resolved_video_dir / 'audio-work').resolve()
    resolved_audio = audio_path.resolve()
    if resolved_audio_dir == resolved_video_dir:
        raise ValueError('downloaded audio cleanup directory is not a child of the video directory')
    try:
        resolved_audio_dir.relative_to(resolved_video_dir)
    except ValueError as exc:
        raise ValueError('downloaded audio cleanup directory escapes the video directory') from exc
    if resolved_audio.parent != resolved_audio_dir or resolved_audio.suffix.lower() != '.wav':
        raise ValueError('downloaded audio cleanup target is outside this video audio-work directory')
    resolved_audio.unlink(missing_ok=True)


def _cleanup_download_artifacts(paths, video_dir):
    resolved_video_dir = video_dir.resolve()
    resolved_audio_dir = (resolved_video_dir / 'audio-work').resolve()
    if resolved_audio_dir.parent != resolved_video_dir:
        raise ValueError('downloaded audio cleanup directory escapes the video directory')
    task_dirs = set()
    for path in paths:
        resolved = Path(path).resolve()
        try:
            resolved.relative_to(resolved_audio_dir)
        except ValueError as exc:
            raise ValueError('downloaded audio cleanup target is outside this video audio-work directory') from exc
        if resolved.is_dir():
            raise ValueError('refusing to recursively remove downloaded audio directories')
        if resolved.name == 'manifest.json' and resolved.parent.name.startswith('.range-'):
            task_dirs.add(resolved.parent)
        if resolved.suffix.lower() in ('.part', '.m4a', '.wav') or resolved.name == 'manifest.json':
            resolved.unlink(missing_ok=True)
    for task_dir in task_dirs:
        try:
            (task_dir / 'parts').rmdir()
            task_dir.rmdir()
        except OSError:
            pass


def transcribe_video(video_dir, *, audio_file=None, model_name=DEFAULT_MODEL,
                     batch_size=DEFAULT_BATCH_SIZE, cleanup_downloaded_audio=False,
                     ydl_factory=None, transcriber=None):
    if isinstance(batch_size, bool) or not isinstance(batch_size, int) or batch_size < 1:
        raise ValueError('batch size must be positive')
    if not isinstance(model_name, str) or not model_name.strip():
        raise ValueError('model name must be non-empty')
    video_dir = Path(video_dir).resolve()
    metadata = _load_source_metadata(video_dir)
    tool_version = _tool_version()
    requested_audio = None
    requested_sha = None
    if audio_file is not None:
        requested_audio = Path(audio_file).expanduser().resolve()
        if not requested_audio.is_file():
            raise FileNotFoundError('the supplied --audio-file does not exist')
        _validate_wav(requested_audio, metadata['duration'])
        requested_sha = _sha256_file(requested_audio)
    else:
        cached_audio = (video_dir / 'audio-work' / f"{metadata['id']}.wav").resolve()
        if cached_audio.exists():
            _validate_wav(cached_audio, metadata['duration'])
            requested_audio = cached_audio
            requested_sha = _sha256_file(cached_audio)
    existing = _existing_outputs(video_dir, metadata, model_name, batch_size, tool_version, requested_sha)
    if existing is not None:
        return existing

    downloaded = False
    if requested_audio is None:
        requested_audio, downloaded, cleanup_paths = _download_audio(metadata, video_dir, ydl_factory)
    audio_duration = _validate_wav(requested_audio, metadata['duration'])
    audio_sha256 = _sha256_file(requested_audio)
    existing = _existing_outputs(video_dir, metadata, model_name, batch_size, tool_version, audio_sha256)
    if existing is not None:
        return existing

    if transcriber is None:
        raw_segments = _transcribe_wav(requested_audio, model_name, batch_size, audio_duration, metadata['id'])
    else:
        raw_segments = transcriber(requested_audio, model_name, batch_size, audio_duration)
    segments = _normalize_segments(raw_segments, audio_duration)
    text = _render_text(segments)
    transcript = {
        'segments': segments,
        'source_video_id': metadata['id'],
        'source_url': metadata['sourceURL'],
        'source_metadata_sha256': _metadata_sha256(metadata),
        'model': model_name,
        'device': 'cuda',
        'compute_type': 'float16',
        'settings': _settings(batch_size),
        'audio_sha256': audio_sha256,
        'duration_seconds': audio_duration,
        'tool_version': tool_version,
    }
    _atomic_write_outputs(video_dir, transcript, text)
    result = _existing_outputs(video_dir, metadata, model_name, batch_size, tool_version, audio_sha256)
    if result is None:
        raise RuntimeError('audio transcript outputs were not committed')
    if cleanup_downloaded_audio and downloaded:
        _cleanup_download_artifacts(cleanup_paths, video_dir)
    return {'status': 'created', 'transcript': transcript, 'text': text}


def main(argv=None):
    args = _parser().parse_args(argv)
    if args.batch_size < 1:
        raise SystemExit('--batch-size must be positive')
    video_dir = args.video_dir.expanduser().resolve()
    result = transcribe_video(
        video_dir, audio_file=args.audio_file, model_name=args.model,
        batch_size=args.batch_size, cleanup_downloaded_audio=args.cleanup_downloaded_audio,
    )
    print(json.dumps({'status': result['status'], 'video_id': result['transcript']['source_video_id'],
                      'segments': len(result['transcript']['segments']),
                      'audio_sha256': result['transcript']['audio_sha256']}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (FileExistsError, FileNotFoundError, ValueError, RuntimeError) as error:
        raise SystemExit(str(error)) from None
