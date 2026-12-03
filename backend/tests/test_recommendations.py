import asyncio
import re

from bson import ObjectId
import pytest
from pydantic import ValidationError

from models.recommendation import DEFAULT_RECOMMENDATION_TYPES, RecommendationSettings
from services.recommendations import (
    daily_order,
    get_recommendation_settings,
    public_item,
    rank_candidates,
    recommendations_for,
    save_recommendation_settings,
    source_internal_urls,
    recommendation_settings_view,
    search_recommendation_pages,
)


def _field_value(document, parts):
    if not parts:
        return document, True
    if isinstance(document, list):
        values = [_field_value(item, parts) for item in document]
        return [value for value, exists in values if exists], any(exists for _, exists in values)
    if not isinstance(document, dict) or parts[0] not in document:
        return None, False
    return _field_value(document[parts[0]], parts[1:])


def _matches(document, query):
    for key, expected in query.items():
        if key == "$or":
            if not any(_matches(document, clause) for clause in expected):
                return False
            continue
        if key == "$and":
            if not all(_matches(document, clause) for clause in expected):
                return False
            continue
        if key == "$nor":
            if any(_matches(document, clause) for clause in expected):
                return False
            continue
        actual, exists = _field_value(document, key.split("."))
        if isinstance(expected, dict):
            if "$exists" in expected and exists != expected["$exists"]:
                return False
            if "$gt" in expected and (not isinstance(actual, (int, float)) or actual <= expected["$gt"]):
                return False
            if "$ne" in expected and actual == expected["$ne"]:
                return False
            if "$in" in expected:
                actual_values = actual if isinstance(actual, list) else [actual]
                if not any(value in expected["$in"] for value in actual_values):
                    return False
            if "$nin" in expected and actual in expected["$nin"]:
                return False
            if "$regex" in expected:
                values = actual if isinstance(actual, list) else [actual]
                if not any(re.search(expected["$regex"], str(value or ""), re.I) for value in values):
                    return False
        elif isinstance(actual, list) and expected not in actual:
            return False
        elif not isinstance(actual, list) and actual != expected:
            return False
    return True


class _Cursor:
    def __init__(self, items):
        self.items = items

    async def to_list(self, _limit):
        items = self.items if _limit is None else self.items[:_limit]
        return [dict(item) for item in items]

    def sort(self, _fields):
        return self

    def limit(self, limit):
        self.items = self.items[:limit]
        return self


class _Collection:
    def __init__(self, docs=None):
        self.docs = [dict(item) for item in (docs or [])]

    async def find_one(self, query, *_args, **_kwargs):
        return next((dict(doc) for doc in self.docs if _matches(doc, query)), None)

    def find(self, query, _projection=None):
        documents = [doc for doc in self.docs if _matches(doc, query)]
        if _projection:
            fields = {key for key, included in _projection.items() if included} | {"_id"}
            documents = [{key: value for key, value in doc.items() if key in fields} for doc in documents]
        return _Cursor(documents)

    async def update_one(self, query, update, upsert=False):
        document = next((doc for doc in self.docs if _matches(doc, query)), None)
        if document is None and upsert:
            document = dict(query)
            self.docs.append(document)
        if document is not None:
            document.update(update.get("$set", {}))


class _Db:
    def __init__(self, **collections):
        names = [
            "site_settings", "articles", "news", "people", "teams", "shows",
            "cities", "kvn", "sections", "quizzes", "memberships", "show_appearances",
            "participations", "tournaments", "seasons",
        ]
        for name in names:
            setattr(self, name, _Collection(collections.get(name)))

    def __getitem__(self, key):
        return getattr(self, key)


def test_settings_defaults_and_validation():
    settings = RecommendationSettings()
    assert settings.max_items == 3
    assert settings.result_types == DEFAULT_RECOMMENDATION_TYPES
    assert "news" not in settings.result_types
    assert settings.apply_to.kvn_teams is True

    assert RecommendationSettings(result_types=["article", "article", "person"]).result_types == ["article", "person"]
    with pytest.raises(ValidationError):
        RecommendationSettings(result_types=[])
    with pytest.raises(ValidationError):
        RecommendationSettings(max_items=13)


def test_settings_are_saved_and_read_from_site_settings():
    db = _Db()
    saved = asyncio.run(save_recommendation_settings(
        db,
        RecommendationSettings(max_items=6, result_types=["person", "news"]),
    ))
    loaded = asyncio.run(get_recommendation_settings(db))

    assert saved["max_items"] == 6
    assert loaded.max_items == 6
    assert loaded.result_types == ["person", "news"]
    assert db.site_settings.docs[0]["_id"] == "recommendations"
    assert db.site_settings.docs[0]["updated_at"]


def test_rank_mixed_content_prefers_direct_relation_then_tags():
    source = {"_id": "person-1", "tags": ["КВН"]}
    candidates = [
        {"_id": "team-tag", "_recommendation_type": "kvn_team", "tags": ["КВН"], "views": 50},
        {"_id": "article-direct", "_recommendation_type": "article", "related_person_ids": ["person-1"]},
        {"_id": "article-tag", "_recommendation_type": "article", "tags": ["КВН"], "views": 100},
    ]
    assert [item["_id"] for item in rank_candidates(source, "person", candidates, ["article", "kvn_team"])] == [
        "article-direct", "article-tag", "team-tag",
    ]


def test_source_internal_urls_collects_rendered_links_only():
    source = {
        "modules": [{
            "data": {
                "content": (
                    '<a href="/city/voronezh?from=team">Воронеж</a>'
                    '<a href="https://humorpedia.ru/people/yuliya-akhmedova#bio">Юлия</a>'
                    '<a href="https://example.com/people/external">Внешняя</a>'
                ),
            },
        }],
        "cover_image": {"url": "/media/team.jpg"},
    }

    assert source_internal_urls(source) == {
        "/city/voronezh", "/people/yuliya-akhmedova", "/media/team.jpg",
    }


def test_daily_order_is_stable_within_day_and_rotates_between_days():
    candidates = [
        {"_id": str(index), "_recommendation_type": "article"}
        for index in range(10)
    ]

    first = [item["_id"] for item in daily_order(candidates, "team", "team-1", "2026-09-19", "related")]
    repeat = [item["_id"] for item in daily_order(candidates, "team", "team-1", "2026-09-19", "related")]
    next_day = [item["_id"] for item in daily_order(candidates, "team", "team-1", "2026-09-20", "related")]

    assert first == repeat
    assert first != next_day


def test_manual_articles_keep_priority_then_mixed_automatic_results():
    db = _Db(
        site_settings=[{
            "_id": "recommendations", "max_items": 3, "result_types": ["article", "person"],
        }],
        articles=[
            {"_id": "current", "slug": "current", "title": "Текущая", "status": "published", "tags": ["КВН"],
             "related_article_ids": ["manual", "archived", "missing", "manual"]},
            {"_id": "manual", "slug": "manual", "title": "Ручная", "status": "draft"},
            {"_id": "archived", "slug": "archived", "title": "Архив", "status": "archived"},
            {"_id": "automatic", "slug": "automatic", "title": "Автоматическая", "status": "published", "tags": ["КВН"]},
        ],
        people=[
            {"_id": "person", "slug": "person", "title": "Связанный человек", "status": "draft", "article_ids": ["current"]},
        ],
    )

    result = asyncio.run(recommendations_for(db, "article", "current"))

    assert result["enabled"] is True
    assert (result["items"][0]["id"], result["items"][0]["manual"]) == ("manual", True)
    assert {item["id"] for item in result["items"][1:]} == {"person", "automatic"}


def test_recommendations_exclude_links_already_on_page_and_add_daily_discovery():
    db = _Db(
        site_settings=[{
            "_id": "recommendations", "max_items": 3,
            "result_types": ["person", "city", "show", "kvn", "quiz"],
        }],
        teams=[{
            "_id": "team", "slug": "25", "title": "25-ая", "status": "published", "tags": ["КВН"],
            "modules": [{"data": {"content": (
                '<a href="/city/voronezh">Воронеж</a>'
                '<a href="/people/linked-person">Участник</a>'
            )}}],
        }],
        people=[
            {"_id": "linked", "slug": "linked-person", "title": "Уже на странице", "status": "published",
             "tags": ["КВН"]},
            {"_id": "related-1", "slug": "related-1", "title": "Связанный 1", "status": "published",
             "tags": ["КВН"]},
            {"_id": "related-2", "slug": "related-2", "title": "Связанный 2", "status": "published",
             "tags": ["КВН"]},
        ],
        cities=[{"_id": "city", "slug": "voronezh", "title": "Воронеж", "status": "published", "tags": ["КВН"]}],
        memberships=[{"_id": "membership", "team_id": "team", "person_id": "linked", "person_slug": "linked-person"}],
        show_appearances=[{"_id": "appearance", "person_id": "linked", "show_id": "shown-show"}],
        shows=[{"_id": "shown-show", "slug": "shown-show", "title": "Уже показанное шоу", "status": "published",
                "tags": ["КВН"]}],
        participations=[{
            "_id": "participation", "team_id": "team", "kind": "season", "season_status": "published",
            "season_path": "kvn/vl-kvn/vl-2026", "tournament_id": "tournament",
        }],
        tournaments=[{"_id": "tournament", "page_path": "kvn/vl-kvn"}],
        kvn=[
            {"_id": "league", "slug": "vl-kvn", "full_path": "kvn/vl-kvn", "title": "Высшая лига",
             "status": "published", "tags": ["КВН"]},
            {"_id": "season", "slug": "vl-2026", "full_path": "kvn/vl-kvn/vl-2026", "title": "Сезон",
             "status": "published", "tags": ["КВН"]},
        ],
        quizzes=[{"_id": "quiz", "slug": "random-quiz", "title": "Случайная находка", "status": "published"}],
    )

    result = asyncio.run(recommendations_for(
        db, "team", "team", rotation_day="2026-09-19",
    ))

    assert {item["id"] for item in result["items"][:2]} == {"related-1", "related-2"}
    assert result["items"][2]["id"] == "quiz"
    assert {item["url"] for item in result["items"]}.isdisjoint({
        "/city/voronezh", "/people/linked-person", "/shows/shown-show",
        "/kvn/vl-kvn", "/kvn/vl-kvn/vl-2026",
    })


def test_manual_article_keeps_priority_even_when_already_linked_in_content():
    db = _Db(
        site_settings=[{
            "_id": "recommendations", "max_items": 2, "result_types": ["article", "quiz"],
        }],
        articles=[
            {
                "_id": "current", "slug": "current", "title": "Текущая", "status": "published",
                "related_article_ids": ["manual"],
                "modules": [{"data": {"content": '<a href="/articles/manual">Ручная</a>'}}],
            },
            {"_id": "manual", "slug": "manual", "title": "Ручная", "status": "published"},
        ],
        quizzes=[{"_id": "quiz", "slug": "quiz", "title": "Квиз", "status": "published"}],
    )

    result = asyncio.run(recommendations_for(
        db, "article", "current", rotation_day="2026-09-19",
    ))

    assert [(item["id"], item["manual"]) for item in result["items"]] == [
        ("manual", True), ("quiz", False),
    ]


def test_disabled_target_hides_block_without_loading_candidates():
    db = _Db(
        site_settings=[{
            "_id": "recommendations", "result_types": ["article"],
            "apply_to": {"people": False},
        }],
        people=[{"_id": "person", "slug": "person", "title": "Человек", "status": "published"}],
        articles=[{"_id": "article", "slug": "article", "title": "Статья", "status": "published"}],
    )
    result = asyncio.run(recommendations_for(db, "person", "person"))
    assert result == {"enabled": False, "items": [], "max_items": 3}


def test_team_targets_are_selected_by_team_subtype():
    db = _Db(
        site_settings=[{
            "_id": "recommendations", "result_types": ["article"],
            "apply_to": {"kvn_teams": False, "show_teams": True},
        }],
        teams=[
            {"_id": "kvn-team", "slug": "kvn-team", "title": "Команда КВН", "status": "published"},
            {"_id": "show-team", "slug": "show-team", "title": "Команда шоу", "status": "published",
             "show_id": "show"},
        ],
        articles=[{"_id": "article", "slug": "article", "title": "Статья", "status": "published"}],
    )

    kvn_result = asyncio.run(recommendations_for(db, "team", "kvn-team"))
    show_result = asyncio.run(recommendations_for(db, "team", "show-team"))

    assert kvn_result["enabled"] is False
    assert show_result["enabled"] is True
    assert [item["id"] for item in show_result["items"]] == ["article"]


def test_kvn_source_falls_back_to_sections_collection():
    db = _Db(
        site_settings=[{"_id": "recommendations", "result_types": ["article"]}],
        sections=[{
            "_id": "section", "slug": "special", "full_path": "kvn/special",
            "title": "Раздел КВН", "status": "published", "article_ids": ["article"],
        }],
        articles=[{"_id": "article", "slug": "article", "title": "Статья", "status": "published"}],
    )

    result = asyncio.run(recommendations_for(db, "kvn", "kvn/special"))

    assert result["enabled"] is True
    assert [item["id"] for item in result["items"]] == ["article"]


def test_cards_build_public_urls_and_type_labels():
    kvn_team = public_item({"_id": "t1", "slug": "soyuz", "title": "Союз"}, "kvn_team")
    show_team = public_item(
        {"_id": "t2", "slug": "soyuz", "title": "Союз", "show_id": "s1", "full_path": "show/teams/soyuz"},
        "show_team",
    )
    kvn_page = public_item({"_id": "k1", "slug": "season", "full_path": "kvn/vl-kvn/season", "title": "Сезон"}, "kvn")
    assert kvn_team["url"] == "/kvn/teams/soyuz"
    assert show_team["url"] == "/shows/show/teams/soyuz"
    assert kvn_page["url"] == "/kvn/vl-kvn/season"
    assert kvn_team["type_label"] == "Команда КВН"


@pytest.mark.parametrize("result_type", DEFAULT_RECOMMENDATION_TYPES + ["news"])
@pytest.mark.parametrize("placeholder", [
    "/media/imported/images/pattern-1.jpeg",
    {"url": "/media/imported/images/pattern/2.jpg"},
    {"thumbnail": "/media/imported/images/pattern-3.jpeg"},
])
def test_cards_skip_placeholder_fields_when_page_has_a_real_legacy_image(result_type, placeholder):
    document = {
        "_id": "page", "slug": "ngu-2", "title": "НГУ (2-й состав)",
        "cover_image": placeholder, "photo": placeholder, "logo": placeholder,
        "poster": placeholder, "image": "/media/imported/images/kvn-team/ngu-2.jpg",
    }

    card = public_item(document, result_type)

    assert card["cover_image"]["url"] == "/media/imported/images/kvn-team/ngu-2.jpg"


def test_automatic_recommendations_load_legacy_image_in_candidate_projection():
    db = _Db(
        site_settings=[{"_id": "recommendations", "result_types": ["kvn_team"]}],
        people=[{"_id": "source", "slug": "source"}],
        teams=[{
            "_id": "ngu-2", "slug": "ngu-2", "title": "НГУ (2-й состав)",
            "logo": {"url": "/media/imported/images/pattern-1.jpeg"},
            "image": {"url": "/media/imported/images/kvn-team/ngu-2.jpg", "alt": "НГУ"},
        }],
    )

    result = asyncio.run(recommendations_for(db, "person", "source"))

    assert result["items"][0]["cover_image"] == {
        "url": "/media/imported/images/kvn-team/ngu-2.jpg", "alt": "НГУ",
    }


def test_exclusions_are_deduplicated_and_validate_stable_type_and_id():
    settings = RecommendationSettings(excluded_items=[
        {"type": "kvn_team", "id": " team "}, {"type": "kvn_team", "id": "team"},
        {"type": "article", "id": "team"},
    ])
    assert settings.model_dump()["excluded_items"] == [
        {"type": "kvn_team", "id": "team"}, {"type": "article", "id": "team"},
    ]
    with pytest.raises(ValidationError):
        RecommendationSettings(excluded_items=[{"type": "unknown", "id": "page"}])
    with pytest.raises(ValidationError):
        RecommendationSettings(excluded_items=[{"type": "article", "id": "   "}])


def test_old_settings_client_preserves_exclusions_but_explicit_empty_list_clears_them():
    db = _Db(site_settings=[{
        "_id": "recommendations", "excluded_items": [{"type": "article", "id": "blocked"}],
    }])

    saved = asyncio.run(save_recommendation_settings(db, RecommendationSettings(max_items=5)))
    assert saved["excluded_items"] == [{"type": "article", "id": "blocked"}]
    assert asyncio.run(get_recommendation_settings(db)).model_dump()["excluded_items"] == saved["excluded_items"]

    cleared = asyncio.run(save_recommendation_settings(db, RecommendationSettings(excluded_items=[])))
    assert cleared["excluded_items"] == []
    assert db.site_settings.docs[0]["excluded_items"] == []


def test_exclusions_override_manual_queue_and_all_automatic_groups_but_allow_source_page():
    db = _Db(
        site_settings=[{
            "_id": "recommendations", "result_types": ["article", "person"],
            "excluded_items": [
                {"type": "article", "id": "source"}, {"type": "article", "id": "manual"},
                {"type": "article", "id": "related"}, {"type": "article", "id": "discovery"},
            ],
        }],
        articles=[
            {"_id": "source", "slug": "source", "tags": ["КВН"], "related_article_ids": ["manual", "allowed"]},
            {"_id": "manual", "slug": "manual", "tags": ["КВН"]},
            {"_id": "related", "slug": "related", "related_person_ids": ["source"], "tags": ["КВН"]},
            {"_id": "discovery", "slug": "discovery"},
            {"_id": "allowed", "slug": "allowed"},
        ],
        people=[{"_id": "discovery", "slug": "same-id-other-type"}],
    )

    result = asyncio.run(recommendations_for(db, "article", "source", rotation_day="2026-12-03"))

    assert result["enabled"] is True
    assert [(item["type"], item["id"], item["manual"]) for item in result["items"]] == [
        ("article", "allowed", True), ("person", "discovery", False),
    ]


@pytest.mark.parametrize("related", [False, True])
def test_exclusions_are_applied_before_candidate_pool_limits(related):
    blocked = [{"_id": f"blocked-{index}", "slug": f"blocked-{index}"} for index in range(201)]
    if related:
        for document in blocked:
            document["tags"] = ["КВН"]
    db = _Db(
        site_settings=[{
            "_id": "recommendations", "result_types": ["article"],
            "excluded_items": [{"type": "article", "id": item["_id"]} for item in blocked],
        }],
        people=[{"_id": "source", "slug": "source", "tags": ["КВН"]}],
        articles=[*blocked, {"_id": "allowed", "slug": "allowed", "tags": ["КВН"] if related else []}],
    )

    result = asyncio.run(recommendations_for(db, "person", "source"))

    assert [item["id"] for item in result["items"]] == ["allowed"]


@pytest.mark.parametrize(("result_type", "primary_field"), [
    ("person", "photo"), ("kvn_team", "logo"), ("show_team", "logo"),
    ("show", "poster"), ("city", "poster"), ("article", "cover_image"),
    ("news", "cover_image"), ("quiz", "cover_image"), ("kvn", "cover_image"),
])
def test_card_photo_matches_primary_image_of_page_type(result_type, primary_field):
    document = {"_id": "page", "slug": "page", **{
        field: {"url": f"/media/{field}.jpg"}
        for field in ("cover_image", "photo", "logo", "poster", "image", "header_image")
    }}
    assert public_item(document, result_type)["cover_image"]["url"] == f"/media/{primary_field}.jpg"


@pytest.mark.parametrize("placeholder", ["/images/pattern-1.jpg", "/images/pattern/1.jpg"])
def test_card_uses_real_thumbnail_instead_of_pattern_url(placeholder):
    card = public_item({
        "_id": "page", "slug": "page", "cover_image": {"url": placeholder, "thumbnail": "/media/real.jpg"},
    }, "article")
    assert card["cover_image"]["url"] == "/media/real.jpg"


def test_global_pin_precedes_manual_queue_even_when_type_is_disabled_and_link_is_visible():
    db = _Db(
        site_settings=[{
            "_id": "recommendations", "max_items": 2, "result_types": ["article"],
            "pinned_item": {"type": "person", "id": "pinned"},
        }],
        articles=[
            {"_id": "source", "slug": "source", "related_article_ids": ["manual", "overflow"],
             "modules": [{"data": {"content": '<a href="/people/pinned">Уже упомянут</a>'}}]},
            {"_id": "manual", "slug": "manual"}, {"_id": "overflow", "slug": "overflow"},
        ],
        people=[{"_id": "pinned", "slug": "pinned"}],
    )

    result = asyncio.run(recommendations_for(db, "article", "source"))
    assert [(item["type"], item["id"]) for item in result["items"]] == [("person", "pinned"), ("article", "manual")]
    assert result["items"][0]["pinned"] is True


@pytest.mark.parametrize("pin_status", ["excluded", "archived", "deleted", "self"])
def test_invalid_global_pin_does_not_take_a_slot(pin_status):
    db = _Db(
        site_settings=[{
            "_id": "recommendations", "max_items": 1, "result_types": ["article"],
            "pinned_item": {"type": "article", "id": "source" if pin_status == "self" else "pinned"},
            "excluded_items": [{"type": "article", "id": "pinned"}] if pin_status == "excluded" else [],
        }],
        articles=[
            {"_id": "source", "slug": "source", "related_article_ids": ["manual"]},
            {"_id": "manual", "slug": "manual"},
            *([] if pin_status == "deleted" else [{
                "_id": "pinned", "slug": "pinned", "status": "archived" if pin_status == "archived" else "published",
            }]),
        ],
    )
    assert [item["id"] for item in asyncio.run(recommendations_for(db, "article", "source"))["items"]] == ["manual"]


def test_global_pin_deduplicates_manual_queue_and_old_clients_preserve_it():
    db = _Db(
        site_settings=[{
            "_id": "recommendations", "max_items": 2, "result_types": ["article"],
            "pinned_item": {"type": "article", "id": "pinned"},
        }],
        articles=[
            {"_id": "source", "slug": "source", "related_article_ids": ["pinned", "manual"]},
            {"_id": "pinned", "slug": "pinned"}, {"_id": "manual", "slug": "manual"},
        ],
    )
    result = asyncio.run(recommendations_for(db, "article", "source"))
    assert [item["id"] for item in result["items"]] == ["pinned", "manual"]
    saved = asyncio.run(save_recommendation_settings(db, RecommendationSettings(max_items=2)))
    assert saved["pinned_item"] == {"type": "article", "id": "pinned"}
    cleared = asyncio.run(save_recommendation_settings(db, RecommendationSettings(pinned_item=None)))
    assert cleared["pinned_item"] is None


@pytest.mark.parametrize(("result_type", "blocked"), [
    ("kvn", {"full_path": "kvn/league/2030", "season_data": {"year": 2030}}),
    ("kvn", {"full_path": "kvn/league/unknown", "canonical_season": True}),
    ("kvn", {"full_path": "kvn/dl/dl-2030", "parent_id": "league", "page_format": "modules", "title": "Сезон 2030 Дальневосточной лиги"}),
    ("kvn", {"full_path": "league/kvnleaguemsl/liga-molodezh-moskvy-msl-2030", "parent_id": "league", "page_format": "modules", "title": "Молодёжная лига. Сезон 2030"}),
    ("kvn", {"full_path": "league/kvnleaguemsl/liga-molodezh-moskvy-msl-2030", "parent_id": "league", "page_format": "modules", "title": "Лига «Молодёжь Москвы» (МСЛ) 2030", "modules": [{"title": "Команды сезона"}, {"title": "Результаты игр"}]}),
    ("kvn", {"full_path": "kvn/dl/dl-2030", "parent_id": "league", "page_format": "modules", "title": "Сезон Дальневосточной лиги КВН 2030 года"}),
    ("show", {"full_path": "show/season-12", "parent_id": "root", "title": "Проект. 12 сезон"}),
    ("show", {"full_path": "show/money-mic-2-y-sezon", "parent_id": "root"}),
    ("show", {"full_path": "comedy-battle/tournir", "parent_id": "root", "title": "Comedy Battle. Турнир 1 сезон"}),
    ("show", {"full_path": "kontserty/1-season", "parent_id": "root", "title": "Первый сезон шоу «Концерты»"}),
    ("show", {"full_path": "kontserty/2-season", "parent_id": "root", "title": "Второй сезон шоу «Концерты»"}),
    ("show", {"full_path": "show/special", "parent_id": "root", "title": "Третий сезон шоу"}),
    ("show", {"full_path": "show/odinnadtsatyy-sezon", "parent_id": "root", "title": "Шоу. Одиннадцатый сезон"}),
    ("show", {"full_path": "show/sezon-vtoroy", "parent_id": "root", "title": "Шоу. Сезон второй"}),
    ("show", {"full_path": "show/rounds", "parent_id": "root"}),
    ("show", {"full_path": "show/rounds/kino", "parent_id": "rounds"}),
    ("show", {"full_path": "plohie-pesni/text9", "parent_id": "root"}),
    ("show", {"full_path": "show/texts/song", "parent_id": "texts"}),
    ("show", {"full_path": "show/teams", "parent_id": "root"}),
    ("show", {"full_path": "project/raundy", "parent_id": "root"}),
    ("show", {"full_path": "project/raundy/kino", "parent_id": "root"}),
    ("show", {"full_path": "project/teksty", "parent_id": "root"}),
    ("show", {"full_path": "project/komandy", "parent_id": "root"}),
    ("show", {"full_path": "project/Раунды/kino", "parent_id": "root"}),
    ("show", {"full_path": "project/custom", "parent_id": "root", "title": "Раунды"}),
    ("show", {"full_path": "project/custom/kino", "parent_id": "custom", "service_parent": {
        "_id": "custom", "slug": "custom", "full_path": "project/custom", "parent_id": "root", "title": "Раунды",
    }}),
    ("show", {"full_path": "improv-teams/league/scena-moskva-2030", "parent_id": "league"}),
])
def test_dynamic_groups_are_excluded_from_discovery_and_global_pin(result_type, blocked):
    for pin in (False, True):
        document = {"_id": "blocked", "slug": blocked["full_path"].split("/")[-1], **blocked}
        db = _Db(
            site_settings=[{
                "_id": "recommendations", "max_items": 1, "result_types": [result_type],
                "pinned_item": {"type": result_type, "id": "blocked"} if pin else None,
            }],
            people=[{"_id": "source", "slug": "source"}],
            **{("kvn" if result_type == "kvn" else "shows"): [
                document, {"_id": "allowed", "slug": "allowed"},
                *([blocked["service_parent"]] if blocked.get("service_parent") else []),
            ]},
            seasons=[{"_id": "canonical", "page_collection": "kvn", "page_id": "blocked"}] if blocked.get("canonical_season") else [],
        )
        result = asyncio.run(recommendations_for(db, "person", "source"))
        assert [item["id"] for item in result["items"]] == ["allowed"]


@pytest.mark.parametrize(("result_type", "allowed"), [
    ("show", {"full_path": "medium-quality/improkom/gromkiy-vopros", "parent_id": "studio"}),
    ("show", {"full_path": "standupclub1/vechervecher", "parent_id": "club"}),
    ("show", {"full_path": "studio", "title": "Студия"}),
    ("show", {"full_path": "studio/roundtable", "parent_id": "studio"}),
    ("show", {"full_path": "studio/5-y-element", "parent_id": "studio", "title": "5-й элемент"}),
    ("show", {"full_path": "studio/sezon-ohoty", "parent_id": "studio", "title": "Сезон охоты"}),
    ("show", {"full_path": "studio/tekstura", "parent_id": "studio", "title": "Текстура"}),
    ("show", {"full_path": "studio/improv-komandy", "parent_id": "studio", "title": "Импровизация. Команды"}),
    ("show", {"full_path": "studio/komandy-shou", "parent_id": "studio", "title": "Самостоятельное шоу"}),
    ("show", {"full_path": "season-1", "title": "Самостоятельное шоу «Первый сезон»"}),
    ("kvn", {"full_path": "kvn/league/champions", "parent_id": "league", "title": "Чемпионы"}),
    ("kvn", {"full_path": "kvn/league/jury-2030", "parent_id": "league", "title": "Члены жюри Высшей лиги 2030"}),
    ("kvn", {"full_path": "kvn/league/history-2030", "parent_id": "league", "title": "История лиги"}),
    ("kvn", {"full_path": "kvn/league/new-season-2030", "parent_id": "league", "title": "Новый сезон Высшей лиги"}),
])
def test_nested_standalone_projects_and_nonseason_kvn_pages_remain_recommendable(result_type, allowed):
    db = _Db(
        site_settings=[{"_id": "recommendations", "max_items": 1, "result_types": [result_type]}],
        people=[{"_id": "source", "slug": "source"}],
        **{("kvn" if result_type == "kvn" else "shows"): [{"_id": "allowed", "slug": "allowed", **allowed}]},
    )
    assert [item["id"] for item in asyncio.run(recommendations_for(db, "person", "source"))["items"]] == ["allowed"]


def test_objectid_refs_support_pin_exclusion_and_manual_selection():
    source_id = ObjectId("012345678901234567890120")
    pin_id = ObjectId("012345678901234567890121")
    manual_id = ObjectId("012345678901234567890122")
    blocked_id = ObjectId("012345678901234567890123")
    db = _Db(
        site_settings=[{
            "_id": "recommendations", "max_items": 3, "result_types": ["article"],
            "pinned_item": {"type": "article", "id": str(pin_id)},
            "excluded_items": [{"type": "article", "id": str(blocked_id)}],
        }],
        people=[{"_id": source_id, "slug": "source", "related_article_ids": [str(blocked_id), str(manual_id)]}],
        articles=[
            {"_id": blocked_id, "slug": "blocked"}, {"_id": pin_id, "slug": "pinned"},
            {"_id": manual_id, "slug": "manual"},
        ],
    )
    result = asyncio.run(recommendations_for(db, "person", str(source_id)))
    assert [item["id"] for item in result["items"]] == [str(pin_id), str(manual_id)]


def test_settings_view_resolves_current_names_objectids_and_missing_pages_without_storing_labels():
    page_id = ObjectId("012345678901234567890124")
    db = _Db(
        site_settings=[{
            "_id": "recommendations", "excluded_items": [{"type": "article", "id": str(page_id)}],
            "pinned_item": {"type": "person", "id": "deleted"},
        }],
        articles=[{"_id": page_id, "slug": "new-slug", "title": "Актуальное название"}],
    )
    result = asyncio.run(recommendation_settings_view(db))
    assert result["excluded_items"] == [{
        "type": "article", "id": str(page_id), "title": "Актуальное название", "url": "/articles/new-slug",
    }]
    assert result["pinned_item"]["title"] == "Страница не найдена (deleted)"
    asyncio.run(save_recommendation_settings(db, RecommendationSettings.model_validate(result)))
    assert db.site_settings.docs[0]["excluded_items"] == [{"type": "article", "id": str(page_id)}]


def test_admin_page_search_is_literal_capped_and_separates_team_types():
    db = _Db(teams=[
        {"_id": f"team-{index}", "slug": f"team-{index}", "title": "НГУ (2-й состав)"} for index in range(25)
    ] + [
        {"_id": "show-team", "slug": "show-team", "title": "НГУ (2-й состав)", "show_id": "show"},
        {"_id": "wrong", "slug": "wrong", "title": "НГУ 2-й состав"},
        {"_id": "archived", "slug": "archived", "title": "НГУ (2-й состав)", "status": "archived"},
    ])
    result = asyncio.run(search_recommendation_pages(db, "kvn_team", "НГУ (2"))
    assert len(result) == 20
    assert {item["type"] for item in result} == {"kvn_team"}
    assert {item["id"] for item in result}.isdisjoint({"show-team", "wrong", "archived"})
    assert asyncio.run(search_recommendation_pages(db, "kvn_team", "  ")) == []


def test_permanent_groups_do_not_consume_relevant_or_fallback_limits():
    db = _Db(
        site_settings=[{"_id": "recommendations", "result_types": ["show"]}],
        people=[{"_id": "source", "slug": "source", "tags": ["КВН"]}],
        shows=[
            {"_id": f"season-{index}", "slug": f"season-{index}", "full_path": f"show/season-{index}",
             "parent_id": "show", "tags": ["КВН"]} for index in range(201)
        ] + [{"_id": "allowed", "slug": "allowed", "tags": ["КВН"]}],
    )
    assert [item["id"] for item in asyncio.run(recommendations_for(db, "person", "source"))["items"]] == ["allowed"]


def test_bson_exclusion_overrides_case_variant_pin_and_manual_ref_and_hydrates_title():
    page_id = ObjectId("abcdefabcdefabcdefabcdef")
    db = _Db(
        site_settings=[{
            "_id": "recommendations", "max_items": 2, "result_types": ["article"],
            "pinned_item": {"type": "article", "id": str(page_id)},
            "excluded_items": [{"type": "article", "id": str(page_id).upper()}],
        }],
        people=[{"_id": "source", "slug": "source", "related_article_ids": [str(page_id)]}],
        articles=[{"_id": page_id, "slug": "blocked", "title": "Запрещённая"}, {"_id": "allowed", "slug": "allowed"}],
    )
    assert [item["id"] for item in asyncio.run(recommendations_for(db, "person", "source"))["items"]] == ["allowed"]
    assert asyncio.run(recommendation_settings_view(db))["excluded_items"][0]["title"] == "Запрещённая"


def test_hexadecimal_text_ids_keep_case_sensitive_identity():
    lower_id = "abcdefabcdefabcdefabcdef"
    upper_id = lower_id.upper()
    db = _Db(
        site_settings=[{
            "_id": "recommendations", "max_items": 1, "result_types": ["article"],
            "pinned_item": {"type": "article", "id": lower_id},
            "excluded_items": [{"type": "article", "id": upper_id}],
        }],
        people=[{"_id": "source", "slug": "source"}],
        articles=[
            {"_id": lower_id, "slug": "lower", "title": "Нижний регистр"},
            {"_id": upper_id, "slug": "upper", "title": "Верхний регистр"},
        ],
    )
    assert [item["id"] for item in asyncio.run(recommendations_for(db, "person", "source"))["items"]] == [lower_id]
    assert asyncio.run(recommendation_settings_view(db))["excluded_items"][0]["title"] == "Верхний регистр"
