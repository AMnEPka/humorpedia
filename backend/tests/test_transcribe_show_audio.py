import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import threading
import time
import types
import wave

import pytest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / 'scripts' / 'transcribe-show-audio.py'
if not SCRIPT.is_file():
    pytest.skip('Audio transcription CLI tests run from the full checkout, outside the backend-only image', allow_module_level=True)

transcribe = types.ModuleType('transcribe_show_audio')
transcribe.__file__ = str(SCRIPT)
exec(compile(SCRIPT.read_text(encoding='utf-8'), str(SCRIPT), 'exec'), transcribe.__dict__)


@pytest.fixture
def source_dir(tmp_path):
    video_dir = tmp_path / 'prepared' / '-203677279_456242734'
    video_dir.mkdir(parents=True)
    metadata = {
        'id': '-203677279_456242734',
        'archiveKey': 'gromkiy-vopros',
        'sourceURL': 'https://vkvideo.ru/video-203677279_456242734',
        'duration': 12,
    }
    (video_dir / 'metadata.json').write_text(json.dumps(metadata), encoding='utf-8')
    return video_dir


@pytest.fixture(autouse=True)
def fixed_tool_version(monkeypatch):
    monkeypatch.setattr(transcribe, '_tool_version', lambda: '1.2.1-test')


def write_wav(path, seconds=12, rate=16000, channels=1):
    with wave.open(str(path), 'wb') as output:
        output.setnchannels(channels)
        output.setsampwidth(2)
        output.setframerate(rate)
        output.writeframes(b'\0\0' * rate * channels * seconds)
    return path


def test_source_metadata_is_bound_to_gromkiy_official_video(source_dir):
    metadata = transcribe._load_source_metadata(source_dir)
    assert metadata['id'] == '-203677279_456242734'
    assert metadata['sourceURL'] == 'https://vkvideo.ru/video-203677279_456242734'

    path = source_dir / 'metadata.json'
    invalid = json.loads(path.read_text(encoding='utf-8'))
    invalid['archiveKey'] = 'kontakty'
    path.write_text(json.dumps(invalid), encoding='utf-8')
    with pytest.raises(ValueError, match='only supports the official Gromkiy archive'):
        transcribe._load_source_metadata(source_dir)


@pytest.mark.parametrize('delta', [-2.01, 2.01])
def test_wav_duration_must_match_source_metadata(source_dir, tmp_path, delta):
    wav_path = write_wav(tmp_path / 'audio.wav', seconds=10)
    with pytest.raises(ValueError, match='duration differs from source metadata'):
        transcribe._validate_wav(wav_path, 10 + delta)


def test_segment_timing_is_clamped_only_for_small_tail_overrun():
    result = transcribe._normalize_segments([
        {'start': 1.0, 'end': 3.05, 'text': '  Первое  '},
        {'start': 11.0, 'end': 12.05, 'text': 'Последнее'},
    ], 12.0)
    assert result == [
        {'start': 1.0, 'end': 3.05, 'text': 'Первое'},
        {'start': 11.0, 'end': 12.0, 'text': 'Последнее'},
    ]
    with pytest.raises(ValueError, match='segment timing exceeds audio duration'):
        transcribe._normalize_segments([{'start': 11.0, 'end': 13.01, 'text': 'Слишком поздно'}], 12.0)


def test_audio_outputs_are_written_once_and_identical_retry_is_unchanged(source_dir, tmp_path):
    audio = write_wav(tmp_path / 'existing.wav')
    calls = []

    def fake_transcribe(path, model_name, batch_size, duration):
        calls.append((path, model_name, batch_size, duration))
        return [{'start': 1.0, 'end': 2.0, 'text': 'Игровой вопрос'}]

    first = transcribe.transcribe_video(source_dir, audio_file=audio, transcriber=fake_transcribe)
    digest = hashlib.sha256(audio.read_bytes()).hexdigest()
    assert first['status'] == 'created'
    assert first['transcript']['audio_sha256'] == digest
    assert first['transcript']['source_video_id'] == '-203677279_456242734'
    assert first['text'] == '[00:00:01.000–00:00:02.000] Игровой вопрос\n'
    assert calls[0][1:3] == ('large-v3-turbo', 8)

    json_path = source_dir / 'transcript.audio.json'
    text_path = source_dir / 'transcript.audio.txt'
    json_before, text_before = json_path.read_bytes(), text_path.read_bytes()
    again = transcribe.transcribe_video(source_dir, audio_file=audio, transcriber=fake_transcribe)
    assert again['status'] == 'unchanged'
    assert len(calls) == 1
    assert json_path.read_bytes() == json_before
    assert text_path.read_bytes() == text_before

    resumed = transcribe.transcribe_video(source_dir, transcriber=lambda *_args: pytest.fail('resume must not redownload or transcribe'))
    assert resumed['status'] == 'unchanged'
    with pytest.raises(FileExistsError, match='existing audio transcript settings do not match'):
        transcribe.transcribe_video(source_dir, audio_file=audio, model_name='different-model', transcriber=lambda *_args: None)


def test_resume_rejects_changed_source_metadata_without_redownloading(source_dir, tmp_path):
    audio = write_wav(tmp_path / 'existing.wav')
    transcribe.transcribe_video(
        source_dir, audio_file=audio,
        transcriber=lambda *_args: [{'start': 1.0, 'end': 2.0, 'text': 'Текст'}],
    )
    path = source_dir / 'metadata.json'
    metadata = json.loads(path.read_text(encoding='utf-8'))
    metadata['title'] = 'Обновлённое название'
    path.write_text(json.dumps(metadata), encoding='utf-8')

    with pytest.raises(FileExistsError, match='existing audio transcript settings do not match'):
        transcribe.transcribe_video(source_dir, transcriber=lambda *_args: pytest.fail('must not transcribe'))


def test_resume_checks_cached_wav_hash_when_audio_file_flag_is_omitted(source_dir, tmp_path):
    audio = write_wav(tmp_path / 'original.wav')
    transcribe.transcribe_video(
        source_dir, audio_file=audio,
        transcriber=lambda *_args: [{'start': 1.0, 'end': 2.0, 'text': 'Текст'}],
    )
    cached = source_dir / 'audio-work' / '-203677279_456242734.wav'
    cached.parent.mkdir()
    cached.write_bytes(audio.read_bytes())
    changed = bytearray(cached.read_bytes())
    changed[-2:] = b'\x01\x00'
    cached.write_bytes(changed)

    with pytest.raises(FileExistsError, match='existing audio transcript is bound to different metadata or audio'):
        transcribe.transcribe_video(source_dir, transcriber=lambda *_args: pytest.fail('must not transcribe'))


def test_existing_transcripts_and_mismatched_audio_outputs_are_never_overwritten(source_dir, tmp_path):
    audio = write_wav(tmp_path / 'existing.wav')
    (source_dir / 'transcript.json').write_text('{"segments": ["existing"]}', encoding='utf-8')
    (source_dir / 'transcript.txt').write_text('existing captions\n', encoding='utf-8')
    existing_audio_transcript = {
        'segments': [{'start': 1.0, 'end': 2.0, 'text': 'Старый аудиотекст'}],
        'source_video_id': '-203677279_456242734',
        'source_url': 'https://vkvideo.ru/video-203677279_456242734',
        'source_metadata_sha256': transcribe._metadata_sha256(transcribe._load_source_metadata(source_dir)),
        'model': 'large-v3-turbo', 'device': 'cuda', 'compute_type': 'float16',
        'settings': transcribe._settings(8), 'audio_sha256': '0' * 64,
        'duration_seconds': 12.0, 'tool_version': '1.2.1-test',
    }
    (source_dir / 'transcript.audio.json').write_text(json.dumps(existing_audio_transcript), encoding='utf-8')
    (source_dir / 'transcript.audio.txt').write_text('[00:00:01.000–00:00:02.000] Старый аудиотекст\n', encoding='utf-8')
    original = [(source_dir / name).read_bytes() for name in ('transcript.json', 'transcript.txt', 'transcript.audio.json', 'transcript.audio.txt')]

    with pytest.raises(FileExistsError, match='existing audio transcript is bound to different metadata or audio'):
        transcribe.transcribe_video(source_dir, audio_file=audio, transcriber=lambda *_args: pytest.fail('must not transcribe'))

    assert original == [(source_dir / name).read_bytes() for name in ('transcript.json', 'transcript.txt', 'transcript.audio.json', 'transcript.audio.txt')]


def test_incomplete_audio_output_pair_is_not_reported_as_complete(source_dir, tmp_path):
    audio = write_wav(tmp_path / 'existing.wav')
    (source_dir / 'transcript.audio.json').write_text('{}', encoding='utf-8')
    with pytest.raises(FileExistsError, match='incomplete audio transcript outputs'):
        transcribe.transcribe_video(source_dir, audio_file=audio, transcriber=lambda *_args: pytest.fail('must not transcribe'))


def test_cuda_batched_pipeline_uses_requested_model_and_settings(tmp_path, monkeypatch, capsys):
    audio_path = write_wav(tmp_path / 'audio.wav', seconds=300)
    calls = {}

    class FakeModel:
        def __init__(self, *args, **kwargs):
            calls['model'] = (args, kwargs)

    class FakePipeline:
        def __init__(self, model):
            calls['pipeline_model'] = model

        def transcribe(self, path, **kwargs):
            calls['transcribe'] = (path, kwargs)
            return [types.SimpleNamespace(start=299.0, end=300.05, text='Финальный фрагмент')], object()

    monkeypatch.setattr(transcribe, '_configure_cuda_dll_paths', lambda: None)
    monkeypatch.setitem(sys.modules, 'faster_whisper', types.SimpleNamespace(
        BatchedInferencePipeline=FakePipeline, WhisperModel=FakeModel,
    ))
    result = transcribe._transcribe_wav(audio_path, 'large-v3-turbo', 8, 300.0, '-203677279_456242734')

    assert calls['model'] == (('large-v3-turbo',), {'device': 'cuda', 'compute_type': 'float16', 'num_workers': 1})
    assert calls['transcribe'] == (str(audio_path), {
        'batch_size': 8, 'language': 'ru', 'vad_filter': True, 'condition_on_previous_text': False,
    })
    assert result[0].text == 'Финальный фрагмент'
    assert 'sourceURL' not in capsys.readouterr().out


def test_download_uses_bounded_quiet_ytdlp_and_never_logs_source_url(source_dir, monkeypatch, capsys):
    class FakeYDL:
        options = None

        def __init__(self, options):
            type(self).options = options

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def download(self, urls):
            assert urls == ['https://vkvideo.ru/video-203677279_456242734']
            template = Path(self.options['outtmpl'])
            write_wav(template.with_suffix('.wav'))

    wav_path, downloaded, cleanup_paths = transcribe._download_audio(
        transcribe._load_source_metadata(source_dir), source_dir, FakeYDL,
    )
    assert downloaded is True
    assert wav_path.parent == (source_dir / 'audio-work').resolve()
    assert FakeYDL.options['quiet'] is True
    assert FakeYDL.options['format'].startswith('bestaudio[protocol=https][ext=m4a][abr<=132]/')
    assert FakeYDL.options['socket_timeout'] == 20
    assert FakeYDL.options['http_chunk_size'] == 4 * 1024 * 1024
    assert FakeYDL.options['retries'] == 2
    assert FakeYDL.options['fragment_retries'] == 2
    assert FakeYDL.options['postprocessor_args'] == {'ffmpeg': ['-ar', '16000', '-ac', '1']}
    assert cleanup_paths == [wav_path]
    assert 'https://vkvideo.ru' not in capsys.readouterr().out


def test_cleanup_removes_only_audio_downloaded_by_this_run(source_dir, tmp_path, monkeypatch):
    downloaded_wav = source_dir / 'audio-work' / '-203677279_456242734.wav'

    def fake_download(*_args):
        downloaded_wav.parent.mkdir()
        write_wav(downloaded_wav)
        return downloaded_wav, True, [downloaded_wav]

    monkeypatch.setattr(transcribe, '_download_audio', fake_download)
    result = transcribe.transcribe_video(
        source_dir, cleanup_downloaded_audio=True,
        transcriber=lambda *_args: [{'start': 1.0, 'end': 2.0, 'text': 'Текст'}],
    )
    assert result['status'] == 'created'
    assert not downloaded_wav.exists()
    assert (source_dir / 'transcript.audio.json').is_file()
    assert (source_dir / 'transcript.audio.txt').is_file()

    other_video_dir = tmp_path / 'other-prepared' / '-203677279_456242734'
    other_video_dir.mkdir(parents=True)
    (other_video_dir / 'metadata.json').write_bytes((source_dir / 'metadata.json').read_bytes())
    supplied_audio = write_wav(tmp_path / 'supplied.wav')
    preserved = transcribe.transcribe_video(
        other_video_dir, audio_file=supplied_audio, cleanup_downloaded_audio=True,
        transcriber=lambda *_args: [{'start': 1.0, 'end': 2.0, 'text': 'Текст'}],
    )
    assert preserved['status'] == 'created'
    assert supplied_audio.is_file()


def test_cleanup_refuses_files_outside_resolved_video_audio_work(source_dir, tmp_path):
    outside = write_wav(tmp_path / 'outside.wav')
    with pytest.raises(ValueError, match='outside this video audio-work directory'):
        transcribe._cleanup_downloaded_audio(outside, source_dir)
    assert outside.is_file()


class FakeRangeResponse:
    def __init__(self, status, url, start, end, total, payload, content_range=None):
        self.status = status
        self.url = url
        self.payload = payload
        self.headers = {'Content-Range': content_range or f'bytes {start}-{end}/{total}'}

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def getcode(self):
        return self.status

    def geturl(self):
        return self.url

    def read(self, _limit=-1):
        return self.payload


def test_range_request_retries_once_and_requires_exact_partial_response(monkeypatch):
    calls = []

    def fake_urlopen(request, timeout):
        assert timeout == 20
        assert request.get_header('Accept-encoding') == 'identity'
        calls.append(request.get_header('Range'))
        if len(calls) == 1:
            return FakeRangeResponse(200, request.full_url, 0, 1, 2, b'ab')
        return FakeRangeResponse(206, request.full_url, 0, 1, 2, b'ab')

    monkeypatch.setattr(transcribe, 'urlopen', fake_urlopen)
    payload, total = transcribe._range_request('https://cdn.example/audio', 0, 1)
    assert (payload, total) == (b'ab', 2)
    assert calls == ['bytes=0-1', 'bytes=0-1']


@pytest.mark.parametrize('response', [
    FakeRangeResponse(206, 'https://cdn.example/audio', 0, 2, 3, b'abc', 'bytes 1-3/3'),
    FakeRangeResponse(206, 'https://cdn.example/audio', 0, 2, 3, b'ab'),
    FakeRangeResponse(200, 'https://cdn.example/audio', 0, 2, 3, b'abc'),
])
def test_range_request_rejects_wrong_status_content_range_and_short_data(monkeypatch, response):
    monkeypatch.setattr(transcribe, 'urlopen', lambda *_args, **_kwargs: response)
    with pytest.raises(RuntimeError, match='bounded audio range request failed'):
        transcribe._range_request('https://cdn.example/audio', 0, 2)


def test_range_download_is_bounded_resumable_and_source_format_bound(source_dir, monkeypatch):
    total = transcribe.RANGE_CHUNK_BYTES * 5 + 17
    data = b'x' * total
    active = 0
    maximum_active = 0
    lock = threading.Lock()
    calls = []

    def fake_urlopen(request, timeout):
        nonlocal active, maximum_active
        assert timeout == 20
        start, end = map(int, request.get_header('Range').removeprefix('bytes=').split('-'))
        calls.append((start, end))
        with lock:
            active += 1
            maximum_active = max(maximum_active, active)
        time.sleep(.01)
        payload = data[start:end + 1]
        with lock:
            active -= 1
        return FakeRangeResponse(206, request.full_url, start, end, total, payload)

    monkeypatch.setattr(transcribe, 'urlopen', fake_urlopen)
    metadata = transcribe._load_source_metadata(source_dir)
    format_info = {'format_id': 'audio-128', 'ext': 'm4a', 'abr': 128.0}
    url = 'https://cdn.example/audio?token=secret'
    audio, owned = transcribe._download_ranges(url, source_dir / 'audio-work', metadata, format_info)
    assert audio.read_bytes() == data
    assert maximum_active <= 4
    assert maximum_active > 1
    assert all('secret' not in path.read_text(encoding='utf-8') for path in owned if path.name == 'manifest.json')
    first_chunk_calls = len(calls)

    # A matching manifest and verified chunks resume without redownloading chunks.
    resumed, _owned = transcribe._download_ranges(url, source_dir / 'audio-work', metadata, format_info)
    assert resumed.read_bytes() == data
    assert len(calls) == first_chunk_calls + 1  # only the fresh size probe

    # Different format identity creates a distinct resume namespace.
    changed_format = {'format_id': 'audio-96', 'ext': 'm4a', 'abr': 96.0}
    other_audio, _ = transcribe._download_ranges(url, source_dir / 'audio-work', metadata, changed_format)
    assert other_audio.read_bytes() == data
    assert other_audio != audio
    assert owned[-1] == audio


def test_extract_audio_format_binds_video_id_and_rejects_credentialed_urls(source_dir):
    metadata = transcribe._load_source_metadata(source_dir)
    helpers = {'_ydl_options': lambda **kwargs: kwargs}

    class FakeYDL:
        def __init__(self, options):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            pass

        def extract_info(self, _url, download):
            assert download is False
            return {'id': metadata['id'], 'formats': [
                {'format_id': 'low', 'protocol': 'https', 'ext': 'm4a', 'abr': 33,
                 'vcodec': 'none', 'url': 'https://cdn.example/low-quality'},
                {'format_id': 'bad', 'protocol': 'https', 'ext': 'm4a', 'abr': 128,
                 'vcodec': 'none', 'url': 'https://user:pass@cdn.example/audio'},
                {'format_id': 'good', 'protocol': 'https', 'ext': 'm4a', 'abr': 128,
                 'vcodec': 'none', 'url': 'https://cdn.example/audio'},
            ]}

    url, fmt = transcribe._extract_audio_format(metadata, FakeYDL, helpers)
    assert url == 'https://cdn.example/audio'
    assert fmt == {'format_id': 'good', 'ext': 'm4a', 'abr': 128.0}

    class WrongSourceYDL(FakeYDL):
        def extract_info(self, *_args, **_kwargs):
            return {'id': 'other-video', 'formats': []}

    with pytest.raises(ValueError, match='did not match the prepared source'):
        transcribe._extract_audio_format(metadata, WrongSourceYDL, helpers)


def test_cli_rejects_invalid_batch_size():
    with pytest.raises(SystemExit):
        transcribe._parser().parse_args(['--video-dir', '.', '--batch-size', '0'])


def test_cli_exposes_explicit_cleanup_option():
    args = transcribe._parser().parse_args(['--video-dir', '.', '--cleanup-downloaded-audio'])
    assert args.cleanup_downloaded_audio is True
