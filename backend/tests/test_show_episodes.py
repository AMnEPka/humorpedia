import asyncio
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from models.show_episode import EpisodeBatch, EpisodeEdit, PublishEpisode
from services import show_episodes as service
from routes import show_episodes as routes


def batch(**changes):
    episode = dict(episode_number=101, guest='Гость', source_video_id='-203677279_456239001',
                   source_url='https://vkvideo.ru/video-203677279_456239001',
                   questions=[dict(id='q1', text='Вопрос?', answer='Ответ', start_seconds=12,
                                   end_seconds=20, evidence='Вопрос? Правильный ответ: Ответ.')])
    episode.update(changes)
    return EpisodeBatch(archive_key='gromkiy-vopros', episodes=[episode])


def test_source_is_bound_to_its_show_and_video():
    with pytest.raises(ValidationError):
        batch(source_url='https://vkvideo.ru/video-213802301_456239001')
    with pytest.raises(ValidationError):
        batch(source_url='http://127.0.0.1/private')


def test_import_rejects_duplicate_question_ids_and_invalid_timestamps():
    with pytest.raises(ValidationError):
        batch(questions=[dict(id='q', text='A'), dict(id='q', text='B')])
    with pytest.raises(ValidationError):
        batch(questions=[dict(text='A', start_seconds=15, end_seconds=10)])


def test_guest_link_cannot_execute_script():
    with pytest.raises(ValidationError):
        batch(guest_url='javascript:alert(1)')


@pytest.mark.parametrize('missing', ['evidence', 'start_seconds', 'end_seconds'])
@pytest.mark.parametrize('answer', ['Ответ', None])
def test_video_question_requires_evidence_and_complete_timestamps(missing, answer):
    question = batch().episodes[0].questions[0].model_dump()
    question['answer'] = answer
    question[missing] = None
    with pytest.raises(ValidationError):
        batch(questions=[question])
    with pytest.raises(ValidationError):
        EpisodeEdit(revision=1, questions=[question])


def test_public_detail_excludes_raw_provenance_and_drafts():
    row = dict(_id='e1', archive_key='gromkiy-vopros', guest='A', status='published',
               questions=[], legacy_source={'params': {'secret': 'raw'}}, reviewed_by='internal')
    public = service.public_episode(row)
    assert public['id'] == 'e1'
    assert 'legacy_source' not in public and 'reviewed_by' not in public
    collection = SimpleNamespace(find_one=AsyncMock(return_value=None))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(service.get_public_episode(SimpleNamespace(show_episodes=collection), 'draft-id'))
    assert exc.value.status_code == 404
    assert collection.find_one.await_args.args[0] == {'_id': 'draft-id', 'status': 'published'}


def test_import_creates_draft_and_identical_retry_preserves_editor_changes():
    collection = SimpleNamespace(find_one=AsyncMock(return_value=None), insert_one=AsyncMock())
    db = SimpleNamespace(show_episodes=collection)
    first = asyncio.run(service.import_drafts(db, batch(), {'_id': 'editor'}))
    assert first['created'] == 1
    row = deepcopy(collection.insert_one.await_args.args[0])
    assert row['status'] == 'draft' and row['revision'] == 1
    row['questions'][0]['answer'] = 'Редакторский ответ'
    row['status'] = 'published'
    collection.find_one.return_value = row
    collection.insert_one.reset_mock()
    retry = asyncio.run(service.import_drafts(db, batch(), {'_id': 'editor'}))
    assert retry['unchanged'] == 1
    collection.insert_one.assert_not_awaited()


def test_changed_source_cannot_overwrite_existing_episode():
    collection = SimpleNamespace(find_one=AsyncMock(return_value={'import_hash': 'old'}), insert_one=AsyncMock())
    with pytest.raises(HTTPException) as exc:
        asyncio.run(service.import_drafts(SimpleNamespace(show_episodes=collection), batch(), {'_id': 'editor'}))
    assert exc.value.status_code == 409
    collection.insert_one.assert_not_awaited()


def test_revision_conflict_does_not_overwrite_reviewed_episode():
    collection = SimpleNamespace(find_one_and_update=AsyncMock(return_value=None),
                                 find_one=AsyncMock(return_value={'status': 'published', 'revision': 3}))
    db = SimpleNamespace(show_episodes=collection)
    edit = EpisodeEdit(revision=1, guest='Новый', questions=batch().episodes[0].questions)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(service.edit_draft(db, 'e1', edit, {'_id': 'editor'}))
    assert exc.value.status_code == 409
    assert collection.find_one_and_update.await_args.args[0] == {'_id': 'e1', 'status': 'draft', 'revision': 1}


def test_publication_is_one_revision_guarded_action():
    row = dict(_id='e1', archive_key='kontakty', guest='A', questions=[], status='published', revision=2)
    collection = SimpleNamespace(find_one=AsyncMock(return_value={**row, 'status': 'draft', 'revision': 1}),
                                 find_one_and_update=AsyncMock(return_value=row))
    result = asyncio.run(service.publish_draft(SimpleNamespace(show_episodes=collection), 'e1', PublishEpisode(revision=1), {'_id': 'editor'}))
    assert result['status'] == 'published' and result['revision'] == 2
    query, update = collection.find_one_and_update.await_args.args
    assert query == {'_id': 'e1', 'status': 'draft', 'revision': 1}
    assert update['$set']['status'] == 'published'


def reconstructed_question():
    q = batch().episodes[0].questions[0].model_dump(exclude_none=True)
    return {**q, 'text': None, 'reconstruction': {'text': 'Как называется место с аттракционами?',
                                               'reason': 'Исходная карточка не показана; слышна подсказка'}}


def test_reconstruction_is_separate_and_cannot_import_confirmation():
    q = reconstructed_question()
    assert batch(questions=[q]).episodes[0].questions[0].text is None
    with pytest.raises(ValidationError):
        batch(questions=[{**q, 'confirmed': True}])
    with pytest.raises(ValidationError):
        batch(questions=[{**q, 'text': None, 'reconstruction': None}])
    data = batch(questions=[q]).model_dump()
    data['archive_key'] = 'kontakty'
    data['episodes'][0].update(source_video_id='-213802301_456241388',
                             source_url='https://vkvideo.ru/video-213802301_456241388')
    with pytest.raises(ValidationError, match='только'):
        EpisodeBatch.model_validate(data)


def test_legacy_payload_fingerprint_is_unchanged():
    data = batch().episodes[0].model_dump(mode='json')
    for q in data['questions']:
        q.pop('reconstruction', None)
    collection = SimpleNamespace(find_one=AsyncMock(return_value={'import_hash': service.fingerprint(data)}))
    result = asyncio.run(service.import_drafts(SimpleNamespace(show_episodes=collection), batch(), {'_id': 'e'}))
    assert result['unchanged'] == 1


def test_unconfirmed_reconstruction_cannot_publish_or_leak_publicly():
    row = {'_id': 'e1', 'status': 'draft', 'revision': 1, 'questions': [reconstructed_question()]}
    collection = SimpleNamespace(find_one=AsyncMock(return_value=row), find_one_and_update=AsyncMock())
    with pytest.raises(HTTPException) as exc:
        asyncio.run(service.publish_draft(SimpleNamespace(show_episodes=collection), 'e1', PublishEpisode(revision=1), {'_id': 'e'}))
    assert exc.value.status_code == 422
    collection.find_one_and_update.assert_not_awaited()
    assert service.public_episode(row)['questions'] == []


def test_confirmation_is_revision_bound_and_edit_invalidates_it():
    row = {'_id': 'e1', 'status': 'draft', 'revision': 1, 'questions': [reconstructed_question()]}
    collection = SimpleNamespace(find_one=AsyncMock(return_value=row), find_one_and_update=AsyncMock(return_value=row))
    db = SimpleNamespace(show_episodes=collection)
    asyncio.run(service.confirm_reconstruction(db, 'e1', 'q1', PublishEpisode(revision=1), {'_id': 'editor'}))
    query, update = collection.find_one_and_update.await_args.args
    assert query['revision'] == 1
    row['reconstruction_reviews'] = update['$set']['reconstruction_reviews']
    assert service.public_episode(row)['questions'][0]['text_kind'] == 'reconstruction'
    edit = EpisodeEdit(revision=1, questions=[{**reconstructed_question(), 'answer': 'Другой'}])
    asyncio.run(service.edit_draft(db, 'e1', edit, {'_id': 'editor'}))
    assert collection.find_one_and_update.await_args.args[1]['$set']['reconstruction_reviews'] == {}


def test_stale_review_is_not_shown_as_confirmed_in_editor():
    row = {'_id': 'e1', 'questions': [reconstructed_question()], 'reconstruction_reviews': {
        'q1': {'fingerprint': 'stale', 'confirmed_by': 'editor', 'confirmed_at': 'old'}}}
    assert service.draft_view(row)['reconstruction_reviews'] == {}


@pytest.mark.parametrize('method,path', [('GET', '/show-episodes/drafts'),
    ('POST', '/show-episodes/drafts/import'), ('PUT', '/show-episodes/drafts/e1'),
    ('POST', '/show-episodes/drafts/e1/publish'),
    ('POST', '/show-episodes/drafts/e1/reconstructions/q1/confirm')])
def test_archive_editor_endpoints_require_auth_before_body_validation(method, path):
    app = FastAPI()
    app.include_router(routes.router)
    response = TestClient(app).request(method, path, json={})
    assert response.status_code in (401, 403)
