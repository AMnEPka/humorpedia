"""Opt-in API/publication checks using a disposable database in local MongoDB."""
import asyncio
import os
import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from models.show_episode import PublishEpisode
from routes import show_episodes as route
from services import show_episodes as service


@pytest.fixture
def integration(monkeypatch):
    if os.environ.get('SHOW_EPISODE_INTEGRATION') != '1':
        pytest.skip('SHOW_EPISODE_INTEGRATION=1 uses a disposable local MongoDB database')
    from utils import database
    from utils.auth import create_token
    name = 'humorpedia_episode_test_' + uuid.uuid4().hex
    monkeypatch.setenv('DB_NAME', name)
    app = FastAPI()
    app.include_router(route.router, prefix='/api')
    with TestClient(app) as client:
        async def setup():
            await database.close_db()
            db = await database.get_db()
            assert db.name == name
            await db.users.insert_many([{'_id': role, 'role': role} for role in ('editor', 'moderator', 'user')])
            return db
        db = client.portal.call(setup)
        token, _ = create_token('editor', 'editor')
        client.headers['Authorization'] = 'Bearer ' + token
        try:
            yield client, db
        finally:
            async def cleanup():
                assert db.name == name and name.startswith('humorpedia_episode_test_')
                await db.client.drop_database(name)
                await database.close_db()
            client.portal.call(cleanup)


def payload():
    return {'archive_key': 'kontakty', 'episodes': [{
        'guest': 'Тестовый гость', 'episode_number': None, 'guest_url': '/people/test',
        'source_video_id': '-213802301_456241388',
        'source_url': 'https://vkvideo.ru/video-213802301_456241388',
        'questions': [{'text': 'Сколько будет два плюс два?', 'answer': 'Четыре',
                       'evidence': 'Служебное свидетельство', 'start_seconds': 10, 'end_seconds': 20}],
    }]}


def test_draft_is_private_retry_preserves_edit_and_publication_is_complete(integration):
    client, _db = integration
    response = client.post('/api/show-episodes/drafts/import', json=payload())
    assert response.status_code == 200, response.text
    identifier = response.json()['ids'][0]
    path = '/api/show-episodes/drafts/' + identifier
    public_path = '/api/show-episodes/episodes/' + identifier
    assert client.get(public_path).status_code == 404
    assert client.get('/api/show-episodes/archives/kontakty').json()['total'] == 0
    draft = client.get('/api/show-episodes/drafts').json()['items'][0]
    assert draft['questions'][0]['evidence'] == 'Служебное свидетельство'
    edited = client.put(path, json={'revision': draft['revision'], 'guest': 'Исправленный гость',
                                   'questions': draft['questions']})
    assert edited.status_code == 200, edited.text
    assert edited.json()['guest_url'] == '/people/test'
    assert client.post('/api/show-episodes/drafts/import', json=payload()).json()['unchanged'] == 1
    published = client.post(path + '/publish', json={'revision': edited.json()['revision']})
    assert published.status_code == 200, published.text
    assert client.post(path + '/publish', json={'revision': edited.json()['revision']}).status_code == 409
    public = client.get(public_path).json()
    assert public['guest'] == 'Исправленный гость' and public['questions'][0]['answer'] == 'Четыре'
    assert 'evidence' not in public['questions'][0] and 'submitted_by' not in public
    assert client.get('/api/show-episodes/archives/kontakty', params={'search': 'Исправленный'}).json()['total'] == 1
    assert client.get('/api/show-episodes/archives/kontakty', params={'skip': 1}).json()['episodes'] == []
    assert client.get('/api/show-episodes/drafts').json()['total'] == 0


def test_parallel_publication_accepts_exactly_one_revision(integration):
    client, db = integration
    identifier = client.post('/api/show-episodes/drafts/import', json=payload()).json()['ids'][0]
    async def race():
        results = await asyncio.gather(*[service.publish_draft(db, identifier, PublishEpisode(revision=1), {'_id': 'editor'})
                                        for _ in range(2)], return_exceptions=True)
        return [('error', r.status_code) if isinstance(r, HTTPException) else ('published', r['revision']) for r in results]
    assert sorted(client.portal.call(race)) == [('error', 409), ('published', 2)]


def test_reconstruction_requires_separate_confirmation_and_reconfirmation_after_edit(integration):
    client, _db = integration
    data = payload()
    data['archive_key'] = 'gromkiy-vopros'
    data['episodes'][0].update(source_video_id='-203677279_456242734',
                             source_url='https://vkvideo.ru/video-203677279_456242734')
    question = data['episodes'][0]['questions'][0]
    question.update(text=None, reconstruction={'text': 'Реконструированное задание?', 'reason': 'Слышна подсказка'})
    identifier = client.post('/api/show-episodes/drafts/import', json=data).json()['ids'][0]
    path = '/api/show-episodes/drafts/' + identifier
    assert client.post(path + '/publish', json={'revision': 1}).status_code == 422
    confirmed = client.post(path + '/reconstructions/q1/confirm', json={'revision': 1})
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()['revision'] == 2
    assert client.post(path + '/reconstructions/q1/confirm', json={'revision': 1}).status_code == 409
    questions = confirmed.json()['questions']
    questions[0]['reconstruction']['text'] = 'Изменённое задание?'
    saved = client.put(path, json={'revision': 2, 'questions': questions})
    assert saved.status_code == 200, saved.text
    assert saved.json()['reconstruction_reviews'] == {}
    assert client.post(path + '/publish', json={'revision': 3}).status_code == 422
    confirmed = client.post(path + '/reconstructions/q1/confirm', json={'revision': 3})
    assert confirmed.status_code == 200
    assert client.post(path + '/publish', json={'revision': 4}).status_code == 200
    question = client.get('/api/show-episodes/episodes/' + identifier).json()['questions'][0]
    assert question['text'] == 'Изменённое задание?' and question['text_kind'] == 'reconstruction'
    assert 'reconstruction' not in question and 'evidence' not in question


# Публичный user не авторизуется; действующий staff без прав редактора получает 403.
@pytest.mark.parametrize(('role', 'expected_status'), [('user', 401), ('moderator', 403)])
def test_non_editors_cannot_read_or_change_drafts(integration, role, expected_status):
    from utils.auth import create_token
    client, _db = integration
    token, _ = create_token(role, role)
    client.headers['Authorization'] = 'Bearer ' + token
    for method, path in [('GET', '/drafts'), ('POST', '/drafts/import'),
                         ('PUT', '/drafts/x'), ('POST', '/drafts/x/publish')]:
        assert client.request(method, '/api/show-episodes' + path, json={}).status_code == expected_status
