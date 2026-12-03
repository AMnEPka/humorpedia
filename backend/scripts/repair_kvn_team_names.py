"""Утверждённые названия и города 29 команд из редакционной сверки 2 декабря."""
import argparse
import asyncio
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from services.cache import cache_service
from services.show_teams import KVN_ONLY
from utils.database import close_db, get_db


def load_decisions():
    return json.loads((ROOT / "data/kvn_team_name_decisions.json").read_text(encoding="utf-8"))


def normalized_caption(name, rule):
    for old, new in rule.get("city_labels", {}).items():
        suffix = f" ({old})"
        if name.endswith(suffix):
            return name[:-len(suffix)] + f" ({new})"
    return name


def confirmed_spellings(package):
    """Точное решение редактора ограничено сезоном, карточкой и написанием."""
    rules = [*package["teams"], *package.get("previously_verified", [])]
    return {(f"kvn/{season}", rule["slug"], rule["id"], label)
            for rule in rules for season, names in rule["confirmed"].items()
            for name in names for label in (name, normalized_caption(name, rule))}


def team_fields(team, rule):
    updated = {}
    if rule.get("aliases") or rule.get("remove_aliases"):
        aliases = [alias for alias in team.get("aliases") or [] if alias not in rule.get("remove_aliases", [])]
        for name in rule.get("aliases", []):
            if name.casefold() not in {s.casefold() for s in aliases}:
                aliases.append(name)
        if aliases != (team.get("aliases") or []):
            updated["aliases"] = aliases
    if "card_city" in rule:
        def update_city(facts):
            for key in ("Город", "Города"):
                if key in facts:
                    if facts[key] not in [*rule["previous_card_city"], rule["card_city"]]:
                        raise ValueError(f"Изменился город {rule['slug']}: {facts[key]}")
                    facts[key] = rule["card_city"]
        facts = copy.deepcopy(team["facts"])
        update_city(facts)
        if "Город" not in facts:
            facts["Город"] = facts.pop("Города")
            updated["facts_order"] = ["Город" if key == "Города" else key for key in team["facts_order"]]
        updated["facts"] = facts
        modules = copy.deepcopy(team.get("modules") or [])
        for module in modules:
            if module["type"] == "facts_table":
                update_city(module["data"].get("facts", {}))
        updated["modules"] = modules
    return updated


def update_ref(ref, rules, name_key="name", slug_key="slug"):
    rule = rules.get(ref.get(slug_key))
    if not rule:
        return
    for key in ("team_id", "legacy_team_id"):
        if ref.get(key) and str(ref[key]) != rule["id"]:
            raise ValueError(f"ID и адрес расходятся: {rule['slug']} / {ref[key]}")
    if ref.get(name_key):
        ref[name_key] = normalized_caption(ref[name_key], rule)
    city = ref.get("city")
    if city in rule.get("city_labels", {}):
        ref["city"] = rule["city_labels"][city]


def season_fields(raw, rules, legacy):
    fields = {}
    for key in (("all_teams", "winners") if legacy else ("teams", "winners")):
        if key in raw:
            values = copy.deepcopy(raw[key])
            for ref in values or []:
                if isinstance(ref, dict):
                    update_ref(ref, rules)
            if values != raw[key]:
                fields[key] = values
    stages = copy.deepcopy(raw.get("stages") or [])
    for stage in stages:
        for game in stage.get("games") or []:
            for ref in game.get("teams" if legacy else "results") or []:
                if legacy:
                    update_ref(ref, rules, "team_name", "team_slug")
                else:
                    update_ref(ref, rules)
    if stages != (raw.get("stages") or []):
        fields["stages"] = stages
    return fields


async def run(report, apply):
    package = load_decisions()
    rules = {r["slug"]: r for r in package["teams"]}
    db = await get_db()
    plan = []
    def add(collection, doc, fields):
        fields = {k: v for k, v in fields.items() if v != doc.get(k)}
        if fields:
            plan.append((collection, doc, fields))
    wrote = False
    try:
        for slug, rule in rules.items():
            team = await db.teams.find_one({"_id": rule["id"], "slug": slug, **KVN_ONLY})
            if not team:
                raise ValueError(f"Отсутствует карточка {slug}")
            add("teams", team, team_fields(team, rule))
        async for page in db.kvn.find({"season_data": {"$exists": True}}):
            raw = page.get("season_data") or {}
            changes = season_fields(raw, rules, True)
            fields = {"season_data": {**raw, **changes}} if changes else {}
            for edit in package.get("archive_edits", []):
                if page["slug"] == edit["season"]:
                    modules = copy.deepcopy(page["modules"])
                    module = next(m for m in modules if m["id"] == edit["module"])
                    html = module["data"]["content"]
                    if html.count(edit["old"]) == 1:
                        module["data"]["content"] = html.replace(edit["old"], edit["new"])
                        fields["modules"] = modules
                    elif edit["new"] not in html or edit["old"] in html:
                        raise ValueError(f"Изменился исходный протокол {page['slug']}")
            add("kvn", page, fields)
        async for season in db.seasons.find({"show": "kvn"}):
            add("seasons", season, season_fields(season, rules, False))
        async for row in db.participations.find({"show": "kvn", "kind": {"$in": ["game", "season"]},
                                                  "slug": {"$in": list(rules)}}):
            fixed = dict(row)
            update_ref(fixed, rules)
            add("participations", row, {k: fixed[k] for k in ("name", "city") if k in fixed})
        report.parent.mkdir(parents=True, exist_ok=True)
        summary = [{"collection": coll, "id": str(doc["_id"]), "fields": list(fields)} for coll, doc, fields in plan]
        report.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        print("Карточек в сверке:", len(rules), "Документы к изменению:", len(plan))
        if apply:
            for coll, doc, fields in plan:
                query = {"_id": doc["_id"], **{k: doc.get(k) for k in fields}}
                for key in ("slug", "team_id", "updated_at"):
                    if key in doc:
                        query[key] = doc[key]
                result = await db[coll].update_one(query, {"$set": fields})
                if result.matched_count != 1:
                    raise ValueError(f"Документ изменился при записи {coll}/{doc['_id']}")
                wrote = True
            for rule in rules.values():
                if rule.get("card_city"):
                    from services.city_linking import link_team_to_cities
                    result = await link_team_to_cities(db, rule["id"])
                    wrote |= bool(result["cities_updated"])
    finally:
        if wrote:
            await cache_service.invalidate_everywhere(db)
        await close_db()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", type=Path, required=True)
    cli.add_argument("--apply", action="store_true")
    args = cli.parse_args()
    asyncio.run(run(args.report, args.apply))
