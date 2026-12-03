"""Исправление ссылок КВН требует согласия исторического имени и адреса."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from pymongo.errors import DuplicateKeyError

from services.competitions import (
    TeamLookup, apply_season_update, build_participations, legacy_to_season,
    plan_kvn_team_link_repairs, season_to_legacy,
)
from scripts.repair_kvn_team_links import apply_repair_plan, build_repair_plan, main, write_report


TEAMS = [
    {"_id": "right", "slug": "soyuz", "title": "Союз", "aliases": ["Тюменский Союз"]},
    {"_id": "wrong", "slug": "other", "title": "Другая команда"},
]
TOURNAMENT = {"_id": "league", "slug": "vl-kvn", "show": "kvn"}


def page():
    return {
        "_id": "page", "full_path": "kvn/vl-kvn/vl-2012", "title": "Сезон 2012",
        "season_data": {"year": 2012, "winners": [{"slug": "soyuz", "name": "Союз"}],
                        "custom": {"untouched": True}, "prev_season": "vl-2011",
                        "stages": [{"name": "Финал", "games": [{
                            "id": "final", "date": "2012-12-01", "notes": "Сохранить",
                            "teams": [{"team_id": "wrong", "team_slug": "soyuz",
                                       "team_name": "Тюменский Союз", "total": 17.5,
                                       "scores": {"Приветствие": 5}, "place": 1,
                                       "is_winner": True, "extra_result": [1, 2]}],
                        }]}]},
    }


class LinkRegressionTests(unittest.TestCase):
    def test_legacy_sync_overrides_foreign_id_only_with_confirmed_name_and_slug(self):
        original = page()
        season = legacy_to_season(original, TOURNAMENT, TeamLookup(TEAMS))
        result = season["stages"][0]["games"][0]["results"][0]
        self.assertEqual(result["team_id"], "right")
        self.assertEqual(result["legacy_team_id"], "right")
        self.assertEqual(season_to_legacy(season)["stages"][0]["games"][0]["teams"][0]["team_id"], "right")
        self.assertEqual(original["season_data"]["stages"][0]["games"][0]["teams"][0]["team_id"], "wrong")

    def test_editor_cannot_restore_stale_legacy_id(self):
        season = legacy_to_season(page(), TOURNAMENT, TeamLookup(TEAMS))
        result = season["stages"][0]["games"][0]["results"][0]
        result.update(team_id="wrong", legacy_team_id="wrong")
        updated = apply_season_update(season, {"stages": season["stages"]}, TeamLookup(TEAMS))
        fixed = updated["stages"][0]["games"][0]["results"][0]
        self.assertEqual(fixed["team_id"], "right")
        self.assertEqual(fixed["legacy_team_id"], "right")

    def test_disputed_name_preserves_current_link(self):
        original = page()
        original["season_data"]["stages"][0]["games"][0]["teams"][0]["team_name"] = "Неизвестная"
        season = legacy_to_season(original, TOURNAMENT, TeamLookup(TEAMS))
        self.assertEqual(season["stages"][0]["games"][0]["results"][0]["team_id"], "wrong")

    def test_legacy_plan_changes_only_id_and_is_idempotent(self):
        original = page()
        fixed, changes, issues = plan_kvn_team_link_repairs(original, TeamLookup(TEAMS), legacy=True)
        expected = copy.deepcopy(original)
        expected["season_data"]["stages"][0]["games"][0]["teams"][0]["team_id"] = "right"
        self.assertEqual(fixed, expected)
        self.assertEqual(len(changes), 1)
        self.assertFalse(issues)
        self.assertEqual(plan_kvn_team_link_repairs(fixed, TeamLookup(TEAMS), legacy=True)[1], [])

    def test_duplicate_name_or_slug_and_other_show_are_not_confirmation(self):
        original = page()
        for duplicate in [
            {"_id": "duplicate", "slug": "another", "aliases": ["Тюменский Союз"]},
            {"_id": "duplicate", "slug": "soyuz", "title": "Иная"},
        ]:
            fixed, changes, issues = plan_kvn_team_link_repairs(original, TeamLookup(TEAMS + [duplicate]), legacy=True)
            self.assertEqual(fixed, original)
            self.assertFalse(changes)
            self.assertEqual(issues[0]["conflict_type"], "id_slug_conflict")
        only_show = TeamLookup([dict(TEAMS[0], show_id="show"), TEAMS[1]])
        self.assertFalse(only_show.link_evidence("soyuz", "Тюменский Союз")["target_id"])

    def test_normalization_and_exact_city_suffix(self):
        lookup = TeamLookup([
            {"_id": "right", "slug": "tt", "title": "Т. Т.", "facts": {"Город": "Орёл"}},
            {"_id": "other", "slug": "other", "title": "Другая"},
        ])
        for name in ["«ТТ»", "т. т.", "ТТ (Орёл)", "Т.Т. (<div>Орел</div>)"]:
            self.assertEqual(lookup.link_evidence("tt", name)["target_id"], "right", name)
        for name in ["ТТ (Томск)", "ТТ (старая команда)", "ТТ (Орёл) (Томск)"]:
            self.assertIsNone(lookup.link_evidence("tt", name)["target_id"], name)
        no_city = TeamLookup([{"_id": "right", "slug": "tt", "title": "ТТ"}])
        self.assertIsNone(no_city.link_evidence("tt", "ТТ (Орёл)")["target_id"])

    def test_aligned_id_with_unconfirmed_name_is_distinct_from_id_conflict(self):
        original = page()
        result = original["season_data"]["stages"][0]["games"][0]["teams"][0]
        result.update(team_id="right", team_name="Другая команда")
        fixed, changes, issues = plan_kvn_team_link_repairs(original, TeamLookup(TEAMS), legacy=True)
        self.assertEqual(fixed, original)
        self.assertFalse(changes)
        self.assertEqual(issues[0]["conflict_type"], "aligned_id_name_unconfirmed")

    def test_plan_repairs_both_sources_rebuilds_affected_derived_and_preserves_roles(self):
        original = page()
        # Воспроизводим старый resolver: нет имён в lookup, поэтому выигрывает чужой ID.
        old_lookup = TeamLookup([{"_id": t["_id"], "slug": t["slug"]} for t in TEAMS])
        old_season = legacy_to_season(original, TOURNAMENT, old_lookup)
        old_rows = build_participations(old_season)
        role = {"_id": "role", "season_id": old_season["_id"], "kind": "role", "person_id": "untouched"}
        unrelated = {"_id": "unrelated", "season_id": "another-season", "kind": "game", "custom": 1}
        plan = build_repair_plan(TeamLookup(TEAMS), [old_season], [original], old_rows + [role, unrelated])
        self.assertEqual(plan["report"]["summary"]["visible_game_discrepancies"], 1)
        self.assertEqual(plan["report"]["summary"]["source_id_fields"], 3)
        self.assertEqual(len(plan["derived"]), 1)
        item = plan["derived"][0]
        self.assertNotIn(role, item["upserts"] + item["remove"])
        self.assertNotIn(unrelated, item["upserts"] + item["remove"])
        fixed_sources = {source["collection"]: source["fixed"] for source in plan["sources"]}
        final_rows = {r["_id"]: r for r in old_rows + [role, unrelated]}
        final_rows.update({r["_id"]: r for r in item["upserts"]})
        for row in item["remove"]:
            final_rows.pop(row["_id"])
        second = build_repair_plan(TeamLookup(TEAMS), [fixed_sources["seasons"]], [fixed_sources["kvn"]], list(final_rows.values()))
        self.assertFalse(second["sources"])
        self.assertFalse(second["derived"])
        game_row = next(r for r in final_rows.values() if r.get("season_id") == old_season["_id"] and r["kind"] == "game")
        self.assertEqual(game_row["team_id"], "right")
        self.assertEqual(game_row["scores"], {"Приветствие": 5})
        self.assertEqual(game_row["total"], 17.5)
        self.assertEqual(game_row["date"], "2012-12-01")
        self.assertTrue(game_row["is_winner"])

    def test_hidden_stale_legacy_id_is_repaired_and_counted(self):
        season = legacy_to_season(page(), TOURNAMENT, TeamLookup(TEAMS))
        season["stages"][0]["games"][0]["results"][0]["legacy_team_id"] = "wrong"
        plan = build_repair_plan(TeamLookup(TEAMS), [season], [], build_participations(season))
        self.assertEqual(plan["report"]["summary"]["visible_game_discrepancies"], 0)
        self.assertEqual(plan["report"]["summary"]["hidden_legacy_id_fields"], 1)
        self.assertEqual(plan["report"]["summary"]["source_id_fields"], 1)

    def test_resume_rebuilds_incomplete_derived_even_when_sources_already_fixed(self):
        season = legacy_to_season(page(), TOURNAMENT, TeamLookup(TEAMS))
        rows = build_participations(season)
        # Прерывание между upsert и удалением устаревшего итога.
        rows.append({"_id": "stale", "kind": "season", "season_id": season["_id"],
                     "team_id": "wrong", "slug": "other", "name": "Другая команда"})
        plan = build_repair_plan(TeamLookup(TEAMS), [season], [], rows, rebuild_season_ids=(season["_id"],))
        self.assertFalse(plan["sources"])
        self.assertEqual([r["_id"] for r in plan["derived"][0]["remove"]], ["stale"])


class FakeCollection:
    """Минимальные Mongo CAS/insert semantics, включая конкурентный duplicate key."""

    def __init__(self, documents=()):
        self.documents = {d["_id"]: copy.deepcopy(d) for d in documents}
        self.writes = 0
        self.fail_delete_once = False

    @staticmethod
    def matches(document, query):
        for key, value in query.items():
            actual = document.get(key)
            if isinstance(value, dict) and "$exists" in value:
                if (key in document) != value["$exists"]:
                    return False
            elif isinstance(value, dict) and "$in" in value:
                if actual not in value["$in"]:
                    return False
            elif actual != value:
                return False
        return True

    def find(self, query, projection=None):
        documents = [copy.deepcopy(d) for d in self.documents.values() if self.matches(d, query)]
        return SimpleNamespace(to_list=AsyncMock(return_value=documents))

    async def find_one(self, query):
        return next((copy.deepcopy(d) for d in self.documents.values() if self.matches(d, query)), None)

    async def replace_one(self, query, document, upsert=False):
        old = await self.find_one(query)
        if old is not None:
            self.documents[old["_id"]] = copy.deepcopy(document)
            self.writes += 1
            return SimpleNamespace(matched_count=1)
        if upsert:
            await self.insert_one(document)
        return SimpleNamespace(matched_count=0)

    async def insert_one(self, document):
        if document["_id"] in self.documents:
            raise DuplicateKeyError("Конкурентная вставка")
        self.documents[document["_id"]] = copy.deepcopy(document)
        self.writes += 1
        return SimpleNamespace(inserted_id=document["_id"])

    async def delete_one(self, query):
        if self.fail_delete_once:
            self.fail_delete_once = False
            raise RuntimeError("Прерывание перед удалением")
        old = await self.find_one(query)
        if old is None:
            return SimpleNamespace(deleted_count=0)
        del self.documents[old["_id"]]
        self.writes += 1
        return SimpleNamespace(deleted_count=1)


class FakeDatabase:
    def __init__(self, season, rows):
        self.teams = FakeCollection(TEAMS)
        self.seasons = FakeCollection([season])
        self.kvn = FakeCollection()
        self.participations = FakeCollection(rows)

    def __getitem__(self, name):
        return getattr(self, name)


def derived_repair_fixture():
    original = page()
    original["season_data"]["winners"] = []
    old_lookup = TeamLookup([{"_id": t["_id"], "slug": t["slug"]} for t in TEAMS])
    old_season = legacy_to_season(original, TOURNAMENT, old_lookup)
    fixed = legacy_to_season(original, TOURNAMENT, TeamLookup(TEAMS))
    rows = build_participations(old_season)
    for row in rows:
        if row["kind"] == "season":
            # После исправления игр этот лишний итог сам по себе уже не выглядит ID↔slug конфликтом.
            row.update(slug="other", name="Другая команда")
    plan = build_repair_plan(TeamLookup(TEAMS), [fixed], [], rows)
    return fixed, rows, plan


class ApplySafetyTests(unittest.IsolatedAsyncioTestCase):
    async def test_apply_preserves_concurrent_insert_and_stops_before_deletion(self):
        season, rows, plan = derived_repair_fixture()
        item = plan["derived"][0]
        missing = next(row for row in item["upserts"] if row["_id"] not in item["existing"])
        concurrent = {**missing, "name": "Свежая конкурентная запись", "new_content": True}
        db = FakeDatabase(season, rows + [concurrent])
        with tempfile.TemporaryDirectory() as folder:
            report_path = Path(folder) / "repair.json"
            with self.assertRaises(DuplicateKeyError):
                await apply_repair_plan(db, plan, report_path)
            self.assertEqual(json.loads(report_path.read_text(encoding="utf-8"))["status"], "interrupted")
        self.assertEqual(db.participations.documents[concurrent["_id"]], concurrent)
        self.assertTrue(all(row["_id"] in db.participations.documents for row in item["remove"]))

    async def test_interrupted_then_dry_run_then_apply_finishes_pending_deletion(self):
        season, rows, plan = derived_repair_fixture()
        db = FakeDatabase(season, rows)
        db.participations.fail_delete_once = True
        with tempfile.TemporaryDirectory() as folder:
            report_path = Path(folder) / "repair.json"
            with self.assertRaisesRegex(RuntimeError, "Прерывание"):
                await apply_repair_plan(db, plan, report_path)
            self.assertEqual(json.loads(report_path.read_text(encoding="utf-8"))["status"], "interrupted")
            without_resume = build_repair_plan(TeamLookup(TEAMS), [season], [], list(db.participations.documents.values()))
            self.assertFalse(without_resume["derived"], "Возобновление должно опираться на checkpoint")
            writes = db.participations.writes
            with patch("utils.database.get_db", AsyncMock(return_value=db)), patch("utils.database.close_db", AsyncMock()):
                await main(SimpleNamespace(apply=False, report=report_path))
                checkpoint = json.loads(report_path.read_text(encoding="utf-8"))
                self.assertEqual(checkpoint["status"], "planned")
                self.assertEqual(checkpoint["resumed_season_ids"], [season["_id"]])
                self.assertTrue(checkpoint["derived_changes"][0]["remove_ids"])
                self.assertEqual(db.participations.writes, writes)
                await main(SimpleNamespace(apply=True, report=report_path))
            self.assertEqual(json.loads(report_path.read_text(encoding="utf-8"))["status"], "complete")
        expected = {row["_id"]: row for row in build_participations(season)}
        self.assertEqual(db.participations.documents, expected)

    async def test_checkpoint_failure_keeps_previous_valid_report(self):
        with tempfile.TemporaryDirectory() as folder:
            report_path = Path(folder) / "repair.json"
            previous = {"status": "interrupted", "pending": ["season"]}
            write_report(report_path, previous)
            with patch.object(Path, "replace", side_effect=OSError("Ошибка файловой системы")):
                with self.assertRaises(OSError):
                    write_report(report_path, {"status": "applying"})
            self.assertEqual(json.loads(report_path.read_text(encoding="utf-8")), previous)
            self.assertEqual(list(Path(folder).iterdir()), [report_path])


if __name__ == "__main__":
    unittest.main()
