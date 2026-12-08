"""Удалить подтверждённые ошибочные записи в составах ВУЛ 2005, 2006 и 2010 годов."""
import argparse
import asyncio
import copy
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.repair_kvn_lineups import apply_lineup_plan
from scripts.repair_kvn_team_links import write_report
from scripts.repair_vul_team_catalog import _load_live
from services.competitions import build_participations, stable_id


RULES = (
    (2005, "sbornaya-guu-i-misis", "Сборная ГУУ и МИСиС", "Москва", "—", "МИСиС, Москва"),
    (2006, "sbornaya-blagoveshhenska", "Сборная Благовещенска", "Благовещенск", "2020", "Запорожье — Бердянск"),
    (2010, "bombaleila", "Бомбалейла", "Москва, Мытищи", "2012", "Бомба, Млинов"),
)


def _matches(ref, tid, slug, name):
    if isinstance(ref, str):
        return ref.strip().casefold() in {str(tid).casefold(), slug.casefold(), name.casefold()}
    return isinstance(ref, dict) and (
        ref.get("slug", ref.get("team_slug")) == slug or ref.get("team_id") == tid
        or ref.get("legacy_team_id") == tid or ref.get("name", ref.get("team_name")) == name)


def build_plan(teams, seasons, pages, participations):
    sources, derived, targets = [], [], []
    for year, slug, name, city, founding, archive_entry in RULES:
        path = f"kvn/vul/vul-{year}"
        team, = [t for t in teams if t.get("slug") == slug and not t.get("show_id")]
        tid = team["_id"]
        if (team.get("name") or team.get("title")) != name or str(team["facts"].get("Год основания")) != founding:
            raise ValueError(f"Изменились сведения о команде {name}")
        original, = [s for s in seasons if s.get("page_path") == path and s.get("tournament_slug") == "vul"]
        page, = [d for d in pages if d["_id"] == original["page_id"] and d.get("full_path") == path]
        archive, = [m["data"]["content"] for m in page["modules"] if m.get("title") == "Состав участников"]
        if name.casefold() in archive.casefold() or archive_entry not in archive:
            raise ValueError(f"Требуется повторная сверка архивного состава {year}")
        if year == 2005:
            semifinal, = [m["data"]["content"] for m in page["modules"] if m.get("title") == "1/2 финала"]
            if ("«Свои секреты» (МИСиС, Москва)" not in semifinal
                    or not any(r.get("slug") == "svoi-sekretu" for r in original["teams"])):
                raise ValueError("Требуется сверка МИСиС и «Своих секретов» в 2005 году")
        canonical_ref = {"team_id": tid, "slug": slug, "name": name, "city": city, "had_city": True, "extra": {}}
        raw_ref = {"slug": slug, "name": name, "city": city}
        season = copy.deepcopy(original)
        for collection, doc, field, root, exact in (
            ("seasons", original, "teams", original, canonical_ref),
            ("kvn", page, "season_data.all_teams", page["season_data"], raw_ref),
        ):
            rows = root[field.split(".")[-1]]
            stale = [r for r in rows if _matches(r, tid, slug, name)]
            others = list(root.get("winners", [])) + list(root.get("late_joined_teams", []))
            for stage in root["stages"]:
                others.extend(stage.get("additional_teams") or [])
                for game in stage["games"]:
                    others.extend(game.get("results", game.get("teams", [])))
            if any(_matches(r, tid, slug, name) for r in others) or tid in (page.get("team_ids") or []):
                raise ValueError(f"Появилась отдельная ссылка на {name} в сезоне {year}")
            if not stale:
                continue
            if stale != [exact]:
                raise ValueError(f"Изменилась архивная строка {name}, {year}")
            kept = [r for r in rows if r != exact]
            if collection == "seasons":
                season["teams"] = kept
            sources.append({"collection": collection, "original": doc, "changes": [
                {"field": field, "before": rows, "after": kept}], "fixed": season if collection == "seasons" else None})

        summary_id = stable_id(season["_id"], "season", f"team:{tid}")
        affected = [row for row in participations if row.get("season_id") == season["_id"] and
                    (row.get("team_id") == tid or row.get("slug") == slug or row["_id"] == summary_id)]
        if affected:
            # Воспроизводит ожидаемую пустую строку и после прерванной записи состава.
            with_old_ref = {**season, "teams": season["teams"] + [canonical_ref]}
            expected, = [r for r in build_participations(with_old_ref) if r["_id"] == summary_id]
            if affected != [expected] or expected["games_played"] or expected["is_champion"]:
                raise ValueError(f"У команды {name} появились игры или ручные отметки")
            derived.append({"season": season, "upserts": [], "existing": {}, "remove": affected})
        targets.append(team)
    report = {"source_fields": len(sources), "removed_summaries": len(derived), "applied": [],
              "cache_flush_required": False, "changes": [{"collection": s["collection"],
              "document_id": s["original"]["_id"], "changes": s["changes"]} for s in sources]}
    return {"sources": sources, "derived": derived, "targets": targets, "report": report}


async def main(args):
    from dotenv import load_dotenv
    from services.cache import cache_service
    from services.season_import import import_lock
    from utils.database import get_db, close_db

    load_dotenv()
    db = await get_db()
    try:
        if args.apply:
            async with import_lock(db):
                plan = build_plan(*await _load_live(db))
                try:
                    await apply_lineup_plan(db, plan, args.report)
                finally:
                    if plan["report"]["cache_flush_required"]:
                        await cache_service.invalidate_everywhere(db)
                        plan["report"].update(cache_flush_required=False, cache_flushed=True)
                        write_report(args.report, plan["report"])
        else:
            plan = build_plan(*await _load_live(db))
            write_report(args.report, plan["report"])
        print({k: plan["report"][k] for k in ("source_fields", "removed_summaries")})
    finally:
        await close_db()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--report", type=Path, required=True)
    asyncio.run(main(parser.parse_args()))
