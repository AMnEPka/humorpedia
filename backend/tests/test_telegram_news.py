"""End-to-end private approvals with a disposable MongoDB and a fake Telegram client."""
from copy import deepcopy
import asyncio
from datetime import datetime, timedelta, timezone
import importlib
import os
import urllib.request

import httpx
import pytest

from test_editorial_imports import integration, parsed  # noqa: E402,F401: reuse its exact UUID DB/cleanup fixture

OWNER, BOT = 123456789, 987654321
TITLE = 'Михаил Галустян рассказал о новом юмористическом проекте'
BODY = ('Михаил Галустян представил новый юмористический проект и рассказал о его участниках. '
        'В программе выступят известные артисты и молодые исполнители. Подробности о формате '
        'комик сообщил в интервью, опубликованном источником.')


def refuse_network(*args, **kwargs):
    raise AssertionError('Acceptance tests prohibit real HTTP/Telegram/source requests')


async def refuse_async_network(*args, **kwargs):
    return refuse_network(*args, **kwargs)


class FakeTelegram:
    def __init__(self):
        self.calls, self.sequence = [], 100

    async def __call__(self, method, **payload):
        assert method in {'sendMessage', 'editMessageText', 'answerCallbackQuery'}, method
        self.calls.append((method, deepcopy(payload)))
        if method == 'answerCallbackQuery':
            return True
        assert payload['chat_id'] == OWNER, 'Content leaked to another chat'
        assert 'parse_mode' not in payload, 'Plain source/editor text must not become Telegram markup'
        assert len(payload['text']) <= 4096
        for row in payload.get('reply_markup', {}).get('inline_keyboard', []):
            for button in row:
                if 'callback_data' in button:
                    assert len(button['callback_data'].encode()) <= 64
        if method == 'sendMessage':
            self.sequence += 1
            return {'message_id': self.sequence, 'chat': {'id': OWNER, 'type': 'private'}}
        return {'message_id': payload['message_id']}


class Harness:
    def __init__(self, client, db, desk, sender, domain, jobs):
        self.client, self.db, self.desk, self.sender, self.domain, self.jobs = client, db, desk, sender, domain, jobs
        self.sequence = 1000

    def call(self, async_function, *args):
        assert self.db.name.startswith('humorpedia_source_test_')
        assert self.db.name != 'humorpedia'
        return self.client.portal.call(async_function, *args)

    def read(self, collection, query):
        return self.call(self.db[collection].find_one, query)

    def change(self, collection, query, operation):
        return self.call(self.db[collection].update_one, query, operation)

    def news_count(self):
        return self.call(self.db.news.count_documents, {})

    def seed(self, serial=123, *, draft=True, overrides=None):
        from services.editorial_imports import enqueue_document
        doc = parsed()
        doc.update(canonical_url=f'https://24smi.org/news/{serial}-acceptance.html',
                   published_at=(datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat())
        item, _ = self.call(enqueue_document, self.db, doc, 'editor')
        if draft:
            self.call(self.domain.save_draft, self.db, item['_id'], item['revision'], TITLE, BODY, 'editor')
        if overrides:
            self.change('editorial_imports', {'_id': item['_id']}, {'$set': overrides})
        return self.read('editorial_imports', {'_id': item['_id']})

    def deliver(self, item):
        self.call(self.desk.deliver)
        row = self.read('telegram_news_cards', {'_id': item['_id']})
        assert row and row['mode'] == 'main'
        return row

    def callback(self, row, operation, *, actor=OWNER, chat=OWNER, chat_type='private', is_bot=False, message_id=None):
        self.sequence += 1
        return {'update_id': self.sequence, 'callback_query': {
            'id': str(self.sequence), 'from': {'id': actor, 'is_bot': is_bot},
            'data': f'n.{row["nonce"]}.{operation}',
            'message': {'message_id': row['message'] if message_id is None else message_id,
                        'chat': {'id': chat, 'type': chat_type}}}}

    def incoming(self, update):
        self.call(self.desk.incoming, deepcopy(update))

    def click(self, item, operation):
        row = self.read('telegram_news_cards', {'_id': item['_id']})
        update = self.callback(row, operation)
        self.incoming(update)
        return update

    def message(self, text, *, reply=None, actor=OWNER, chat=OWNER):
        self.sequence += 1
        message = {'message_id': self.sequence, 'from': {'id': actor, 'is_bot': False},
                   'chat': {'id': chat, 'type': 'private'}, 'text': text}
        if reply is not None:
            message['reply_to_message'] = {'message_id': reply, 'from': {'id': BOT, 'is_bot': True}}
        self.incoming({'update_id': self.sequence, 'message': message})

    def assert_pending(self, item, *, revision=None):
        row = self.read('editorial_imports', {'_id': item['_id']})
        assert row['status'] == 'pending'
        if revision is not None:
            assert row['revision'] == revision
        assert self.news_count() == 0
        return row


@pytest.fixture
def bot(integration, monkeypatch):
    client, db = integration
    assert db.name.startswith('humorpedia_source_test_') and len(db.name.removeprefix('humorpedia_source_test_')) == 32
    assert os.environ.get('DB_NAME') == db.name
    monkeypatch.setattr(httpx.HTTPTransport, 'handle_request', refuse_network)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, 'handle_async_request', refuse_async_network)
    monkeypatch.setattr(urllib.request, 'urlopen', refuse_network)
    # Missing domain implementation is a collection/runtime failure, never a silent skip.
    domain = importlib.import_module('services.telegram_editorial')
    news = importlib.import_module('services.telegram_news')
    jobs = importlib.import_module('services.telegram_jobs')
    sender = FakeTelegram()
    desk = news.Desk(db, {'owner': OWNER, 'bot': BOT, 'actor': 'editor'}, sender)
    harness = Harness(client, db, desk, sender, domain, jobs)
    harness.call(desk.setup)
    return harness


def test_only_new_eligible_news_are_delivered(bot):
    excluded = [
        {'created_at': '2000-01-01T00:00:00+00:00'},
        {'kind': 'biography'}, {'target_id': 'existing-news'}, {'source_id': 'gostandup'},
        {'status': 'rejected'}, {'telegram_draft': False},
    ]
    for serial, override in enumerate(excluded, 200):
        bot.seed(serial, overrides=override)
    selected = bot.seed(999)
    bot.deliver(selected)
    assert bot.call(bot.db.telegram_news_cards.count_documents, {}) == 1
    bot.assert_pending(selected)


def test_writer_claim_ignores_old_imports(bot):
    bot.seed(201, draft=False, overrides={'created_at': '2000-01-01T00:00:00+00:00'})
    selected = bot.seed(202, draft=False)
    response = bot.call(bot.jobs.work, bot.db, {'action': 'claim'})
    assert response['status'] == 'claimed' and response['job']['id'] == selected['_id']
    assert 'payload' not in response['job'] and 'url' not in response['job']['source']
    assert bot.news_count() == 0


@pytest.mark.parametrize('identity', [
    {'actor': OWNER + 1}, {'chat': OWNER + 1}, {'chat_type': 'group'},
    {'is_bot': True}, {'message_id': 999999},
])
def test_foreign_callback_cannot_change_or_publish(bot, identity):
    item = bot.seed(); row = bot.deliver(item)
    before = bot.read('editorial_imports', {'_id': item['_id']})
    bot.incoming(bot.callback(row, 'preview', **identity))
    assert bot.read('editorial_imports', {'_id': item['_id']}) == before
    assert bot.news_count() == 0


def test_preview_then_second_confirmation_publishes_once(bot):
    item = bot.seed(); bot.deliver(item)
    bot.click(item, 'publish')  # forged operation from the main screen cannot bypass preview
    bot.assert_pending(item)
    bot.click(item, 'preview')
    bot.assert_pending(item)
    row = bot.read('telegram_news_cards', {'_id': item['_id']})
    assert row['mode'] == 'preview'
    preview = [payload for method, payload in bot.sender.calls if method == 'editMessageText'][-1]
    assert TITLE in preview['text'] and BODY in preview['text']
    assert 'Подтвердить публикацию' in str(preview['reply_markup'])
    update = bot.click(item, 'publish')
    bot.incoming(update); bot.incoming(update)
    accepted = bot.read('editorial_imports', {'_id': item['_id']})
    assert accepted['status'] == 'accepted' and bot.news_count() == 1
    published = bot.read('news', {'editorial_import_id': item['_id']})
    assert published['status'] == 'published' and published['title'] == TITLE
    assert item['source']['url'] in str(published)
    assert any('https://humorpedia.ru/news/' in payload.get('text', '') for _, payload in bot.sender.calls)


def test_preview_can_be_cancelled_without_publication(bot):
    item = bot.seed(); bot.deliver(item); bot.click(item, 'preview'); bot.click(item, 'back')
    bot.assert_pending(item, revision=item['revision'])
    assert bot.read('telegram_news_cards', {'_id': item['_id']})['mode'] == 'main'


def test_rejection_requires_confirmation_and_can_be_cancelled(bot):
    item = bot.seed(); bot.deliver(item); bot.click(item, 'reject')
    bot.assert_pending(item); bot.click(item, 'back'); bot.assert_pending(item)
    bot.click(item, 'reject'); update = bot.click(item, 'discard'); bot.incoming(update)
    assert bot.read('editorial_imports', {'_id': item['_id']})['status'] == 'rejected'
    assert bot.news_count() == 0


@pytest.mark.parametrize('field,text', [('title', 'Новый заголовок редактора'), ('body', BODY + '\nПремьера нового выпуска состоится в ближайшее время.')])
def test_force_reply_changes_only_selected_field(bot, field, text):
    item = bot.seed(); bot.deliver(item); bot.click(item, field)
    card = bot.read('telegram_news_cards', {'_id': item['_id']})
    prompts = [payload for method, payload in bot.sender.calls if payload.get('reply_markup', {}).get('force_reply')]
    assert prompts and card['mode'] == 'editing' and card['prompt']
    bot.message(text); bot.assert_pending(item, revision=item['revision'])
    bot.message(text, reply=card['prompt'] + 999); bot.assert_pending(item, revision=item['revision'])
    bot.message(text, reply=card['prompt'])
    saved = bot.assert_pending(item, revision=item['revision'] + 1)
    assert saved['payload']['title'] == (text if field == 'title' else item['payload']['title'])
    if field == 'body':
        assert bot.domain.body_text(saved) == text
    else:
        assert bot.domain.body_text(saved) == bot.domain.body_text(item)


@pytest.mark.parametrize('expired', [False, True])
def test_cancelled_or_expired_force_reply_never_applies(bot, expired):
    item = bot.seed(); bot.deliver(item); bot.click(item, 'title')
    card = bot.read('telegram_news_cards', {'_id': item['_id']})
    if expired:
        bot.change('telegram_news_cards', {'_id': item['_id']}, {'$set': {'until': '2000-01-01T00:00:00+00:00'}})
    else:
        bot.click(item, 'back')
    bot.message('Эта правка отменена', reply=card['prompt'])
    saved = bot.assert_pending(item, revision=item['revision'])
    assert saved['payload']['title'] == item['payload']['title']


def test_web_edit_makes_previous_buttons_stale(bot):
    item = bot.seed(); row = bot.deliver(item)
    stale = bot.callback(row, 'preview')
    payload = deepcopy(item['payload']); payload['title'] = 'Заголовок из админки'
    response = bot.client.patch('/api/editorial-imports/' + item['_id'], json={
        'revision': item['revision'], 'payload': payload, 'target_id': None})
    assert response.status_code == 200, response.text
    bot.incoming(stale)
    saved = bot.assert_pending(item, revision=item['revision'] + 1)
    assert saved['payload']['title'] == 'Заголовок из админки'


@pytest.mark.parametrize('revocation', [{'role': 'user'}, {'active': False}, {'banned': True}])
def test_revoked_editor_cannot_confirm_or_claim(bot, revocation):
    item = bot.seed(); bot.deliver(item); bot.click(item, 'preview')
    bot.change('users', {'_id': 'editor'}, {'$set': revocation})
    bot.click(item, 'publish')
    bot.assert_pending(item, revision=item['revision'])
    assert bot.call(bot.jobs.work, bot.db, {'action': 'claim'})['status'] == 'unavailable'
    assert any(payload.get('text') == 'Нет доступа' for method, payload in bot.sender.calls if method == 'answerCallbackQuery')


def test_setup_refuses_inactive_editor(bot):
    bot.change('users', {'_id': 'editor'}, {'$set': {'active': False}})
    with pytest.raises(ValueError, match='Inactive editor'):
        bot.call(bot.desk.setup)
    assert bot.news_count() == 0


@pytest.mark.parametrize('command', ['/publish', '/reject', '/unknown_qa_command'])
def test_unexpected_commands_are_not_interpreted_as_force_reply_text(bot, command):
    item = bot.seed(); bot.deliver(item); bot.click(item, 'title')
    prompt = bot.read('telegram_news_cards', {'_id': item['_id']})['prompt']
    bot.message(command, reply=prompt)
    saved = bot.assert_pending(item, revision=item['revision'])
    assert saved['payload']['title'] == item['payload']['title']


def test_ordinary_unexpected_command_does_not_mutate_news(bot):
    item = bot.seed(); bot.deliver(item)
    bot.message('/unknown_qa_command'); bot.message('произвольный текст без ForceReply')
    saved = bot.assert_pending(item, revision=item['revision'])
    assert saved['payload'] == item['payload']


def test_writer_result_creates_a_private_card_and_never_a_public_record(bot):
    item = bot.seed(712, draft=False)
    job = bot.call(bot.jobs.work, bot.db, {"action":"claim"})["job"]
    assert set(job["source"]) == {"source","title","body","published_at"}
    assert bot.call(bot.jobs.work, bot.db, {"action":"claim"}) == {"status":"empty"}
    data = {"action":"draft","id":job["id"],"lease":job["lease"],"title":TITLE,"body":BODY}
    assert bot.call(bot.jobs.work, bot.db, {**data,"lease":"stale"}) == {"status":"expired"}
    assert bot.call(bot.jobs.work, bot.db, data)=={"status":"ready"}
    assert bot.call(bot.jobs.work, bot.db, data)=={"status":"expired"}
    assert bot.deliver(item)["revision"] == 2
    assert bot.news_count() == 0


def test_retry_after_desktop_outage_keeps_source_private(bot):
    item=bot.seed(713,draft=False)
    for expected in ("error","error","error","paused"):
        job=bot.call(bot.jobs.work,bot.db,{"action":"claim"})["job"]
        result=bot.call(bot.jobs.work,bot.db,{"action":"error","id":job["id"],"lease":job["lease"]})
        assert result["status"]==expected
        bot.change("telegram_news_jobs",{"_id":job["id"]},{"$set":{"next":""}})
    assert bot.call(bot.jobs.work,bot.db,{"action":"claim"})["status"]=="empty"
    bot.call(bot.desk.deliver)
    assert any("/retry" in request.get("text","") for _,request in bot.sender.calls)
    bot.message("/retry")
    assert bot.call(bot.jobs.work,bot.db,{"action":"claim"})["job"]["id"]==item["_id"]
    bot.assert_pending(item,revision=1)


def test_interrupted_publish_keeps_preview_and_retries_same_revision(bot):
    item=bot.seed(714)
    bot.deliver(item)
    bot.click(item,"preview")
    bot.change("editorial_imports",{"_id":item["_id"]},{"$set":{"status":"publishing",
               "lease_token":"interrupted","lease_until":"2100-01-01T00:00:00+00:00"}})
    bot.click(item,"publish")
    assert bot.news_count()==0
    assert bot.read("telegram_news_cards",{"_id":item["_id"]})["mode"]=="preview"
    bot.change("editorial_imports",{"_id":item["_id"]},{"$set":{"lease_until":"2000-01-01T00:00:00+00:00"}})
    bot.click(item,"publish")
    assert bot.news_count()==1


def test_zhaba_digest_independent_admin_and_telegram_decisions(bot):
    from services.editorial_imports import enqueue_document
    from services.telegram_digest import resume
    document = parsed()
    document.update(canonical_url='https://t.me/zhabqua/99123',
                    title='Дайджест выпусков трёх шоу',
                    body_html='<p>В первом шоу вышел новый выпуск с комиками. Второе шоу представило новую программу. Третье шоу подготовило очередную встречу с участниками.</p>')
    parent, created = bot.call(enqueue_document, bot.db, document, 'editor')
    assert created and bot.news_count() == 0
    job = bot.call(bot.jobs.work, bot.db, {'action': 'claim'})['job']
    assert job['id'] == parent['_id']
    request = {'action': 'digest', 'id': job['id'], 'lease': job['lease'], 'items': [
        {'show': 'Первое шоу', 'title': 'Первое шоу представило выпуск', 'body': 'Комики встретились в первом шоу и представили новую программу зрителям.'},
        {'show': 'Второе шоу', 'title': 'Вышел выпуск второго шоу', 'body': 'Во втором шоу появился очередной выпуск с приглашёнными участниками.'},
        {'show': 'Третье шоу', 'title': 'Третье шоу подготовило новый выпуск', 'body': 'Участники третьего шоу рассказали о новом выпуске программы.'},
    ]}
    assert bot.call(bot.jobs.work, bot.db, request) == {'status': 'ready', 'count': 3}
    assert bot.call(bot.jobs.work, bot.db, request) == {'status': 'expired'}
    frozen = bot.read('editorial_imports', {'_id': parent['_id']})
    children = [bot.read('editorial_imports', {'_id': entry['id']}) for entry in frozen['telegram_digest_items']]
    assert len({item['payload']['slug'] for item in children}) == 3
    assert frozen['payload'] == parent['payload']
    assert frozen['telegram_original']['content'] == parent['payload']['content']
    assert bot.news_count() == 0
    listing = bot.client.get('/api/editorial-imports', params={'kind': 'news'}).json()
    assert listing['total'] == 3 and parent['_id'] not in {item['_id'] for item in listing['items']}
    blocked = bot.client.post('/api/editorial-imports/' + parent['_id'] + '/approve', json={'revision': frozen['revision']})
    assert blocked.status_code == 409 and bot.news_count() == 0

    first, second, third = children
    approved = bot.client.post('/api/editorial-imports/' + first['_id'] + '/approve', json={'revision': first['revision']})
    assert approved.status_code == 200, approved.text
    assert bot.news_count() == 1
    bot.deliver(second)
    bot.click(second, 'publish')  # The main card cannot bypass its preview confirmation.
    assert bot.news_count() == 1
    bot.click(second, 'preview')
    assert bot.news_count() == 1
    repeated_confirmation = bot.click(second, 'publish')
    bot.incoming(repeated_confirmation)
    assert bot.news_count() == 2
    bot.deliver(third)
    bot.click(third, 'reject')
    assert bot.read('editorial_imports', {'_id': third['_id']})['status'] == 'pending'
    bot.click(third, 'discard')
    assert bot.read('editorial_imports', {'_id': third['_id']})['status'] == 'rejected'
    assert bot.news_count() == 2
    # Frozen retries and changed-source reimports cannot restore a rejected card or overwrite news.
    assert bot.call(resume, bot.db, frozen, 'editor') == 3
    changed, is_new = bot.call(enqueue_document, bot.db, {**document, 'body_html': '<p>Изменившийся текст источника.</p>'}, 'editor')
    assert not is_new and changed['_id'] == parent['_id']
    assert bot.read('editorial_imports', {'_id': third['_id']})['status'] == 'rejected'
    assert bot.news_count() == 2
    news = bot.call(bot.db.news.find({}).to_list, None)
    assert {item['editorial_import_id'] for item in news} == {first['_id'], second['_id']}
    assert len({item['_id'] for item in news}) == 2
    assert all(item['sources'] == [{'title': 'ЖАБА — медиа-болото', 'url': document['canonical_url']}] for item in news)
    assert bot.call(bot.jobs.work, bot.db, {'action': 'claim'}) == {'status': 'empty'}


def test_digest_concurrent_versions_and_failed_recovery_do_not_block_other_jobs(bot, monkeypatch):
    from fastapi import HTTPException
    from services import editorial_imports
    document = parsed()
    document.update(canonical_url='https://t.me/zhabqua/99124', title='$Первая версия дайджеста',
                    body_html='<p>Две программы представили новые выпуски. Организаторы рассказали о встречах с участниками и подготовке программ.</p>')
    first, _ = bot.call(editorial_imports.enqueue_document, bot.db, document, 'editor')
    second, _ = bot.call(editorial_imports.enqueue_document, bot.db, {**document, 'title': '$Вторая версия дайджеста'}, 'editor')
    assert first['_id'] != second['_id'] and first['source_hash'] != second['source_hash']
    claims = [bot.call(bot.jobs.work, bot.db, {'action': 'claim'})['job'] for _ in range(2)]
    assert {job['id'] for job in claims} == {first['_id'], second['_id']}
    entries = [
        {'show': 'Первое шоу', 'title': '$Первое шоу представило выпуск', 'body': '$Комики встретились в первом шоу и представили новую программу зрителям.'},
        {'show': 'Второе шоу', 'title': '$Вышел выпуск второго шоу', 'body': '$Во втором шоу появился очередной выпуск с приглашёнными участниками.'},
    ]
    original_check = bot.domain._unused_source

    async def race_versions():
        reached, barrier = set(), asyncio.Event()
        async def checked(db, item, **kwargs):
            await original_check(db, item, **kwargs)
            if item['_id'] in {first['_id'], second['_id']}:
                reached.add(item['_id'])
                if len(reached) == 2:
                    barrier.set()
                await asyncio.wait_for(barrier.wait(), timeout=10)
        with monkeypatch.context() as scoped:
            scoped.setattr(bot.domain, '_unused_source', checked)
            return await asyncio.gather(*(bot.jobs.work(bot.db, {
                'action': 'digest', 'id': job['id'], 'lease': job['lease'], 'items': entries}) for job in claims))

    results = bot.call(race_versions)
    assert sorted(result['status'] for result in results) == ['ready', 'superseded']
    assert bot.call(bot.db.editorial_imports.count_documents, {'telegram_digest_parent': True}) == 1
    parent = bot.read('editorial_imports', {'telegram_digest_parent': True})
    loser = second if parent['_id'] == first['_id'] else first
    assert bot.read('editorial_imports', {'_id': loser['_id']})['status'] == 'pending'
    assert bot.read('telegram_news_jobs', {'_id': loser['_id']})['state'] == 'superseded'
    assert bot.call(bot.db.editorial_imports.count_documents, {'telegram_draft': True}) == 2
    children = [bot.read('editorial_imports', {'_id': entry['id']}) for entry in parent['telegram_digest_items']]
    assert children[0]['payload']['title'] == entries[0]['title']
    assert bot.domain.body_text(children[0]) == entries[0]['body']
    blocked = bot.client.post('/api/editorial-imports/' + loser['_id'] + '/approve', json={'revision': 1})
    assert blocked.status_code == 409 and bot.news_count() == 0

    async def approve_twice():
        return await asyncio.gather(*(editorial_imports.approve_item(bot.db, children[0]['_id'], 2, 'editor')
                                      for _ in range(2)), return_exceptions=True)
    confirmations = bot.call(approve_twice)
    assert any(isinstance(value, dict) and value['status'] == 'accepted' for value in confirmations)
    assert all(isinstance(value, dict) or isinstance(value, HTTPException) and value.status_code == 409
               for value in confirmations)
    assert bot.news_count() == 1

    # An occupied child identity causes recovery to fail, but must not block a different source.
    bot.change('editorial_imports', {'_id': children[1]['_id']}, {'$set': {'telegram_digest': {'parent': 'wrong', 'show': 'wrong'}}})
    bot.change('editorial_imports', {'_id': parent['_id']}, {'$set': {'telegram_digest_complete': False}})
    bot.change('telegram_news_jobs', {'_id': parent['_id']}, {'$set': {'state': 'claimed', 'lease': 'lost', 'next': ''}})
    other = bot.seed(99125, draft=False)
    next_job = bot.call(bot.jobs.work, bot.db, {'action': 'claim'})['job']
    assert next_job['id'] == other['_id']
    recovery = bot.read('telegram_news_jobs', {'_id': parent['_id']})
    assert recovery['state'] == 'error' and recovery['recovery_attempts'] == 1
    for attempt in range(2, 5):
        bot.change('telegram_news_jobs', {'_id': parent['_id']}, {'$set': {'next': ''}})
        assert bot.call(bot.jobs.work, bot.db, {'action': 'claim'}) == {'status': 'empty'}
        recovery = bot.read('telegram_news_jobs', {'_id': parent['_id']})
        assert recovery['recovery_attempts'] == attempt
        assert recovery['state'] == ('paused' if attempt == 4 else 'error')
    bot.change('editorial_imports', {'_id': children[1]['_id']}, {'$set': {'telegram_digest': children[1]['telegram_digest']}})
    bot.message('/retry')
    recovery = bot.read('telegram_news_jobs', {'_id': parent['_id']})
    assert recovery['state'] == 'waiting' and recovery['recovery_attempts'] == 0
    assert bot.call(bot.jobs.work, bot.db, {'action': 'claim'}) == {'status': 'empty'}
    assert bot.read('telegram_news_jobs', {'_id': parent['_id']})['state'] == 'ready'
    assert bot.news_count() == 1


@pytest.mark.parametrize('old_job_state,before_since', [(None, True), ('skipped', False), ('paused', False), ('superseded', False)])
def test_old_zhaba_versions_cannot_block_current_leased_digest(bot, old_job_state, before_since):
    from services.editorial_imports import enqueue_document
    document = parsed()
    document.update(canonical_url='https://t.me/zhabqua/99126', title='Старая версия подборки',
                    body_html='<p>Два шоу представили новые выпуски. Организаторы рассказали об участниках и подготовке программ.</p>')
    older, _ = bot.call(enqueue_document, bot.db, document, 'editor')
    if before_since:
        bot.change('editorial_imports', {'_id': older['_id']}, {'$set': {'created_at': '2000-01-01T00:00:00+00:00'}})
    if old_job_state is not None:
        bot.call(bot.db.telegram_news_jobs.insert_one, {'_id': older['_id'], 'state': old_job_state, 'next': '', 'attempts': 1})
    current, _ = bot.call(enqueue_document, bot.db, {**document, 'title': 'Текущая версия подборки'}, 'editor')
    assert current['source_hash'] != older['source_hash']
    job = bot.call(bot.jobs.work, bot.db, {'action': 'claim'})['job']
    assert job['id'] == current['_id']
    result = bot.call(bot.jobs.work, bot.db, {'action': 'digest', 'id': job['id'], 'lease': job['lease'], 'items': [
        {'show': 'Первое шоу', 'title': 'Первое шоу представило выпуск', 'body': 'Комики встретились в первом шоу и представили новую программу зрителям.'},
        {'show': 'Второе шоу', 'title': 'Вышел выпуск второго шоу', 'body': 'Во втором шоу появился очередной выпуск с приглашёнными участниками.'},
    ]})
    assert result == {'status': 'ready', 'count': 2}
    assert bot.read('editorial_imports', {'telegram_digest_parent': True})['_id'] == current['_id']
    assert bot.call(bot.db.editorial_imports.count_documents, {'telegram_digest_parent': True}) == 1
    assert bot.call(bot.db.editorial_imports.count_documents, {'telegram_draft': True}) == 2
    assert bot.read('editorial_imports', {'_id': older['_id']})['status'] == 'pending'
    assert not bot.read('editorial_imports', {'_id': older['_id']}).get('telegram_digest_parent')
    if old_job_state is not None:
        assert bot.read('telegram_news_jobs', {'_id': older['_id']})['state'] == old_job_state
    assert bot.news_count() == 0
