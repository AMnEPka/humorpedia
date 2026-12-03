"""Редакционный каталог ВУЛ: точные ссылки, сохранность и продолжение после сбоя."""
import asyncio
import copy
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from scripts import repair_vul_team_catalog as repair
from services.competitions import TeamLookup, build_participations, legacy_to_season, season_to_legacy, stable_id


OTHER = {"_id": "other-team", "slug": "other", "name": "Другая команда", "title": "Другая команда",
         "facts": {"Город": "Киев"}, "status": "published"}
PREVIOUS = {"_id": "previous-team", "slug": "vse-svoi", "name": "Все свои", "title": "Все свои",
            "facts": {"Город": "Краснодон"}, "status": "published", "modules": [{"data": {"content": "История"}}]}


def package():
    return {"version": 1, "league_slug": "vul", "teams": [{
        "key": "universitet-kharkov", "slug": "universitet", "name": "Университет", "city": "Харьков",
        "description": "Команда КВН Харьковского университета, участник Высшей украинской лиги.",
        "sources": ["https://kvn.ru/news/4008"], "aliases": [], "seasons": [{
            "path": "kvn/vul/vul-2007", "names": ["Университет"], "slugs": ["universitet", ""],
            "cities": ["Харьков", ""], "expected_refs": 3}]}]}


def fixture(*, teams=None, games=2, name="Университет", slug="universitet", city="Харьков", year=2007):
    teams = list(teams or [OTHER])
    ref = {"name": name, "slug": slug, "city": city, "custom_ref": {"keep": True}}
    page = {"_id": f"page-{year}", "full_path": f"kvn/vul/vul-{year}", "status": "published",
            "modules": [{"id": "archive", "data": {"content": "<p>Не изменять</p>"}}], "team_ids": [OTHER["_id"]],
            "season_data": {"year": year, "all_teams": [ref, {"name": OTHER["name"], "slug": OTHER["slug"], "city": "Киев"}],
                            "winners": [], "stages": [{"name": "1/4 финала", "games": [
                                {"id": f"game-{year}-{i}", "name": f"Игра {i + 1}", "date": f"{year}-04-01", "teams": [
                                    {"team_name": name, "team_slug": slug, "city": city, "total": 9.6, "place": 2,
                                     "scores": {"Приветствие": 4.8}, "passed": True, "is_additional": True,
                                     "custom_result": ["не удалять"]},
                                    {"team_name": OTHER["name"], "team_slug": OTHER["slug"], "city": "Киев", "total": 10, "place": 1}
                                ]} for i in range(games)]}]}}
    season = legacy_to_season(page, {"_id": "vul-tournament", "show": "kvn", "slug": "vul"}, TeamLookup(teams))
    rows = build_participations(season)
    for row in rows:
        if row["kind"] == "game":
            row["review_note"] = "Ручное дополнение"
    rows.append({"_id": "role-row", "season_id": season["_id"], "kind": "role", "name": "Ведущий", "person_id": "person"})
    return teams, [season], [page], rows


def fixed(plan, collection):
    return next(s["fixed"] for s in plan["sources"] if s["collection"] == collection)


def _set(document, path, value):
    parts = path.split(".")
    cursor = document
    for part in parts[:-1]:
        cursor = cursor[int(part)] if isinstance(cursor, list) else cursor[part]
    if isinstance(cursor, list):
        cursor[int(parts[-1])] = copy.deepcopy(value)
    else:
        cursor[parts[-1]] = copy.deepcopy(value)


def project(state, plan, *, cards=True, collections=("seasons", "kvn"), derived=True):
    """Имитация завершённого префикса apply, включая остановку между зеркалами."""
    teams, seasons, pages, rows = copy.deepcopy(state)
    if cards:
        teams.extend(repair._card_stub(spec) for spec in plan["creations"])
    for source in plan["sources"]:
        if source["collection"] not in collections:
            continue
        documents = seasons if source["collection"] == "seasons" else pages
        doc = next(d for d in documents if d["_id"] == source["original"]["_id"])
        for change in source["changes"]:
            _set(doc, change["field"], change["after"])
    if derived:
        by_id = {r["_id"]: r for r in rows}
        for item in plan["derived"]:
            by_id.update({r["_id"]: copy.deepcopy(r) for r in item["upserts"]})
            for row in item["remove"]:
                by_id.pop(row["_id"], None)
        rows = list(by_id.values())
    return teams, seasons, pages, rows


def test_catalog_creates_one_published_card_and_preserves_protocol_and_modules():
    state = fixture()
    before = copy.deepcopy(state)
    config = package()
    plan = repair.build_catalog_plan(config, *state)
    assert not plan["report"]["unresolved"]
    assert len(plan["creations"]) == 1
    assert plan["report"]["creations"][0]["status"] == "published"
    target = repair.team_id(config["teams"][0])
    canonical, legacy = fixed(plan, "seasons"), fixed(plan, "kvn")
    for result in [g["results"][0] for g in canonical["stages"][0]["games"]]:
        assert (result["team_id"], result["legacy_team_id"], result["slug"]) == (target, target, "universitet")
        assert (result["total"], result["place"], result["scores"], result["passed"], result["is_additional"]) == (9.6, 2, {"Приветствие": 4.8}, True, True)
        assert result["extra"]["custom_result"] == ["не удалять"]
    assert canonical["teams"][0]["extra"]["team_id"] == target
    assert legacy["modules"] == state[2][0]["modules"]
    assert legacy["team_ids"] == state[2][0]["team_ids"]
    roundtrip = season_to_legacy(canonical)
    assert roundtrip["all_teams"][0]["team_id"] == target
    assert roundtrip["stages"][0]["games"][0]["teams"][0]["team_id"] == target
    affected_rows = plan["derived"][0]["upserts"]
    assert len(affected_rows) == 3
    assert next(r for r in affected_rows if r["kind"] == "season")["games_played"] == 2
    assert all(r["review_note"] == "Ручное дополнение" for r in affected_rows if r["kind"] == "game")
    assert not any(r.get("team_id") == OTHER["_id"] or r["kind"] == "role" for r in affected_rows)
    assert state == before


def test_retry_from_card_one_mirror_both_mirrors_or_partial_derived_converges():
    state, config = fixture(), package()
    first = repair.build_catalog_plan(config, *state)
    stages = [project(state, first, collections=(), derived=False),
              project(state, first, collections=("seasons",), derived=False),
              project(state, first, collections=("kvn",), derived=False),
              project(state, first, derived=False), project(state, first)]
    partial = project(state, first, derived=False)
    partial[3].append(copy.deepcopy(first["derived"][0]["upserts"][0]))
    stages.append(partial)
    for interrupted in stages:
        # Между apply и повтором можно выполнить любое число dry-run без старого отчёта.
        plan = repair.build_catalog_plan(config, *interrupted)
        assert not plan["report"]["unresolved"]
        assert not plan["creations"]
        assert repair.build_catalog_plan(config, *interrupted)["report"]["summary"] == plan["report"]["summary"]
        final = project(interrupted, plan)
        again = repair.build_catalog_plan(config, *final)
        assert not again["report"]["unresolved"]
        assert not again["creations"] and not again["sources"] and not again["derived"]


def test_source_foreign_ids_person_and_hidden_ids_block_every_write():
    for where, field in (("canonical", "team_id"), ("canonical", "legacy_team_id"),
                         ("legacy", "team_id"), ("extra", "team_id"), ("canonical", "person_id")):
        state = fixture()
        result = state[1][0]["stages"][0]["games"][0]["results"][0]
        if where == "legacy":
            result = state[2][0]["season_data"]["stages"][0]["games"][0]["teams"][0]
        elif where == "extra":
            result = result["extra"]
        result[field] = "foreign-id"
        plan = repair.build_catalog_plan(package(), *state)
        assert plan["report"]["unresolved"]
        assert not plan["creations"] and not plan["sources"] and not plan["derived"]


def test_collision_with_kvn_blocks_but_same_slug_show_is_untouched():
    for collision in ({"_id": "foreign", "slug": "universitet", "name": "Другая", "facts": {"Город": "Иной"}},
                      {"_id": "foreign", "slug": "another", "name": "Университет", "facts": {"Город": "Харьков"}}):
        state = fixture(teams=[OTHER, collision])
        assert repair.build_catalog_plan(package(), *state)["report"]["unresolved"]
    show_team = {"_id": "show-team", "show_id": "show", "team_type": "show", "slug": "universitet", "name": "Университет", "facts": {"Город": "Харьков"}}
    state = fixture(teams=[OTHER, show_team])
    assert not repair.build_catalog_plan(package(), *state)["report"]["unresolved"]
    assert state[0][1] == show_team


def test_existing_card_cleaning_uses_exact_selector_and_retry_does_not_expand():
    card = repair._card_stub(package()["teams"][0])
    state = fixture(teams=[OTHER, card])
    bad_name = "Университет — 9,6"
    state[1][0]["stages"][0]["games"][1]["results"][0].update(name=bad_name, slug="", city="", team_id=None, legacy_team_id=None)
    state[2][0]["season_data"]["stages"][0]["games"][1]["teams"][0].update(team_name=bad_name, team_slug="", city="")
    state = (*state[:3], build_participations(state[1][0]))
    config = package()
    spec = config["teams"][0]
    spec["existing_id"] = card["_id"]
    scope = spec["seasons"][0]
    scope.update(names=[bad_name], slugs=[""], cities=[""], expected_refs=1,
                 display_name="Университет", reference_city="Харьков", selector={"game_id": "game-2007-1", "result_index": 0})
    plan = repair.build_catalog_plan(config, *state)
    assert not plan["report"]["unresolved"] and not plan["creations"]
    assert len(plan["report"]["matches"]) == 1
    final = project(state, plan)
    assert final[1][0]["stages"][0]["games"][0] == state[1][0]["stages"][0]["games"][0]
    assert not repair.build_catalog_plan(config, *final)["sources"]


def test_game_link_repair_preserves_manual_protocol_in_selected_and_other_games_on_retry():
    config = package()
    spec = config["teams"][0]
    card = repair._card_stub(spec)
    state = fixture(teams=[OTHER, card])
    spec["existing_id"] = card["_id"]
    spec["seasons"][0].update(expected_refs=1, selector={"game_id": "game-2007-0", "result_index": 0})
    selected = next(r for r in state[3] if r["kind"] == "game" and r["game_id"] == "game-2007-0" and r["team_id"] == card["_id"])
    # Разрыв старой привязки существует только у выбранного результата; протокол
    # в derived отредактирован вручную и отличается от canonical.
    selected.update(team_id=None, participant_key="slug:universitet", total=99.1, place=7, scores={"Ручная оценка": 99.1},
                    passed=False, is_winner=True, is_additional=False, date="дата вручную", participants_count=42)
    unselected = next(r for r in state[3] if r["kind"] == "game" and r["game_id"] == "game-2007-1" and r["team_id"] == card["_id"])
    unselected.update(total=88, place=8, scores={"Не изменять": 88}, passed=False, game_name="Ручное название")
    before_selected, before_unselected = copy.deepcopy(selected), copy.deepcopy(unselected)
    for _ in range(2):
        plan = repair.build_catalog_plan(config, *state)
        assert not plan["report"]["unresolved"]
        assert not any(r["_id"] == unselected["_id"] for d in plan["derived"] for r in d["upserts"])
        state = project(state, plan)
        current = next(r for r in state[3] if r["_id"] == selected["_id"])
        assert current == {**before_selected, "team_id": card["_id"], "participant_key": f"team:{card['_id']}"}
        assert next(r for r in state[3] if r["_id"] == unselected["_id"]) == before_unselected
    assert not repair.build_catalog_plan(config, *state)["derived"]


def test_previous_id_moves_only_selected_rows_and_preserves_other_appearances():
    state = fixture(teams=[OTHER, PREVIOUS], name="Все свои", slug="vse-svoi", city="Краснодон")
    original = copy.deepcopy(state)
    config = package()
    spec = config["teams"][0]
    spec.update(key="vse-svoi-tambov", slug="vse-svoi-tambov", name="Все свои", city="Тамбов")
    base = {"path": "kvn/vul/vul-2007", "names": ["Все свои"], "slugs": ["vse-svoi"], "cities": ["Краснодон"],
            "expected_refs": 1, "previous_id": PREVIOUS["_id"], "reference_city": "Тамбов"}
    spec["seasons"] = [{**base, "selector": {"roster_index": 0}},
                       {**base, "selector": {"game_id": "game-2007-0", "result_index": 0}}]
    plan = repair.build_catalog_plan(config, *state)
    assert not plan["report"]["unresolved"]
    canonical = fixed(plan, "seasons")
    assert canonical["stages"][0]["games"][1] == original[1][0]["stages"][0]["games"][1]
    old_summary = next(r for r in plan["derived"][0]["upserts"] if r["kind"] == "season" and r["team_id"] == PREVIOUS["_id"])
    assert old_summary["games_played"] == 1 and not old_summary["in_season_list"]
    assert not any(r.get("team_id") == PREVIOUS["_id"] for r in plan["derived"][0]["remove"])
    final = project(state, plan)
    assert final[0][1] == PREVIOUS
    assert not repair.build_catalog_plan(config, *final)["report"]["unresolved"]
    assert not repair.build_catalog_plan(config, *final)["derived"]


def test_roster_selector_survives_removal_before_row_and_rejects_ambiguous_match():
    state = fixture(teams=[OTHER, PREVIOUS], name="Все свои", slug="vse-svoi", city="Краснодон", games=1)
    config = package()
    spec = config["teams"][0]
    spec.update(key="vse-svoi-tambov", slug="vse-svoi-tambov", name="Все свои", city="Тамбов")
    scope = {"path": "kvn/vul/vul-2007", "names": ["Все свои"], "slugs": ["vse-svoi"], "cities": ["Краснодон"],
             "expected_refs": 1, "previous_id": PREVIOUS["_id"], "reference_city": "Тамбов", "selector": {"kind": "roster"}}
    spec["seasons"] = [scope]
    canonical, raw = state[1][0]["teams"], state[2][0]["season_data"]["all_teams"]
    canonical.insert(0, {"name": "Посторонняя строка", "slug": "phantom", "team_id": None})
    raw.insert(0, {"name": "Посторонняя строка", "slug": "phantom"})
    assert not repair.build_catalog_plan(config, *state)["report"]["unresolved"]
    canonical.pop(0)
    raw.pop(0)
    plan = repair.build_catalog_plan(config, *state)
    assert not plan["report"]["unresolved"]
    final = project(state, plan)
    assert not repair.build_catalog_plan(config, *final)["sources"]
    canonical.append(copy.deepcopy(canonical[0]))
    raw.append(copy.deepcopy(raw[0]))
    assert repair.build_catalog_plan(config, *state)["report"]["unresolved"]


def test_removed_placeholder_extra_fields_survive_and_conflicts_block():
    state, config = fixture(), package()
    old = next(r for r in state[3] if r["kind"] == "season" and r["slug"] == "universitet")
    old["editorial_metadata"] = {"source": "manual"}
    plan = repair.build_catalog_plan(config, *state)
    assert not plan["report"]["unresolved"]
    new = next(r for r in plan["derived"][0]["upserts"] if r["kind"] == "season")
    assert new["editorial_metadata"] == old["editorial_metadata"]
    # После частичной записи нового итога несовместимые ручные поля нельзя молча затереть.
    partial = project(state, plan, derived=False)
    partial[3].append({**new, "editorial_metadata": {"source": "other"}})
    blocked = repair.build_catalog_plan(config, *partial)
    assert blocked["report"]["unresolved"] and not blocked["derived"]


def test_all_missing_selector_count_wrong_league_or_mirror_block():
    for mutation in ("count", "selector", "league", "mirror", "hidden_slug", "derived_foreign",
                     "derived_show", "derived_tournament_id", "derived_tournament_slug"):
        config, state = package(), fixture()
        scope = config["teams"][0]["seasons"][0]
        if mutation == "count":
            scope["expected_refs"] += 1
        elif mutation == "selector":
            scope.update(expected_refs=1, selector={"game_id": "missing", "result_index": 0})
        elif mutation == "league":
            state[1][0]["tournament_slug"] = "vl-kvn"
        elif mutation == "mirror":
            state[2][0]["season_data"]["stages"][0]["games"][0]["teams"][0]["team_name"] = "Чужая команда"
        elif mutation == "hidden_slug":
            state[1][0]["teams"][0]["extra"]["slug"] = "other"
        elif mutation == "derived_foreign":
            row = next(r for r in state[3] if r["kind"] == "game" and r["slug"] == "universitet")
            row["participant_key"] = "team:other-team"
        elif mutation.startswith("derived_"):
            row = next(r for r in state[3] if r["kind"] == "game" and r["slug"] == "universitet")
            row[mutation.removeprefix("derived_")] = "foreign-show-or-league"
        plan = repair.build_catalog_plan(config, *state)
        assert plan["report"]["unresolved"], mutation
        assert not plan["sources"] and not plan["creations"] and not plan["derived"]


def test_card_without_structured_season_is_allowed_and_has_no_participations():
    config = package()
    config["teams"][0]["seasons"] = []
    plan = repair.build_catalog_plan(config, [OTHER], [], [], [])
    assert not plan["report"]["unresolved"]
    assert len(plan["creations"]) == 1 and not plan["sources"] and not plan["derived"]
    final = project(([OTHER], [], [], []), plan)
    assert not repair.build_catalog_plan(config, *final)["creations"]


def test_model_uses_normal_scaffold_sources_and_real_published_status():
    spec = package()["teams"][0]
    model = repair.make_team_model(spec)
    doc = model.model_dump(by_alias=True)
    assert doc["_id"] == repair.team_id(spec) and doc["status"] == "published"
    assert doc["show_id"] is None and doc["team_type"] == "kvn"
    assert doc["facts"]["Город"] == "Харьков" and doc["facts"]["Капитан"] == "—"
    assert doc["primary_tag"] == "Университет (Харьков)"
    assert doc["seo"]["meta_description"] == spec["description"]
    intro = next(m for m in doc["modules"] if m["type"] == "text_block" and not m["data"].get("title"))
    assert spec["sources"][0] in intro["data"]["content"] and spec["description"] in intro["data"]["content"]
    assert [m["id"] for m in doc["modules"]] == [m["id"] for m in repair.make_team_model(spec).model_dump()["modules"]]


class Cursor:
    def __init__(self, rows):
        self.rows = rows

    async def to_list(self, _):
        return copy.deepcopy(self.rows)


def matches(document, query):
    return all((key not in document if value == {"$exists": False} else document.get(key) == value)
               for key, value in query.items())


class Collection:
    def __init__(self, rows):
        self.rows = copy.deepcopy(rows)
        self.writes = 0
        self.fail_write = None

    def find(self, query):
        return Cursor([r for r in self.rows if matches(r, query)])

    async def find_one(self, query):
        return next((copy.deepcopy(r) for r in self.rows if matches(r, query)), None)

    def check_write(self):
        self.writes += 1
        if self.fail_write == self.writes:
            raise RuntimeError("Остановка теста")

    async def update_one(self, query, update):
        self.check_write()
        row = next((r for r in self.rows if matches(r, query)), None)
        if row is not None:
            for key, value in update["$set"].items():
                _set(row, key, value)
        return SimpleNamespace(matched_count=int(row is not None))

    async def replace_one(self, query, replacement, upsert=False):
        assert not upsert
        self.check_write()
        row = next((r for r in self.rows if matches(r, query)), None)
        if row is not None:
            self.rows[self.rows.index(row)] = copy.deepcopy(replacement)
        return SimpleNamespace(matched_count=int(row is not None))

    async def insert_one(self, row):
        self.check_write()
        if any(r["_id"] == row["_id"] for r in self.rows):
            raise RuntimeError("DuplicateKey")
        self.rows.append(copy.deepcopy(row))

    async def delete_one(self, query):
        self.check_write()
        row = next((r for r in self.rows if matches(r, query)), None)
        if row is not None:
            self.rows.remove(row)
        return SimpleNamespace(deleted_count=int(row is not None))

    async def index_information(self):
        return {"show_id_1_slug_1": {"key": [("show_id", 1), ("slug", 1)], "unique": True}}


class Database:
    def __init__(self, state):
        self.teams, self.seasons, self.kvn, self.participations = [Collection(rows) for rows in state]

    def __getitem__(self, key):
        return getattr(self, key)

    def state(self):
        return tuple(copy.deepcopy(getattr(self, name).rows) for name in ("teams", "seasons", "kvn", "participations"))


def apply(db, plan):
    async def create(database, spec):
        await database.teams.insert_one(repair._card_stub(spec))
    with ExitStack() as stack:
        stack.enter_context(patch.object(repair, "_create_card", create))
        stack.enter_context(patch.object(repair, "write_report"))
        stack.enter_context(patch("scripts.repair_kvn_team_links.write_report"))
        asyncio.run(repair.apply_catalog_plan(db, plan, Path("unused-report.json")))


def test_writer_partial_failure_can_be_replanned_and_replayed_without_duplicates():
    for failure_collection, failure_number in (("teams", 1), ("kvn", 1), ("participations", 1), ("participations", 2)):
        state, config = fixture(), package()
        db = Database(state)
        collection = getattr(db, failure_collection)
        collection.fail_write = failure_number
        plan = repair.build_catalog_plan(config, *state)
        with pytest.raises(RuntimeError, match="Остановка теста"):
            apply(db, plan)
        assert plan["report"]["status"] == "interrupted"
        collection.fail_write = None
        retry = repair.build_catalog_plan(config, *db.state())
        assert not retry["report"]["unresolved"]
        apply(db, retry)
        assert retry["report"]["status"] == "complete"
        final = repair.build_catalog_plan(config, *db.state())
        assert not final["sources"] and not final["derived"] and not final["creations"]
        assert len([t for t in db.teams.rows if t["slug"] == "universitet"]) == 1
        assert next(r for r in db.participations.rows if r["_id"] == "role-row") == state[3][-1]


def test_writer_preflight_cas_and_derived_cas_preserve_concurrent_changes():
    state, config = fixture(), package()
    for kind in ("source", "target", "derived"):
        db = Database(state)
        plan = repair.build_catalog_plan(config, *state)
        if kind == "source":
            db.seasons.rows[0]["page_id"] = "foreign-page"
        elif kind == "target":
            db.teams.rows.append(repair._card_stub(config["teams"][0]))
        else:
            row = next(r for r in db.participations.rows if r["kind"] == "game" and r["slug"] == "universitet")
            row["review_note"] = "Изменено параллельно"
        before = db.state()
        with pytest.raises((RuntimeError, ValueError)):
            apply(db, plan)
        assert plan["report"]["status"] == "interrupted"
        if kind in ("source", "target"):
            assert db.state() == before
        else:
            assert next(r for r in db.participations.rows if r["_id"] == row["_id"])["review_note"] == "Изменено параллельно"
            assert any(r["participant_key"] == "slug:universitet" and r["kind"] == "season" for r in db.participations.rows)


def test_writer_requires_unique_slug_index_and_does_not_apply_unresolved():
    state = fixture()
    plan = repair.build_catalog_plan(package(), *state)
    db = Database(state)
    async def indexes():
        return {}
    db.teams.index_information = indexes
    with pytest.raises(ValueError, match="индекса"):
        apply(db, plan)
    assert db.state() == state
    blocked_state = fixture()
    blocked_state[1][0]["teams"][0]["team_id"] = "foreign"
    blocked = repair.build_catalog_plan(package(), *blocked_state)
    with pytest.raises(ValueError, match="unresolved"):
        apply(Database(blocked_state), blocked)


def test_exact_previous_id_requires_selector_and_outside_league_scope_is_rejected():
    for alteration in ("previous", "outside", "description_selector"):
        config = package()
        scope = config["teams"][0]["seasons"][0]
        if alteration == "previous":
            scope["previous_id"] = PREVIOUS["_id"]
        elif alteration == "outside":
            scope["path"] = "kvn/vl-kvn/vl-2007"
        else:
            scope["display_name"] = "Новое имя"
        with pytest.raises(ValueError):
            repair.build_catalog_plan(config, *fixture())
