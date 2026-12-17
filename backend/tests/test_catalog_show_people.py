import asyncio
import re
from types import SimpleNamespace

from services.catalog_filters import people_filter_options, person_conditions
from services.catalog_show_people import show_people_condition


def _matches(row, query):
    for field, expected in query.items():
        if field == "$or":
            if not any(_matches(row, part) for part in expected):
                return False
            continue
        if field == "$and":
            if not all(_matches(row, part) for part in expected):
                return False
            continue
        actual = row
        for part in field.split("."):
            actual = actual.get(part) if isinstance(actual, dict) else None
        values = actual if isinstance(actual, list) else [actual]
        if isinstance(expected, dict):
            if "$in" in expected and not any(value in expected["$in"] for value in values):
                return False
            if "$ne" in expected and expected["$ne"] in values:
                return False
            if "$regex" in expected and not any(re.search(expected["$regex"], str(value or ""), re.I) for value in values):
                return False
        elif expected not in values:
            return False
    return True


class _Cursor:
    def __init__(self, rows):
        self.rows = rows

    async def to_list(self, limit):
        return self.rows if limit is None else self.rows[:limit]


class _Collection:
    def __init__(self, rows=()):
        self.rows = list(rows)
        self.calls = []

    def find(self, query, projection=None):
        self.calls.append((query, projection))
        rows = [dict(row) for row in self.rows if _matches(row, query)]
        if projection:
            fields = {key for key, value in projection.items() if value} | {"_id"}
            rows = [{key: value for key, value in row.items() if key in fields} for row in rows]
        return _Cursor(rows)

    async def distinct(self, field, query):
        values = set()
        for row in self.rows:
            if _matches(row, query):
                value = row.get(field)
                values.update(value if isinstance(value, list) else [value])
        return list(values - {None})


def _db(**rows):
    return SimpleNamespace(**{key: _Collection(rows.get(key, [])) for key in (
        "shows", "people", "teams", "show_appearances", "memberships", "cities",
    )})


def _show(key="improv", *, path=None, parent=None, modules=(), **fields):
    return {"_id": key, "slug": (path or key).rsplit("/", 1)[-1], "full_path": path or key,
            "title": key, "parent_id": parent, "status": "published", "modules": list(modules), **fields}


def _person(key, **fields):
    return {"_id": key, "slug": key, "status": "published", **fields}


def _html(content, title="", **fields):
    return {"type": "text_block", "data": {"content": content, "title": title}, **fields}


def _ids(db, show="improv"):
    return set(asyncio.run(show_people_condition(db, show))["_id"]["$in"])


def test_improv_roster_and_explicit_season_guests_work_by_slug_uuid_and_full_path():
    cast = ["dmitry-pozov", "arseniy-popov", "sergey-matvienko", "anton-shastun"]
    page = _html('<p>Ведущий <a href="/people/pavel-volya">Павел Воля</a></p>'
                 '<h3>Актёры шоу «Импровизация»</h3><ul>' + ''.join(
                     f'<li><a href="/people/{slug}">{slug}</a></li>' for slug in cast
                 ) + '</ul><h3>История</h3><p><a href="/people/unrelated">Друг</a></p>')
    season = _html('<table><tr><th>Выпуск</th><th>Приглашённая звезда</th><th>Ведущий</th></tr>'
                   '<tr><td>1</td><td><a href="/people/yulia-ahmedova">Юлия Ахмедова</a></td>'
                   '<td><a href="/people/pavel-volya">Павел Воля</a></td></tr></table>')
    season_prose = _html('<p>В первом сезоне в качестве приглашённых звезд выступали: '
                         '<a href="/people/yulia-ahmedova">Юлия Ахмедова</a>, '
                         '<a href="/people/season-guest">Гость сезона</a>.</p>')
    db = _db(shows=[_show("show-uuid", path="improv", modules=[page]),
                    _show("season", path="improv/season1", parent="show-uuid", modules=[season, season_prose]),
                    _show("other", path="improv/spinoff", parent="show-uuid", participant_ids=["unrelated"])],
             people=[_person(key) for key in [*cast, "yulia-ahmedova", "pavel-volya", "season-guest", "unrelated"]])

    for value in ("improv", "show-uuid", "/improv/"):
        assert _ids(db, value) == set(cast) | {"yulia-ahmedova", "pavel-volya", "season-guest"}
    assert _ids(db, "improv/spinoff") == {"unrelated"}


def test_public_cast_cards_direct_relations_and_owned_team_rosters_are_combined():
    cards = {"type": "participants", "data": {"items": [
        {"name": "По id", "person_id": "card-id"},
        {"name": "По slug", "person_slug": "card-slug"},
        {"name": "По URL", "person_url": "https://humorpedia.ru/people/card-url.html"},
        {"name": "Только имя", "person_slug": "missing"},
    ]}}
    roster = _html('<p><a href="/people/member">Участник</a></p>', "Состав команды", id="roster")
    db = _db(shows=[_show(modules=[cards], participant_ids=["direct"])],
             people=[_person(key, show_ids=["improv"] if key == "reverse" else []) for key in (
                 "card-id", "card-slug", "card-url", "direct", "reverse", "member", "staff", "other",
             )],
             teams=[{"_id": "team", "status": "published", "show_id": "improv", "modules": [roster]},
                    {"_id": "other-team", "status": "published", "show_id": "other"}],
             memberships=[{"team_id": "team", "person_id": "member", "source_ref": "roster"},
                          {"team_id": "team", "person_id": "staff", "roles": ["автор"]},
                          {"team_id": "other-team", "person_id": "other"}])

    assert _ids(db) == {"card-id", "card-slug", "card-url", "direct", "reverse", "member"}


def test_correct_appearances_survive_and_excluded_records_do_not_reappear_from_html():
    root = _show(modules=[_html('<p><a href="/people/excluded">Исключённый</a></p>', "Участники"),
                          _html("", "Скрытый состав", visible=False)], participant_ids=["excluded", "relinked"])
    db = _db(shows=[root, _show("draft", path="improv/season2", parent="improv", status="draft"),
                    _show("independent", path="improv/other", parent="improv")],
             people=[_person(key) for key in ("live", "excluded", "hidden", "draft-source", "other-source", "relinked")],
             show_appearances=[
                 {"show_id": "improv", "source_page_id": "improv", "person_id": "live"},
                 {"show_id": "improv", "source_page_id": "improv", "person_id": "excluded", "excluded": True},
                 {"show_id": "improv", "source_page_id": "improv", "person_id": "hidden", "source_title": "Скрытый состав"},
                 {"show_id": "improv", "source_page_id": "draft", "person_id": "draft-source"},
                 {"show_id": "improv", "source_page_id": "independent", "person_id": "other-source"},
                 {"show_id": "improv", "source_page_id": "improv", "person_id": "relinked", "manual_person_id": None},
             ])

    assert _ids(db) == {"live"}
    db.show_appearances.rows.append({"show_id": "improv", "source_page_id": "improv", "person_id": "excluded"})
    assert _ids(db) == {"live", "excluded"}


def test_drafts_archives_hidden_modules_cards_and_teams_are_not_cast_sources():
    db = _db(shows=[_show(participant_ids=["published", "draft-person", "archived-person"], modules=[
        _html('<p><a href="/people/hidden">Скрытый</a></p>', "Участники", visible=False),
        _html('<p><a href="/people/disabled">Отключённый</a></p>', "Участники", enabled=False),
        {"type": "participants", "data": {"items": [{"person_id": "hidden-card", "visible": False}]}},
    ])], people=[_person("published"), _person("draft-person", status="draft"),
                  _person("archived-person", status="archived"), *[_person(key) for key in (
                      "hidden", "disabled", "hidden-card", "draft-team", "archived-team",
                  )]],
             teams=[{"_id": "draft-team", "status": "draft", "show_id": "improv", "member_ids": ["draft-team"]},
                    {"_id": "archived-team", "status": "archived", "show_id": "improv", "member_ids": ["archived-team"]}])
    assert _ids(db) == {"published"}
    db.shows.rows[0]["status"] = "draft"
    assert _ids(db) == set()


def test_independent_nested_projects_are_options_but_not_parent_cast():
    db = _db(shows=[_show("studio"),
                    _show("jam", path="studio/jam", parent="studio", participant_ids=["jam-person"]),
                    _show("season", path="studio/jam/money-2-y-sezon", parent="jam", participant_ids=["season-person"]),
                    _show("rounds", path="studio/jam/rounds", parent="jam"),
                    _show("draft", path="studio/draft", parent="studio", status="draft"),
                    _show("draft-child", path="studio/draft/child", parent="draft"),
                    _show("archive", status="archived")],
             people=[_person("jam-person"), _person("season-person")])
    assert _ids(db, "studio") == set()
    assert _ids(db, "studio/jam") == {"jam-person", "season-person"}
    options = asyncio.run(people_filter_options(db, {"status": "published"}))["shows"]
    assert {item["value"] for item in options} == {"studio", "jam"}
    assert all(projection and "modules" not in projection for query, projection in db.shows.calls if "_id" not in query)


def test_linked_kvn_team_is_expanded_only_from_explicit_roster_not_mentions_or_similar_names():
    content = '<p>История <a href="/kvn/teams/other">Другой команды</a></p>'
    content += '<h3>Команды проекта</h3><ul><li><a href="/kvn/teams/cast-team">Состав</a></li></ul>'
    db = _db(shows=[_show(modules=[_html(content)])],
             teams=[{"_id": "cast-team", "slug": "cast-team", "status": "published", "member_ids": ["member"]},
                    {"_id": "other", "slug": "other", "status": "published", "member_ids": ["unrelated"]},
                    {"_id": "namesake", "slug": "cast-team", "show_id": "elsewhere", "status": "published", "member_ids": ["namesake"]}],
             people=[_person(key) for key in ("member", "unrelated", "namesake")])
    assert _ids(db) == {"member"}


def test_roster_biography_external_links_and_plain_name_matches_are_not_participation():
    content = '<h3>Состав шоу</h3><ul><li><a href="/people/actor">Актёр</a> — друг '
    content += '<a href="/people/friend">Другого человека</a></li>'
    content += '<li><a href="https://example.org/people/foreign">Внешняя ссылка</a></li><li>Тёзка</li></ul>'
    db = _db(shows=[_show(modules=[_html(content)])], people=[_person(key) for key in ("actor", "friend", "foreign", "Тёзка")])
    assert _ids(db) == {"actor"}


def test_hidden_and_rejected_team_memberships_are_not_reconstructed_from_old_html():
    roster = _html('<p><a href="/people/hidden">Скрытый</a></p>', "Состав команды", id="hidden", visible=False)
    db = _db(shows=[_show()], people=[_person(key) for key in ("hidden", "rejected", "former")],
             teams=[{"_id": "team", "status": "published", "show_id": "improv", "modules": [roster]}],
             memberships=[{"team_id": "team", "person_id": "hidden", "source_ref": "hidden"},
                          {"team_id": "team", "person_id": "rejected", "link_review_status": "rejected"},
                          {"team_id": "team", "person_id": "former", "status": "former"}])
    assert _ids(db) == {"former"}


def test_show_filter_still_combines_with_other_catalog_conditions():
    db = _db(shows=[_show(participant_ids=["actor"])], people=[_person("actor")])
    conditions = asyncio.run(person_conditions(db, role="актёр", show="improv"))
    assert len(conditions) == 2
    assert conditions[0]["$or"][0] == {"bio.occupation": {"$regex": "^актёр$", "$options": "i"}}
    assert conditions[1] == {"_id": {"$in": ["actor"]}}
