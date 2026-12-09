"""Optional profile photos survive normal API writes and legacy documents."""

from copy import deepcopy
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from models.content import Person, Team
from test_content_commands import FakeCollection, FakeDB


PHOTOS = [
    {"url": "/media/second.jpg", "alt": "Второе фото", "caption": "Подпись", "thumbnail": "/media/second-thumb.jpg"},
    {"url": "/media/third.jpg", "alt": None, "caption": None, "thumbnail": None},
]


class Collection(FakeCollection):
    async def find_one(self, query, projection=None):
        # Match the OR lookup and Mongo's implicit _id projection used by the routes.
        if "$or" in query:
            for branch in query["$or"]:
                found = await self.find_one({**{k: v for k, v in query.items() if k != "$or"}, **branch}, projection)
                if found is not None:
                    return found
            return None
        return await super().find_one(query, {"_id": 1, **projection} if projection else None)


@pytest.fixture
def profile_api(monkeypatch):
    from routes import content_people, content_teams
    from services import content_commands, crud, memberships, tags
    from utils.auth import require_editor_on_write

    db = FakeDB(people=Collection(), teams=Collection(), shows=Collection([
        {"_id": "show-1", "slug": "show", "full_path": "show", "title": "Шоу"},
    ]))
    for module in (content_people, content_teams, crud, tags):
        monkeypatch.setattr(module, "get_db", AsyncMock(return_value=db))
    monkeypatch.setattr(content_commands, "link_person_everywhere", AsyncMock())
    monkeypatch.setattr(memberships, "import_team_rosters", AsyncMock())
    monkeypatch.setattr(content_teams, "_run_team_self_healing", AsyncMock())
    monkeypatch.setattr(content_teams.cache_service, "get_team", lambda _key: None)
    monkeypatch.setattr(content_teams.LinkResolver, "resolve_document", AsyncMock())
    monkeypatch.setattr(content_people, "decorate_document", AsyncMock())
    app = FastAPI()
    app.dependency_overrides[require_editor_on_write] = lambda: None
    app.include_router(content_people.router, prefix="/api")
    app.include_router(content_teams.router, prefix="/api")
    with TestClient(app) as client:
        yield client, db


def payload(kind, **fields):
    return {"title": "Профиль", "slug": "profile", "full_name" if kind == "people" else "name": "Профиль", **fields}


@pytest.mark.parametrize("kind,cover", [("people", "photo"), ("teams", "logo")])
def test_create_and_read_keep_main_cover_and_two_extra_photos(profile_api, kind, cover):
    client, db = profile_api
    response = client.post(f"/api/content/{kind}", json=payload(kind, **{
        cover: {"url": "/media/main.jpg"}, "additional_photos": PHOTOS,
    }))
    assert response.status_code == 200, response.text
    stored = getattr(db, kind).documents[0]
    assert stored[cover]["url"] == "/media/main.jpg"
    assert stored["additional_photos"] == PHOTOS
    read = client.get(f"/api/content/{kind}/{response.json()['id']}")
    assert read.status_code == 200, read.text
    assert read.json()["additional_photos"] == PHOTOS


@pytest.mark.parametrize("kind", ["people", "teams"])
@pytest.mark.parametrize("method", ["post", "put"])
def test_api_rejects_more_than_two_extra_photos(profile_api, kind, method):
    client, _db = profile_api
    path = f"/api/content/{kind}" + ("/existing" if method == "put" else "")
    response = getattr(client, method)(path, json=payload(kind, additional_photos=[*PHOTOS, PHOTOS[0]]))
    assert response.status_code == 422
    assert any(error["loc"] == ["body", "additional_photos"] for error in response.json()["detail"])


@pytest.mark.parametrize("kind", ["people", "teams"])
@pytest.mark.parametrize("legacy", [False, True])
def test_update_preserves_omitted_photos_replaces_and_explicitly_clears(profile_api, kind, legacy):
    client, db = profile_api
    stored = {"_id": "existing", "primary_tag": "Профиль", **payload(kind)}
    if not legacy:
        stored["additional_photos"] = deepcopy(PHOTOS)
    getattr(db, kind).documents.append(stored)
    path = f"/api/content/{kind}/existing"
    assert client.put(path, json={"title": "Профиль обновлён"}).status_code == 200
    assert stored.get("additional_photos") == (None if legacy else PHOTOS)
    assert client.put(path, json={"additional_photos": [PHOTOS[0]]}).status_code == 200
    assert stored["additional_photos"] == [PHOTOS[0]]
    assert client.put(path, json={"additional_photos": []}).status_code == 200
    assert stored["additional_photos"] == []


@pytest.mark.parametrize("model,identity", [(Person, {"full_name": "Человек"}), (Team, {"name": "Команда"})])
def test_legacy_profile_models_need_no_photos_field(model, identity):
    profile = model(title="Профиль", slug="profile", **identity)
    assert profile.additional_photos == []


def test_show_team_create_rejects_extra_photos_before_inserting(profile_api):
    client, db = profile_api
    response = client.post("/api/content/teams", json=payload("teams", show_id="show-1", additional_photos=PHOTOS))
    assert response.status_code == 400
    assert db.teams.documents == []


@pytest.mark.parametrize("current_show,submitted_show", [("show-1", None), (None, "show-1")])
def test_show_team_update_rejects_nonempty_photos_without_partial_writes(profile_api, current_show, submitted_show):
    client, db = profile_api
    stored = {"_id": "existing", "show_id": current_show, "primary_tag": "Профиль", **payload("teams")}
    db.teams.documents.append(stored)
    before = deepcopy(stored)
    update = {"additional_photos": PHOTOS}
    if submitted_show:
        update["show_id"] = submitted_show
    response = client.put("/api/content/teams/existing", json=update)
    assert response.status_code == 400
    assert stored == before


def test_team_can_move_to_show_and_back_without_losing_omitted_photos(profile_api):
    client, db = profile_api
    stored = {"_id": "existing", "primary_tag": "Профиль", "additional_photos": deepcopy(PHOTOS), **payload("teams")}
    db.teams.documents.append(stored)
    path = "/api/content/teams/existing"
    assert client.put(path, json={"show_id": "show-1"}).status_code == 200
    assert stored["show_id"] == "show-1" and stored["additional_photos"] == PHOTOS
    assert client.put(path, json={"title": "Команда шоу"}).status_code == 200
    assert stored["additional_photos"] == PHOTOS
    assert client.put(path, json={"show_id": "", "additional_photos": [PHOTOS[0]]}).status_code == 200
    assert stored["show_id"] is None and stored["additional_photos"] == [PHOTOS[0]]


def test_show_team_can_explicitly_clear_retained_photos(profile_api):
    client, db = profile_api
    stored = {"_id": "existing", "show_id": "show-1", "primary_tag": "Профиль", "additional_photos": deepcopy(PHOTOS), **payload("teams")}
    db.teams.documents.append(stored)
    response = client.put("/api/content/teams/existing", json={"additional_photos": []})
    assert response.status_code == 200
    assert stored["show_id"] == "show-1" and stored["additional_photos"] == []
