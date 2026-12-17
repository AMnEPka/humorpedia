"""Приватная очередь изменений для главной. Публикация требует отдельного решения редактора."""
from datetime import datetime, timedelta, timezone
from bson import ObjectId
import hashlib
import json
import logging
import re
import uuid
from urllib.parse import quote

from fastapi import HTTPException
from services.html_text import plain_text, normalize_person_rich_text

COLLECTION = "homepage_update_candidates"
KINDS = {"person": "people", "team": "teams", "show": "shows", "kvn": "kvn"}
LABELS = {"person": "Человек", "team": "Команда КВН", "show": "Шоу", "kvn": "КВН"}
_LABELS = {"title": "Название", "name": "Название", "full_name": "Полное имя", "description": "Описание", "content": "Текст", "intro_text": "Вступление", "facts": "Факты", "photo": "Фотография", "logo": "Эмблема", "poster": "Обложка", "additional_photos": "Фотографии", "season_data": "Участники и результаты сезона", "roster": "Состав команды", "bio.birth_date": "Дата рождения", "bio.death_date": "Дата смерти", "bio.occupation": "Деятельность"}
_IGNORED = {"id", "_id", "_canonical_id", "created_at", "updated_at", "slug", "full_path", "order", "source", "source_id", "team_id", "person_id", "resolved", "link_status", "thumbnail", "width", "height", "size", "mime_type", "filename", "prev_season", "next_season"}
_SYSTEM_MODULES = {"rating_widget", "comments", "related_articles", "related_news", "tags_cloud", "social_links", "poster_photo", "facts_table", "games_list", "team_games"}
logger = logging.getLogger(__name__)


def _date(value):
    try:
        result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return result if result.tzinfo else result.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        raise HTTPException(422, "Укажите дату содержательной правки")


def _hash(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":")).encode()).hexdigest()


def _text(value):
    return plain_text(normalize_person_rich_text(value))


def _semantic(value):
    if isinstance(value, dict):
        return {key: normalized for key, item in sorted(value.items()) if key not in _IGNORED and not key.startswith("_") and (normalized := _semantic(item)) not in (None, "", [], {})}
    if isinstance(value, list):
        return [normalized for item in value if (normalized := _semantic(item)) not in (None, "", [], {})]
    if isinstance(value, str):
        return _text(value)
    return value


def snapshot(kind, page):
    if not page:
        return {}
    result = {}
    modules = page.get("modules") or []
    visible = [module for module in modules if module.get("visible", True)]
    for key in _LABELS:
        if key == "roster":
            continue
        if key == "facts" and modules and kind in {"person", "team"} and not any(module.get("type") == "facts_table" for module in visible):
            continue
        if key == "photo" and modules and kind == "person" and not any(module.get("type") == "poster_photo" for module in visible):
            continue
        if key == "season_data" and page.get("page_format") == "modules":
            continue
        value = _semantic((page.get("bio") or {}).get(key.split(".", 1)[1]) if key.startswith("bio.") else page.get(key))
        if key in {"bio.birth_date", "bio.death_date"} and isinstance(value, str):
            try:
                value = datetime.fromisoformat(value.replace("Z", "+00:00")).date().isoformat()
            except ValueError:
                pass
        if value not in (None, "", {}, []):
            result[key] = value
    for index, module in enumerate(visible):
        if module.get("type") in _SYSTEM_MODULES:
            continue
        data = module.get("data") or {}
        title = _text(data.get("title") or module.get("title") or "Раздел")
        content = _semantic({key: value for key, value in data.items() if key not in {"title", "collapsed", "default_open"}})
        if content:
            identity = str(module.get("id") or f"{module.get('type')}:{index}")
            result["module:" + identity] = {"title": title, "content": content}
    return result


def _display(value):
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        if "content" in value:
            return _display(value["content"])
        labels = {"total": "баллы", "place": "место", "scores": "оценки", "results": "результаты", "teams": "команды", "name": "название"}
        return "; ".join(f"{labels.get(key, key)}: {_display(item)}" for key, item in value.items())
    if isinstance(value, list):
        return "; ".join(_display(item) for item in value)
    return str(value) if value is not None else ""


def _excerpt(value, other):
    text, reference = _display(value), _display(other)
    prefix = 0
    for left, right in zip(text, reference):
        if left != right:
            break
        prefix += 1
    start = max(0, prefix - 45)
    return ("…" if start else "") + text[start:start + 160] + ("…" if len(text) > start + 160 else "")


def _season_changes(before, after):
    before, after = before or {}, after or {}
    changes = []
    def append(label, old, new, suggestion):
        if old != new:
            changes.append({"field": "season_data", "label": label, "before": _excerpt(old, new), "after": _excerpt(new, old), "suggestion": suggestion[:140]})
    for key in ("all_teams", "teams", "late_joined_teams"):
        append("Участники сезона", before.get(key), after.get(key), "Обновлён список участников сезона")
    append("Победители сезона", before.get("winners"), after.get("winners"), "Уточнены победители сезона")
    def games(data):
        return {f"{stage.get('name') or index}: {game.get('name') or number + 1}": game
                for index, stage in enumerate(data.get("stages") or []) for number, game in enumerate(stage.get("games") or [])}
    old_games, new_games = games(before), games(after)
    for label in sorted(set(old_games) | set(new_games)):
        old, new = old_games.get(label), new_games.get(label)
        reason = f"Добавлена игра «{label}»" if old is None else f"Убрана игра «{label}»" if new is None else f"Обновлены данные игры «{label}»"
        append(label, old, new, reason)
    def stage_details(data):
        return {stage.get("name") or str(index): {key: value for key, value in stage.items() if key != "games"} for index, stage in enumerate(data.get("stages") or [])}
    old_stages, new_stages = stage_details(before), stage_details(after)
    for label in sorted(set(old_stages) | set(new_stages)):
        append(label, old_stages.get(label), new_stages.get(label), f"Обновлены сведения об этапе «{label}»")
    remainder_old = {key: value for key, value in before.items() if key not in {"stages", "all_teams", "teams", "late_joined_teams", "winners"}}
    remainder_new = {key: value for key, value in after.items() if key not in {"stages", "all_teams", "teams", "late_joined_teams", "winners"}}
    append("Сведения о сезоне", remainder_old, remainder_new, "Обновлены сведения о сезоне")
    if before != after and not changes:
        append("Этапы сезона", before.get("stages"), after.get("stages"), "Обновлены сведения об этапах сезона")
    return changes


def differences(before, after):
    changes = []
    for key in sorted(set(before) | set(after)):
        old, new = before.get(key), after.get(key)
        if old == new:
            continue
        if key == "season_data":
            changes.extend(_season_changes(old, new))
            continue
        module = key.startswith("module:")
        title = (new or old or {}).get("title", "Раздел") if module else _LABELS.get(key, key)
        if module:
            reason = f"Добавлен раздел «{title}»" if old is None else f"Обновлён раздел «{title}»" if new else f"Убран раздел «{title}»"
        else:
            reason = {"photo": "Обновлена фотография", "logo": "Обновлена эмблема", "poster": "Обновлена обложка", "roster": "Обновлён состав команды", "season_data": "Обновлены участники и результаты сезона"}.get(key, f"Обновлено: {title.lower()}")
        changes.append({"field": key, "label": title, "before": _excerpt(old, new), "after": _excerpt(new, old), "suggestion": reason[:140]})
    return changes[:12]


async def _page(db, kind, page_id):
    if kind not in KINDS:
        raise HTTPException(422, "Неизвестный тип страницы")
    identities = [page_id]
    if isinstance(page_id, str) and ObjectId.is_valid(page_id):
        identities.append(ObjectId(page_id))
    query = {"$or": [{"_id": {"$in": identities}}, {"id": page_id}]} if kind == "kvn" else {"_id": {"$in": identities}}
    return await db[KINDS[kind]].find_one(query)


async def _published(db, kind, page):
    if not page or page.get("status") != "published" or not page.get("slug") or kind == "team" and page.get("show_id"):
        return False
    parent_id = page.get("parent_id") if kind in {"show", "kvn"} else None
    seen = set()
    while parent_id:
        if str(parent_id) in seen or len(seen) >= 8:
            return False
        seen.add(str(parent_id))
        parent = await _page(db, kind, parent_id)
        if not parent or parent.get("status") != "published":
            return False
        parent_id = parent.get("parent_id")
    return True


def _path(kind, page):
    path = str(page.get("full_path") or page.get("slug") or "").strip("/")
    if kind == "kvn":
        return "/" + quote(path, safe="/-_")
    return {"person": "/people/", "team": "/kvn/teams/", "show": "/shows/"}[kind] + quote(path if kind == "show" else page["slug"], safe="/-_")


async def _roster(db, page_id):
    rows = await db.memberships.find({"team_id": page_id}, {"_id": 0}).to_list(2000)
    fields = ("person_id", "person_name", "roles", "from_year", "to_year", "status", "note")
    return sorted([{key: _semantic(row.get(key)) for key in fields if row.get(key) is not None} for row in rows], key=lambda row: json.dumps(row, ensure_ascii=False, sort_keys=True))


async def _current_hash(db, row, page):
    if row.get("scope") == "roster":
        return _hash(await _roster(db, str(page["_id"])))
    return _hash(snapshot(row["kind"], page))


async def _insert(db, row):
    await db[COLLECTION].update_one({"_id": row["_id"]}, {"$setOnInsert": row}, upsert=True)
    return await db[COLLECTION].find_one({"_id": row["_id"]})


async def record_change(db, kind, before, after, *, source="admin", changed_at=None):
    """Вызывается только после успешной содержательной ручной записи. Ошибка журнала не ломает сохранение."""
    try:
        if kind not in KINDS or not after or after.get("status") != "published" or kind == "team" and after.get("show_id"):
            return None
        old, new = snapshot(kind, before), snapshot(kind, after)
        changes = differences(old, new)
        publication = not before or before.get("status") != "published"
        if publication:
            changes.insert(0, {"field": "publication", "label": "Публикация", "before": "", "after": _text(after.get("title") or after.get("name") or after.get("slug")), "suggestion": "Добавлена страница" if not before else "Страница опубликована"})
        if not changes:
            return None
        at = _date(changed_at or after.get("updated_at") or datetime.now(timezone.utc).isoformat()).astimezone(timezone.utc).isoformat()
        page_id = str(after["_id"])
        identity = _hash([kind, page_id, source, at, (before or {}).get("status"), after.get("status"), publication, old, new])
        return await _insert(db, {"_id": identity, "kind": kind, "page_id": page_id, "scope": "page", "source": source,
            "changed_at": at, "created_at": datetime.now(timezone.utc).isoformat(), "status": "pending", "revision": uuid.uuid4().hex,
            "fingerprint": _hash(new), "changes": changes, "reason": changes[0]["suggestion"]})
    except Exception:
        logger.exception("Не удалось добавить предложение для главной: %s", kind)
        return None


async def record_saved_page(db, kind, page_id, before=None, *, source="admin"):
    try:
        return await record_change(db, kind, before, await _page(db, kind, page_id), source=source)
    except Exception:
        logger.exception("Не удалось прочитать сохранённую страницу для главной: %s", kind)
        return None


async def record_roster_change(db, team_id, before):
    if before is None:
        return None
    try:
        page = await _page(db, "team", team_id)
        after = await _roster(db, team_id)
        if before is None or not page or page.get("status") != "published" or page.get("show_id") or before == after:
            return None
        at = datetime.now(timezone.utc).isoformat()
        changes = differences({"roster": before}, {"roster": after})
        return await _insert(db, {"_id": _hash(["roster", team_id, at, before, after]), "kind": "team", "page_id": team_id, "scope": "roster", "source": "admin_membership",
            "changed_at": at, "created_at": at, "status": "pending", "revision": uuid.uuid4().hex, "fingerprint": _hash(after), "changes": changes, "reason": "Обновлён состав команды"})
    except Exception:
        logger.exception("Не удалось добавить изменение состава для главной")
        return None


async def create_manual_candidate(db, *, kind, reason, slug=None, page_id=None, changed_at=None, source_key=None):
    if kind not in KINDS:
        raise HTTPException(422, "Неизвестный тип страницы")
    if page_id:
        page = await _page(db, kind, page_id)
    else:
        query = {"full_path": str(slug).strip("/")} if "/" in str(slug or "") else {"slug": slug}
        pages = await db[KINDS[kind]].find(query).limit(2).to_list(2)
        if len(pages) != 1:
            raise HTTPException(422, "Укажите однозначный адрес или ID страницы")
        page = pages[0]
    if not await _published(db, kind, page):
        raise HTTPException(422, "Для главной нужна опубликованная страница")
    text = _text(reason)
    if not 3 <= len(text) <= 140:
        raise HTTPException(422, "Подпись должна содержать от 3 до 140 символов")
    at = _date(changed_at or datetime.now(timezone.utc).isoformat()).astimezone(timezone.utc)
    if at > datetime.now(timezone.utc):
        raise HTTPException(422, "Дата правки не может быть в будущем")
    page_id = str(page["_id"])
    identity = _hash(["manual", source_key]) if source_key else _hash(["manual", kind, page_id, at.isoformat(), text])
    row = {"_id": identity, "kind": kind, "page_id": page_id, "scope": "page", "source": "manual", "source_key": source_key,
        "changed_at": at.isoformat(), "created_at": datetime.now(timezone.utc).isoformat(), "status": "pending", "revision": uuid.uuid4().hex,
        "fingerprint": _hash(snapshot(kind, page)), "changes": [], "reason": text}
    existing = await db[COLLECTION].find_one({"_id": identity})
    if existing and any(existing.get(key) != row.get(key) for key in ("kind", "page_id", "changed_at")):
        raise HTTPException(409, "Ключ импорта уже относится к другой правке")
    return await _insert(db, row)


async def decide(db, candidate_id, *, expected_revision, decision, reason=None, actor="editor"):
    row = await db[COLLECTION].find_one({"_id": candidate_id})
    if not row or row.get("revision") != expected_revision:
        raise HTTPException(409, "Предложение изменилось. Обновите список")
    if decision == "approve":
        page = await _page(db, row["kind"], row["page_id"])
        if not await _published(db, row["kind"], page) or await _current_hash(db, row, page) != row["fingerprint"]:
            raise HTTPException(409, "Страница изменилась или снята с публикации. Подготовьте новое предложение")
        text = _text(reason or row.get("reason"))
        if not 3 <= len(text) <= 140:
            raise HTTPException(422, "Подпись должна содержать от 3 до 140 символов")
    elif decision == "hide":
        text = row.get("reason", "")
    else:
        raise HTTPException(422, "Выберите подтверждение или скрытие")
    update = {"status": "approved" if decision == "approve" else "hidden", "reason": text, "revision": uuid.uuid4().hex,
              "decided_at": datetime.now(timezone.utc).isoformat(), "decided_by": str(actor)}
    result = await db[COLLECTION].update_one({"_id": candidate_id, "revision": expected_revision}, {"$set": update})
    if not result.matched_count:
        raise HTTPException(409, "Предложение уже изменилось. Обновите список")
    return {**row, **update}


async def editor_list(db, status="pending", limit=60):
    query = {} if status == "all" else {"status": status}
    rows = await db[COLLECTION].find(query).sort([("changed_at", -1), ("_id", 1)]).limit(limit).to_list(limit)
    result = []
    for row in rows:
        page = await _page(db, row["kind"], row["page_id"])
        current = bool(await _published(db, row["kind"], page) and await _current_hash(db, row, page) == row.get("fingerprint"))
        result.append({"id": row["_id"], "kind": row["kind"], "title": (page or {}).get("title") or (page or {}).get("name") or "Страница недоступна",
            "path": _path(row["kind"], page) if page and page.get("slug") else None, "at": row["changed_at"], "status": row["status"],
            "reason": row.get("reason", ""), "changes": row.get("changes", []), "revision": row["revision"], "current": current})
    return result


async def public_updates(db):
    now = datetime.now(timezone.utc)
    query = {"status": "approved", "changed_at": {"$gte": (now - timedelta(days=30)).isoformat(), "$lte": now.isoformat()}}
    rows = await db[COLLECTION].find(query).sort([("changed_at", -1), ("_id", 1)]).to_list(None)
    result, seen = [], set()
    for row in rows:
        identity = (row["kind"], row["page_id"])
        if identity in seen:
            continue
        page = await _page(db, row["kind"], row["page_id"])
        if not await _published(db, row["kind"], page):
            continue
        result.append({"title": page.get("title") or page.get("name") or page["slug"], "kind": LABELS[row["kind"]],
                       "path": _path(row["kind"], page), "at": row["changed_at"], "reason": row["reason"]})
        seen.add(identity)
        if len(result) == 4:
            break
    return result


async def options(db, kind, query):
    if kind not in KINDS or len(query.strip()) < 2:
        return []
    pattern = {"$regex": re.escape(query.strip()), "$options": "i"}
    filters = {"status": "published", "$or": [{key: pattern} for key in ("title", "name", "slug", "full_path")]}
    if kind == "team":
        filters["show_id"] = {"$in": [None, ""]}
    rows = await db[KINDS[kind]].find(filters, {"_id": 1, "id": 1, "title": 1, "name": 1, "slug": 1, "full_path": 1, "parent_id": 1, "status": 1, "show_id": 1}).limit(20).to_list(20)
    return [{"id": str(row["_id"]), "title": row.get("title") or row.get("name") or row["slug"], "path": _path(kind, row)} for row in rows if await _published(db, kind, row)]


async def roster_before(db, team_id):
    try:
        return await _roster(db, team_id)
    except Exception:
        logger.exception("Не удалось прочитать состав перед ручной правкой")
        return None
