import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import FastAPI, HTTPException, Response
from fastapi.testclient import TestClient
from pydantic import ValidationError
from starlette.requests import Request

import routes.correction_suggestions as suggestion_routes
from models.correction_suggestion import CorrectionSuggestionCreate, CorrectionSuggestionReview


def _request():
    return Request({"type": "http", "method": "POST", "path": "/api/correction-suggestions", "headers": []})


def _payload(**overrides):
    data = {
        "page_title": "Александр Гудков",
        "page_path": "/people/aleksandr-gudkov",
        "section": "Биография / основной текст",
        "message": "Исправьте год участия в команде.",
        "consent_accepted": True,
        "consent_version": "2026-11-17-local",
    }
    data.update(overrides)
    return CorrectionSuggestionCreate(**data)


def test_suggestion_accepts_plain_text_and_optional_email(monkeypatch):
    collection = SimpleNamespace(insert_one=AsyncMock())
    monkeypatch.setattr(
        suggestion_routes,
        "get_db",
        AsyncMock(return_value=SimpleNamespace(correction_suggestions=collection)),
    )

    result = asyncio.run(suggestion_routes.create_correction_suggestion(
        _payload(email="reader@example.com", source="https://example.com/source"),
        _request(),
    ))

    assert result["accepted"] is True
    inserted = collection.insert_one.await_args.args[0]
    assert inserted["status"] == "new"
    assert inserted["email"] == "reader@example.com"
    assert inserted["message"] == "Исправьте год участия в команде."
    assert inserted["consent_version"] == "2026-11-17-local"
    assert inserted["consent_accepted_at"] == inserted["created_at"]
    assert datetime.fromisoformat(inserted["consent_accepted_at"]).utcoffset() == timedelta(0)
    assert "expires_at" not in inserted
    assert "sender_name" not in inserted


@pytest.mark.parametrize(("sender_name", "expected"), [
    ("  Анна Иванова  ", "Анна Иванова"),
    ("  ", None),
])
def test_contact_message_preserves_sender_name_only_when_present(monkeypatch, sender_name, expected):
    collection = SimpleNamespace(insert_one=AsyncMock())
    monkeypatch.setattr(
        suggestion_routes,
        "get_db",
        AsyncMock(return_value=SimpleNamespace(correction_suggestions=collection)),
    )

    result = asyncio.run(suggestion_routes.create_correction_suggestion(
        _payload(
            page_path="/contacts", page_title="Контакты", section="Сотрудничество",
            message="Хочу обсудить совместный проект.", email="reader@example.com", sender_name=sender_name,
        ),
        _request(),
    ))

    inserted = collection.insert_one.await_args.args[0]
    assert result == {"accepted": True, "id": inserted["_id"]}
    assert inserted["section"] == "Сотрудничество" and inserted["status"] == "new"
    assert inserted.get("sender_name") == expected
    assert ("sender_name" in inserted) == (expected is not None)


def test_sender_name_has_a_120_character_limit_after_trimming():
    assert _payload(sender_name=f" {'А' * 120} ").sender_name == "А" * 120
    with pytest.raises(ValidationError):
        _payload(sender_name="А" * 121)


def test_honeypot_is_accepted_without_storage(monkeypatch):
    collection = SimpleNamespace(insert_one=AsyncMock())
    monkeypatch.setattr(
        suggestion_routes,
        "get_db",
        AsyncMock(return_value=SimpleNamespace(correction_suggestions=collection)),
    )

    result = asyncio.run(suggestion_routes.create_correction_suggestion(
        _payload(website="spam.example"), _request()
    ))

    assert result == {"accepted": True}
    collection.insert_one.assert_not_awaited()


@pytest.mark.parametrize("page_path", [
    "https://evil.example/page", "//evil.example/page", "/\\evil.example/page", "/\t\\evil.example/page",
])
def test_external_page_path_is_rejected(page_path):
    with pytest.raises(ValidationError):
        _payload(page_path=page_path)


def test_root_relative_page_path_retains_query_and_fragment():
    page_path = "/search?q=одно\\два#параметры"
    assert _payload(page_path=page_path).page_path == page_path


@pytest.mark.parametrize("consent", [
    {},
    {"consent_accepted": True},
    {"consent_version": "2026-11-17-local"},
    {"consent_accepted": False, "consent_version": "2026-11-17-local"},
    {"consent_accepted": "true", "consent_version": "2026-11-17-local"},
    {"consent_accepted": 1, "consent_version": "2026-11-17-local"},
    {"consent_accepted": True, "consent_version": "old-version"},
])
def test_post_rejects_invalid_consent_without_returning_submitted_data(monkeypatch, consent):
    get_db = AsyncMock()
    monkeypatch.setattr(suggestion_routes, "get_db", get_db)
    monkeypatch.setattr(suggestion_routes.limiter, "enabled", False)
    app = FastAPI()
    app.include_router(suggestion_routes.router, prefix="/api")
    with TestClient(app) as client:
        response = client.post("/api/correction-suggestions", json={
            "page_title": "Контакты",
            "page_path": "/contacts",
            "section": "Частный вопрос",
            "message": "Частное сообщение читателя",
            "email": "private@example.com",
            **consent,
        })

    assert response.status_code == 422
    assert "Частное сообщение читателя" not in response.text
    assert "private@example.com" not in response.text
    get_db.assert_not_awaited()


@pytest.mark.parametrize("next_status", ["in_review", "fixed", "rejected"])
def test_editor_sets_expiry_atomically_only_when_closing(monkeypatch, next_status):
    collection = SimpleNamespace(
        update_one=AsyncMock(return_value=SimpleNamespace(matched_count=1)),
        find_one=AsyncMock(),
    )
    monkeypatch.setattr(
        suggestion_routes,
        "get_db",
        AsyncMock(return_value=SimpleNamespace(correction_suggestions=collection)),
    )

    result = asyncio.run(suggestion_routes.review_correction_suggestion(
        "suggestion-1",
        CorrectionSuggestionReview(status=next_status, admin_comment="Проверено в редакции."),
        user={"_id": "editor-1"},
    ))

    assert result == {"id": "suggestion-1", "status": next_status}
    changes = collection.update_one.await_args.args[1]["$set"]
    assert changes["reviewed_by"] == "editor-1"
    assert changes["admin_comment"] == "Проверено в редакции."
    if next_status == "in_review":
        assert "expires_at" not in changes
    else:
        assert isinstance(changes["expires_at"], datetime)
        closed_at = datetime.fromisoformat(changes["reviewed_at"])
        assert changes["expires_at"] == closed_at + timedelta(days=13)
        assert collection.update_one.await_args.args[0] == {
            "_id": "suggestion-1", "status": {"$in": ["new", "in_review"]},
        }


class FrozenDateTime(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime(2026, 11, 17, 11, 0, 0, 500000, tzinfo=timezone.utc)


def test_retention_queue_filters_in_mongo_and_shows_oldest_first(monkeypatch):
    item = {"_id": "due", "status": "new", "created_at": "2026-08-19T11:00:00.500000+00:00"}
    cursor = Mock()
    cursor.sort.return_value = cursor.skip.return_value = cursor.limit.return_value = cursor
    cursor.to_list = AsyncMock(return_value=[item])
    collection = SimpleNamespace(count_documents=AsyncMock(return_value=1), find=Mock(return_value=cursor))
    monkeypatch.setattr(suggestion_routes, "get_db", AsyncMock(return_value=SimpleNamespace(correction_suggestions=collection)))
    monkeypatch.setattr(suggestion_routes, "datetime", FrozenDateTime)

    result = asyncio.run(suggestion_routes.list_correction_suggestions(
        Response(), status_filter=None, retention_due=True, skip=0, limit=20,
    ))

    assert result["items"][0]["retention_due"] is True
    expected_query = {
        "status": {"$in": ["new", "in_review"]},
        "created_at": {"$lte": "2026-08-19T11:00:00.500000+00:00"},
        "retention_checked_at": None,
    }
    collection.count_documents.assert_awaited_once_with(expected_query)
    collection.find.assert_called_once_with(expected_query)
    cursor.sort.assert_called_once_with("created_at", 1)


def test_editor_marks_overdue_open_suggestion_without_changing_status(monkeypatch):
    collection = SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(matched_count=1)))
    monkeypatch.setattr(suggestion_routes, "get_db", AsyncMock(return_value=SimpleNamespace(correction_suggestions=collection)))
    monkeypatch.setattr(suggestion_routes, "datetime", FrozenDateTime)

    result = asyncio.run(suggestion_routes.mark_retention_checked("due", user={"_id": "editor-1"}))

    assert result["id"] == "due"
    query, update = collection.update_one.await_args.args
    assert query == {
        "_id": "due",
        "status": {"$in": ["new", "in_review"]},
        "created_at": {"$lte": "2026-08-19T11:00:00.500000+00:00"},
        "retention_checked_at": None,
    }
    assert update["$set"]["retention_checked_at"] == "2026-11-17T11:00:00.500000+00:00"
    assert update["$set"]["retention_checked_by"] == "editor-1"
    assert "status" not in update["$set"]
    assert "expires_at" not in update["$set"]


@pytest.mark.parametrize(("existing", "expected"), [(None, 404), ({"_id": "due"}, 409)])
def test_ineligible_retention_check_cannot_modify_a_suggestion(monkeypatch, existing, expected):
    collection = SimpleNamespace(
        update_one=AsyncMock(return_value=SimpleNamespace(matched_count=0)),
        find_one=AsyncMock(return_value=existing),
    )
    monkeypatch.setattr(suggestion_routes, "get_db", AsyncMock(return_value=SimpleNamespace(correction_suggestions=collection)))

    with pytest.raises(HTTPException) as exc:
        asyncio.run(suggestion_routes.mark_retention_checked("due", user={"_id": "editor-1"}))

    assert exc.value.status_code == expected
