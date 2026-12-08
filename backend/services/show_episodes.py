"""Publication boundary for structured show questions; no video fetching here."""
import hashlib
import json
import re
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from models.show_episode import ARCHIVE_TITLES, EpisodeBatch, EpisodeEdit, PublishEpisode


def now():
    return datetime.now(timezone.utc).isoformat()


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def episode_data(model, **kwargs):
    data = model.model_dump(mode='json', **kwargs)
    # Keep the hashes of already imported packages stable; no migration is needed.
    for question in data.get('questions', []):
        if question.get('reconstruction') is None:
            question.pop('reconstruction', None)
    return data


def reconstruction_confirmed(document, question):
    review = document.get('reconstruction_reviews', {}).get(question.get('id'), {})
    return bool(review.get('confirmed_by') and review.get('confirmed_at')
                and review.get('fingerprint') == fingerprint(question))


def public_questions(document):
    questions = []
    for question in document.get('questions', []):
        reconstruction = question.get('reconstruction')
        if reconstruction and not reconstruction_confirmed(document, question):
            continue
        out = {key: question.get(key) for key in ('id', 'round', 'order', 'text', 'answer',
                                                  'start_seconds', 'end_seconds')}
        if reconstruction:
            out.update(text=question.get('text') or reconstruction['text'], text_kind='reconstruction')
        questions.append(out)
    return questions


def public_episode(document):
    keys = ('archive_key', 'episode_number', 'guest', 'guest_url', 'source_url', 'source_video_id',
            'air_date', 'origin', 'status', 'revision')
    out = {key: document.get(key) for key in keys}
    out['id'] = document['_id']
    out['questions'] = public_questions(document)
    return out


async def get_public_episode(db, episode_id):
    document = await db.show_episodes.find_one({'_id': episode_id, 'status': 'published'})
    if not document:
        raise HTTPException(404, 'Выпуск не найден')
    return public_episode(document)


async def public_archive(db, archive_key, search='', skip=0, limit=20):
    query = {'archive_key': archive_key, 'status': 'published'}
    if search.strip():
        term = search.strip()
        regex = {'$regex': re.escape(term), '$options': 'i'}
        query['$or'] = [{'guest': regex}, {'questions.text': regex}, {'questions.reconstruction.text': regex}]
        if term.isdecimal() and len(term) < 7:
            query['$or'].append({'episode_number': int(term)})
    collection = db.show_episodes
    total = await collection.count_documents(query)
    documents = await collection.find(query, {'legacy_source': 0}).sort([
        ('episode_number', -1), ('_id', 1)]).skip(skip).limit(limit).to_list(limit)
    episodes = []
    for doc in documents:
        questions = public_questions(doc)
        episodes.append({'id': doc['_id'], 'episode_number': doc.get('episode_number'),
                         'guest': doc.get('guest', ''), 'source_url': doc.get('source_url'),
                         'question_count': len(questions),
                         'answer_count': sum(bool(q.get('answer')) for q in questions)})
    return {'archive_key': archive_key, 'title': ARCHIVE_TITLES[archive_key], 'episodes': episodes,
            'total': total, 'skip': skip, 'limit': limit}


def draft_view(doc):
    out = public_episode(doc)
    out['warnings'] = doc.get('warnings', [])
    # Transcript evidence is available to the editor, not to the public archive.
    out['questions'] = doc.get('questions', [])
    out['reconstruction_reviews'] = {q['id']: doc['reconstruction_reviews'][q['id']]
        for q in doc.get('questions', [])
        if q.get('reconstruction') and reconstruction_confirmed(doc, q)}
    return out


async def list_drafts(db, archive_key=None, skip=0, limit=50):
    query = {'status': 'draft'}
    if archive_key:
        query['archive_key'] = archive_key
    total = await db.show_episodes.count_documents(query)
    docs = await db.show_episodes.find(query).sort([('updated_at', -1), ('_id', 1)]).skip(skip).limit(limit).to_list(limit)
    return {'items': [draft_view(doc) for doc in docs], 'total': total, 'skip': skip, 'limit': limit}


async def import_drafts(db, batch: EpisodeBatch, user):
    collection = db.show_episodes
    candidates, unchanged, ids = [], 0, []
    for episode in batch.episodes:
        data = episode_data(episode)
        identifier = str(uuid.uuid5(uuid.NAMESPACE_URL, f'humorpedia:{batch.archive_key}:{episode.source_video_id}'))
        digest = fingerprint(data)
        ids.append(identifier)
        existing = await collection.find_one({'_id': identifier})
        if existing:
            if existing.get('import_hash') != digest:
                raise HTTPException(409, 'Этот источник уже импортирован с другими данными; существующий выпуск сохранён')
            unchanged += 1
            continue
        stamp = now()
        warnings = list(data.pop('warnings', []))
        missing = sum(not q.get('answer') for q in data['questions'])
        if missing:
            warnings.append(f'Не указан ответ: {missing}')
        candidates.append({'_id': identifier, **data, 'archive_key': batch.archive_key,
                           'origin': 'video', 'status': 'draft', 'revision': 1,
                           'import_hash': digest, 'warnings': warnings, 'created_at': stamp,
                           'updated_at': stamp, 'submitted_by': str(user['_id'])})
    created = 0
    for document in candidates:
        try:
            await collection.insert_one(document)
            created += 1
        except DuplicateKeyError:
            existing = await collection.find_one({'_id': document['_id']})
            if not existing or existing.get('import_hash') != document['import_hash']:
                raise HTTPException(409, 'Конфликт параллельного импорта; повторите запрос')
            unchanged += 1
    return {'created': created, 'unchanged': unchanged, 'ids': ids}


async def _changed_or_conflict(collection, episode_id, query, changes):
    result = await collection.find_one_and_update(query, changes, return_document=ReturnDocument.AFTER)
    if not result:
        if not await collection.find_one({'_id': episode_id}, {'_id': 1}):
            raise HTTPException(404, 'Выпуск не найден')
        raise HTTPException(409, 'Выпуск уже изменён или опубликован. Обновите список')
    return draft_view(result)


async def edit_draft(db, episode_id, data: EpisodeEdit, user):
    changes = episode_data(data, exclude={'revision'})
    current = await db.show_episodes.find_one({'_id': episode_id, 'status': 'draft', 'revision': data.revision})
    if current:
        if current.get('archive_key') == 'kontakty' and any(q.get('reconstruction') for q in changes['questions']):
            raise HTTPException(422, 'Реконструкции поддерживаются только для «Громкого вопроса»')
        changes['reconstruction_reviews'] = {
            q['id']: current['reconstruction_reviews'][q['id']] for q in changes['questions']
            if q.get('reconstruction') and reconstruction_confirmed(current, q)}
    if 'guest_url' not in data.model_fields_set:
        changes.pop('guest_url', None)
    changes.update(updated_at=now(), edited_by=str(user['_id']))
    return await _changed_or_conflict(db.show_episodes, episode_id,
        {'_id': episode_id, 'status': 'draft', 'revision': data.revision},
        {'$set': changes, '$inc': {'revision': 1}})


async def publish_draft(db, episode_id, data: PublishEpisode, user):
    current = await db.show_episodes.find_one({'_id': episode_id, 'status': 'draft', 'revision': data.revision})
    if current and any(q.get('reconstruction') and not reconstruction_confirmed(current, q)
                       for q in current.get('questions', [])):
        raise HTTPException(422, 'Сначала отдельно подтвердите все реконструкции вопросов')
    return await _changed_or_conflict(db.show_episodes, episode_id,
        {'_id': episode_id, 'status': 'draft', 'revision': data.revision},
        {'$set': {'status': 'published', 'published_at': now(), 'updated_at': now(),
                  'reviewed_by': str(user['_id'])}, '$inc': {'revision': 1}})


async def confirm_reconstruction(db, episode_id, question_id, data: PublishEpisode, user):
    current = await db.show_episodes.find_one({'_id': episode_id, 'status': 'draft', 'revision': data.revision})
    if not current:
        if not await db.show_episodes.find_one({'_id': episode_id}, {'_id': 1}):
            raise HTTPException(404, 'Выпуск не найден')
        raise HTTPException(409, 'Выпуск уже изменён или опубликован. Обновите список')
    question = next((q for q in current.get('questions', []) if q.get('id') == question_id), None)
    if not question or not question.get('reconstruction'):
        raise HTTPException(422, 'Реконструкция вопроса не найдена')
    stamp = now()
    reviews = dict(current.get('reconstruction_reviews', {}))
    reviews[question_id] = {'fingerprint': fingerprint(question), 'confirmed_at': stamp,
                            'confirmed_by': str(user['_id'])}
    return await _changed_or_conflict(db.show_episodes, episode_id,
        {'_id': episode_id, 'status': 'draft', 'revision': data.revision},
        {'$set': {'reconstruction_reviews': reviews, 'updated_at': stamp,
                  'edited_by': str(user['_id'])}, '$inc': {'revision': 1}})
