import json
from pathlib import Path
import sys
import types
import wave

import pytest


ROOT = Path(__file__).resolve().parents[2]
if not (ROOT / "scripts" / "prepare-show-video.py").is_file():
    pytest.skip("Media CLI tests run from the full checkout, outside the backend-only image", allow_module_level=True)
prepare = types.ModuleType("prepare_show_video")
prepare.__file__ = str(ROOT / "scripts" / "prepare-show-video.py")
exec(compile(Path(prepare.__file__).read_text(encoding="utf-8"), prepare.__file__, "exec"), prepare.__dict__)


class FakeYDL:
    instances = []
    playlist_entries = []
    video_info = {"title": "test", "duration": 90, "upload_date": "20261025"}
    download_hook = None

    def __init__(self, options):
        self.options = dict(options)
        self.calls = []
        type(self).instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def extract_info(self, url, download=False):
        self.calls.append((url, download))
        if "playlist/" in url:
            assert self.options.get("extract_flat") == "in_playlist"
            return {"entries": self.playlist_entries}
        return self.video_info

    def download(self, urls):
        if type(self).download_hook:
            type(self).download_hook(self, urls)


@pytest.fixture(autouse=True)
def reset_fake_ydl():
    FakeYDL.instances = []
    FakeYDL.playlist_entries = []
    FakeYDL.video_info = {"title": "test", "duration": 90, "upload_date": "20261025"}
    FakeYDL.download_hook = None


def test_show_titles_change_without_changing_pinned_source_ids():
    assert prepare.ARCHIVE_SOURCES["gromkiy-vopros"]["playlist_title"] == "Громкий вопрос"
    assert prepare.ARCHIVE_SOURCES["gromkiy-vopros"]["owner_id"] == -203677279
    assert prepare.ARCHIVE_SOURCES["gromkiy-vopros"]["playlist_id"] == 4
    assert prepare.ARCHIVE_SOURCES["gromkiy-vopros"]["sample_video_id"] == "-203677279_456242734"
    assert prepare.ARCHIVE_SOURCES["kontakty"]["playlist_title"] == "Контакты в телефоне"
    assert prepare.ARCHIVE_SOURCES["kontakty"]["owner_id"] == -213802301
    assert prepare.ARCHIVE_SOURCES["kontakty"]["playlist_id"] == 1
    assert prepare.ARCHIVE_SOURCES["kontakty"]["sample_video_id"] == "-213802301_456241388"


def test_reconstruction_stays_separate_and_requires_source_bound_visuals(tmp_path):
    import hashlib
    transcript = tmp_path / 'transcript.txt'
    transcript.write_text('[00:10] Подсказка участника', encoding='utf-8')
    transcript_json = tmp_path / 'transcript.json'
    transcript_json.write_text('{}', encoding='utf-8')
    metadata = {'id': '-203677279_456242734', 'sourceURL': 'https://vkvideo.ru/video-203677279_456242734'}
    visual = {'source_video_id': metadata['id'], 'source_url': metadata['sourceURL'],
              'transcript_hash': hashlib.sha256(transcript_json.read_bytes()).hexdigest(),
              'frames': [{'seconds': 10, 'ocr_text': 'аттракционы'}]}
    (tmp_path / 'visual-evidence.json').write_text(json.dumps(visual), encoding='utf-8')
    prompt = prepare._prompt_text('gromkiy-vopros', metadata, transcript)
    assert 'reconstruction' in prompt and 'text=null' in prompt and 'аттракционы' in prompt
    visual['source_video_id'] = '-203677279_111'
    (tmp_path / 'visual-evidence.json').write_text(json.dumps(visual), encoding='utf-8')
    with pytest.raises(ValueError, match='visual evidence'):
        prepare._prompt_text('gromkiy-vopros', metadata, transcript)


def test_cli_accepts_marked_reconstruction_but_not_empty_or_fake_confirmation(tmp_path):
    metadata = {'id': '-203677279_456242734', 'sourceURL': 'https://vkvideo.ru/video-203677279_456242734'}
    question = {'id': 'q1', 'round': 'main', 'text': None, 'answer': None, 'start_seconds': 10,
                'end_seconds': 20, 'evidence': 'Там аттракционы',
                'reconstruction': {'text': 'Как называется парк?', 'reason': 'Реплика, исходная карточка не показана'}}
    data = {'archive_key': 'gromkiy-vopros', 'episodes': [{
        'source_url': metadata['sourceURL'], 'source_video_id': metadata['id'], 'questions': [question]}]}
    path = tmp_path / 'draft.json'
    path.write_text(json.dumps(data), encoding='utf-8')
    assert prepare._validate_draft(path, 'gromkiy-vopros', metadata)
    question['reconstruction']['confirmed'] = True
    path.write_text(json.dumps(data), encoding='utf-8')
    with pytest.raises(ValueError, match='invalid question'):
        prepare._validate_draft(path, 'gromkiy-vopros', metadata)


def test_visual_extraction_runs_separate_semantic_review_and_preserves_candidate(tmp_path, monkeypatch):
    import hashlib
    metadata = {'id': '-203677279_456242734', 'sourceURL': 'https://vkvideo.ru/video-203677279_456242734'}
    (tmp_path / 'transcript.txt').write_text('[00:10] Подсказка. Позже читают вопрос.', encoding='utf-8')
    (tmp_path / 'transcript.json').write_text('{}', encoding='utf-8')
    (tmp_path / 'visual-evidence.json').write_text(json.dumps({
        'source_video_id': metadata['id'], 'source_url': metadata['sourceURL'],
        'transcript_hash': hashlib.sha256(b'{}').hexdigest(), 'frames': []}), encoding='utf-8')
    question = {'id': 'q1', 'round': 'main', 'text': 'Подсказка', 'answer': None,
                'evidence': 'Подсказка', 'start_seconds': 10, 'end_seconds': 20}
    episode = {'source_url': metadata['sourceURL'], 'source_video_id': metadata['id'], 'questions': [question]}
    calls = []
    def fake_run(command, **kwargs):
        calls.append(kwargs['input'])
        if len(calls) == 2:
            assert 'model_reasoning_effort="medium"' in command
        current = {**episode, 'questions': [question if len(calls) == 1 else {
            **question, 'text': None, 'reconstruction': {'text': 'Восстановленное задание', 'reason': 'Есть только подсказка'}}]}
        Path(command[command.index('--output-last-message') + 1]).write_text(
            json.dumps({'archive_key': 'gromkiy-vopros', 'episodes': [current]}), encoding='utf-8')
        return types.SimpleNamespace(returncode=0)
    monkeypatch.setattr(prepare, '_codex_command', lambda: ['codex'])
    monkeypatch.setattr(prepare.subprocess, 'run', fake_run)
    prepare._make_codex_draft('gromkiy-vopros', metadata, tmp_path, 'gpt-6-luna')
    assert len(calls) == 2 and 'семантическая проверка' in calls[1]
    assert json.loads((tmp_path / 'draft.candidate.json').read_text(encoding='utf-8'))['episodes'][0]['questions'][0]['text'] == 'Подсказка'
    assert json.loads((tmp_path / 'draft.json').read_text(encoding='utf-8'))['episodes'][0]['questions'][0]['text'] is None
    assert not (tmp_path / 'draft.review.generated.json').exists()


def test_playlist_enumeration_constructs_flat_ytdlp_before_fetch():
    FakeYDL.playlist_entries = [{"id": "-203677279_456242734"}]
    urls = prepare._enumerate_video_urls(
        FakeYDL,
        "gromkiy-vopros",
        None,
        "https://vkvideo.ru/playlist/-203677279_4",
        1,
    )
    assert urls == ["https://vkvideo.ru/video-203677279_456242734"]
    assert len(FakeYDL.instances) == 1
    assert FakeYDL.instances[0].options["extract_flat"] == "in_playlist"
    assert FakeYDL.instances[0].options["skip_download"] is True
    assert FakeYDL.instances[0].calls == [("https://vkvideo.ru/playlist/-203677279_4", False)]


def test_metadata_and_caption_options_are_final_at_ytdlp_construction(tmp_path):
    args = types.SimpleNamespace(
        archive_key="gromkiy-vopros",
        output=tmp_path,
        transcribe=False,
        extract_with_codex=False,
    )
    prepare._prepare_one(FakeYDL, args, "https://vkvideo.ru/video-203677279_456242734")
    assert len(FakeYDL.instances) == 1
    options = FakeYDL.instances[0].options
    assert options["skip_download"] is True
    assert options["writesubtitles"] is True
    assert options["writeautomaticsub"] is True
    assert options["outtmpl"] == str(tmp_path / "-203677279_456242734" / "%(id)s.%(ext)s")
    assert FakeYDL.instances[0].calls == [("https://vkvideo.ru/video-203677279_456242734", True)]


def test_ffmpeg_postprocessor_is_registered_before_audio_download(tmp_path, monkeypatch):
    class FakeSegment:
        start = 1.0
        end = 2.0
        text = "Вопрос"

    class FakeWhisperModel:
        def __init__(self, *args, **kwargs):
            pass

        def transcribe(self, *_args, **_kwargs):
            return [FakeSegment()], types.SimpleNamespace()

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=FakeWhisperModel))

    def download(fake_ydl, urls):
        assert urls == ["https://vkvideo.ru/video-203677279_456242734"]
        assert fake_ydl.options["format"] == "bestaudio/best"
        assert fake_ydl.options["skip_download"] is False
        assert fake_ydl.options["postprocessors"] == [
            {"key": "FFmpegExtractAudio", "preferredcodec": "wav", "preferredquality": "0"}
        ]
        assert fake_ydl.options["postprocessor_args"] == {"ffmpeg": ["-ar", "16000", "-ac", "1"]}
        wav_path = Path(fake_ydl.options["outtmpl"].replace("%(id)s.%(ext)s", "audio.wav"))
        with wave.open(str(wav_path), "wb") as wav_file:
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(16000)
            wav_file.writeframes(b"\x00\x00" * 160)

    FakeYDL.download_hook = download
    segments = prepare._transcribe_audio(
        FakeYDL,
        "https://vkvideo.ru/video-203677279_456242734",
        tmp_path,
        "small",
        8,
    )
    assert len(FakeYDL.instances) == 1
    assert "postprocessors" in FakeYDL.instances[0].options
    assert segments == [{"start": 1.0, "end": 2.0, "text": "Вопрос"}]


def test_existing_valid_wav_resumes_without_a_second_download(tmp_path, monkeypatch):
    class FakeSegment:
        start = 2.0
        end = 3.0
        text = "Продолжение"

    class FakeWhisperModel:
        def __init__(self, *args, **kwargs):
            pass

        def transcribe(self, path, **_kwargs):
            assert Path(path).name == "saved.wav"
            return [FakeSegment()], types.SimpleNamespace()

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=FakeWhisperModel))
    audio_dir = tmp_path / "audio-work"
    audio_dir.mkdir()
    with wave.open(str(audio_dir / "saved.wav"), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(16000)
        wav_file.writeframes(b"\x00\x00" * 160)

    def must_not_download(_ydl, _urls):
        raise AssertionError("existing WAV should have resumed without yt-dlp download")

    FakeYDL.download_hook = must_not_download
    segments = prepare._transcribe_audio(
        FakeYDL,
        "https://vkvideo.ru/video-203677279_456242734",
        tmp_path,
        "small",
        8,
    )
    assert FakeYDL.instances == []
    assert segments == [{"start": 2.0, "end": 3.0, "text": "Продолжение"}]


def test_draft_requires_exactly_one_episode_and_keeps_source_binding(tmp_path):
    metadata = {
        "sourceURL": "https://vkvideo.ru/video-203677279_456242734",
        "id": "-203677279_456242734",
    }
    question = {
        "id": "q1", "round": "main", "order": 1, "text": "Вопрос?",
        "answer": None, "start_seconds": 1, "end_seconds": 2, "evidence": "Вопрос?",
    }
    episode = {
        "episode_number": None, "guest": "", "guest_url": None,
        "source_url": metadata["sourceURL"], "source_video_id": metadata["id"],
        "air_date": None, "questions": [question], "warnings": [],
    }
    path = tmp_path / "draft.json"
    for episodes in ([], [episode, episode]):
        path.write_text(json.dumps({"archive_key": "gromkiy-vopros", "episodes": episodes}), encoding="utf-8")
        with pytest.raises(ValueError, match="exactly one episode"):
            prepare._validate_draft(path, "gromkiy-vopros", metadata)

    path.write_text(json.dumps({"archive_key": "gromkiy-vopros", "episodes": [episode]}), encoding="utf-8")
    assert prepare._validate_draft(path, "gromkiy-vopros", metadata)["episodes"] == [episode]
    episode["source_video_id"] = "-203677279_999"
    path.write_text(json.dumps({"archive_key": "gromkiy-vopros", "episodes": [episode]}), encoding="utf-8")
    with pytest.raises(ValueError, match="source binding"):
        prepare._validate_draft(path, "gromkiy-vopros", metadata)


@pytest.mark.parametrize(
    "changes",
    [
        {"evidence": None},
        {"evidence": "   "},
        {"start_seconds": None},
        {"end_seconds": None},
        {"start_seconds": -0.1},
        {"end_seconds": 0.5},
        {"start_seconds": float("nan")},
        {"end_seconds": float("inf")},
        {"end_seconds": 86400.1},
    ],
)
def test_draft_rejects_questions_without_valid_evidence_timestamps(tmp_path, changes):
    metadata = {
        "sourceURL": "https://vkvideo.ru/video-203677279_456242734",
        "id": "-203677279_456242734",
    }
    question = {
        "id": "q1", "round": "main", "order": 1, "text": "Вопрос?",
        "answer": None, "start_seconds": 1, "end_seconds": 2, "evidence": "Вопрос?",
    }
    question.update(changes)
    episode = {
        "episode_number": None, "guest": "", "guest_url": None,
        "source_url": metadata["sourceURL"], "source_video_id": metadata["id"],
        "air_date": None, "questions": [question], "warnings": [],
    }
    path = tmp_path / "incomplete.json"
    path.write_text(json.dumps({"archive_key": "gromkiy-vopros", "episodes": [episode]}), encoding="utf-8")
    with pytest.raises(ValueError, match="evidence and timestamps"):
        prepare._validate_draft(path, "gromkiy-vopros", metadata)


def test_draft_rejects_duplicate_question_ids_and_allows_incomplete_output_for_review(tmp_path, monkeypatch):
    metadata = {
        "sourceURL": "https://vkvideo.ru/video-203677279_456242734",
        "id": "-203677279_456242734",
        "archiveKey": "gromkiy-vopros",
    }
    question = {
        "id": "q1", "round": "main", "order": 1, "text": "Вопрос?",
        "answer": None, "start_seconds": 1, "end_seconds": 2, "evidence": "Вопрос?",
    }
    episode = {
        "episode_number": None, "guest": "", "guest_url": None,
        "source_url": metadata["sourceURL"], "source_video_id": metadata["id"],
        "air_date": None, "questions": [question, {**question, "order": 2}], "warnings": [],
    }
    generated = tmp_path / "draft.json"
    generated.write_text(json.dumps({"archive_key": "gromkiy-vopros", "episodes": [episode]}), encoding="utf-8")
    with pytest.raises(ValueError, match="unique question IDs"):
        prepare._validate_draft(generated, "gromkiy-vopros", metadata)

    incomplete = {"archive_key": "gromkiy-vopros", "episodes": [{**episode, "questions": [], "warnings": ["unclear audio"]}]}
    monkeypatch.setattr(prepare, "_codex_command", lambda: ["codex"])
    incomplete_dir = tmp_path / "incomplete-output"
    incomplete_dir.mkdir()

    def fake_codex_run(command, **_kwargs):
        output_path = Path(command[command.index("--output-last-message") + 1])
        output_path.write_text(json.dumps(incomplete), encoding="utf-8")
        return types.SimpleNamespace(returncode=0)

    monkeypatch.setattr(prepare.subprocess, "run", fake_codex_run)
    transcript = incomplete_dir / "transcript.txt"
    transcript.write_text("[00:00:01.000–00:00:02.000] Вопрос?\n", encoding="utf-8")
    with pytest.raises(ValueError, match="at least one question"):
        prepare._make_codex_draft("gromkiy-vopros", metadata, incomplete_dir)
    assert (incomplete_dir / "draft.generated.json").exists()
    assert not (incomplete_dir / "draft.json").exists()


def test_draft_schema_requires_evidence_and_numeric_timestamps():
    schema_path = ROOT / "scripts" / "schemas" / "show-episode-draft.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    episode_schema = schema["properties"]["episodes"]
    assert episode_schema["minItems"] == episode_schema["maxItems"] == 1
    question_schema = episode_schema["items"]["properties"]["questions"]
    assert question_schema["minItems"] == 0  # Empty output is retained for review, then rejected by runtime validation.
    props = question_schema["items"]["properties"]
    assert props["evidence"] == {"type": "string", "minLength": 1}
    assert props["start_seconds"]["type"] == "number"
    assert props["start_seconds"]["minimum"] == 0
    assert props["end_seconds"]["type"] == "number"
    assert props["end_seconds"]["minimum"] == 0


def test_codex_model_override_follows_powershell_launcher_and_preserves_utf8(tmp_path, monkeypatch):
    metadata = {'id': '-203677279_456242734', 'sourceURL': 'https://vkvideo.ru/video-203677279_456242734'}
    (tmp_path / 'transcript.txt').write_text('Вопрос и ответ', encoding='utf-8')
    monkeypatch.setattr(prepare, '_codex_command', lambda: ['powershell', '-File', 'codex.ps1'])
    monkeypatch.setattr(prepare, '_validate_draft', lambda *_args: {})
    def run(command, **kwargs):
        assert command[:6] == ['powershell', '-File', 'codex.ps1', 'exec', '--model', 'gpt-6-luna']
        assert kwargs['encoding'] == 'utf-8' and 'Вопрос и ответ' in kwargs['input']
        Path(command[command.index('--output-last-message') + 1]).write_text('{}', encoding='utf-8')
        return types.SimpleNamespace(returncode=0)
    monkeypatch.setattr(prepare.subprocess, 'run', run)
    prepare._make_codex_draft('gromkiy-vopros', metadata, tmp_path, 'gpt-6-luna')
    assert (tmp_path / 'draft.json').exists()


@pytest.mark.parametrize('model_number,conflict', [(None, False), (106, False), (105, True)])
def test_title_number_is_preserved_when_model_omits_it_and_conflicts_block_output(tmp_path, monkeypatch, model_number, conflict):
    metadata = {'id': '-203677279_456242734', 'sourceURL': 'https://vkvideo.ru/video-203677279_456242734',
                'title': 'Громкий вопрос №106'}
    (tmp_path / 'transcript.txt').write_text('Вопрос? Ответ.', encoding='utf-8')
    payload = {'archive_key': 'gromkiy-vopros', 'episodes': [{
        'episode_number': model_number, 'source_video_id': metadata['id'], 'source_url': metadata['sourceURL'],
        'questions': [{'id': 'q1', 'round': 'main', 'text': 'Вопрос?', 'answer': 'Ответ.',
                       'evidence': 'Вопрос? Ответ.', 'start_seconds': 1, 'end_seconds': 5}],
    }]}
    monkeypatch.setattr(prepare, '_codex_command', lambda: ['codex'])
    def run(command, **kwargs):
        Path(command[command.index('--output-last-message') + 1]).write_text(json.dumps(payload), encoding='utf-8')
        return types.SimpleNamespace(returncode=0)
    monkeypatch.setattr(prepare.subprocess, 'run', run)
    if conflict:
        with pytest.raises(ValueError, match='conflicts'):
            prepare._make_codex_draft('gromkiy-vopros', metadata, tmp_path)
        assert not (tmp_path / 'draft.json').exists()
        assert (tmp_path / 'draft.generated.json').exists()
    else:
        prepare._make_codex_draft('gromkiy-vopros', metadata, tmp_path)
        assert json.loads((tmp_path / 'draft.json').read_text(encoding='utf-8'))['episodes'][0]['episode_number'] == 106


@pytest.mark.parametrize('video_id,title,model_number,number,air_date,conflict', [
    ('-213802301_456241123', 'Контакты в телефоне Юли Паршуты', None, 136, '2026-02-18', False),
    ('-213802301_456241123', 'Контакты в телефоне Юли Паршуты', 135, 136, '2026-02-18', True),
    ('-213802301_456239615', 'Контакты | 100 выпуск', None, None, '2023-11-01', False),
    ('-213802301_456239615', 'Контакты | 100 выпуск', 100, None, '2023-11-01', True),
    ('-213802301_999999999', 'Контакты №999', None, None, None, False),
])
def test_contacts_draft_uses_site_catalog_instead_of_model_or_title(tmp_path, monkeypatch, video_id, title, model_number, number, air_date, conflict):
    metadata = {'id': video_id, 'sourceURL': 'https://vkvideo.ru/video' + video_id, 'title': title}
    (tmp_path / 'transcript.txt').write_text('Вопрос? Ответ.', encoding='utf-8')
    payload = {'archive_key': 'kontakty', 'episodes': [{
        'episode_number': model_number, 'air_date': None, 'source_video_id': video_id, 'source_url': metadata['sourceURL'],
        'questions': [{'id': 'q1', 'round': 'main', 'text': 'Вопрос?', 'answer': 'Ответ.',
                       'evidence': 'Вопрос? Ответ.', 'start_seconds': 1, 'end_seconds': 5}], 'warnings': [],
    }]}
    monkeypatch.setattr(prepare, '_codex_command', lambda: ['codex'])
    def run(command, **kwargs):
        Path(command[command.index('--output-last-message') + 1]).write_text(json.dumps(payload), encoding='utf-8')
        return types.SimpleNamespace(returncode=0)
    monkeypatch.setattr(prepare.subprocess, 'run', run)
    if conflict:
        with pytest.raises(ValueError, match='conflicts'):
            prepare._make_codex_draft('kontakty', metadata, tmp_path)
        assert not (tmp_path / 'draft.json').exists()
        assert (tmp_path / 'draft.generated.json').exists()
    else:
        prepare._make_codex_draft('kontakty', metadata, tmp_path)
        result = json.loads((tmp_path / 'draft.json').read_text(encoding='utf-8'))['episodes'][0]
        assert result['episode_number'] == number
        assert result['air_date'] == air_date
        assert bool(result['warnings']) == (number is None)
