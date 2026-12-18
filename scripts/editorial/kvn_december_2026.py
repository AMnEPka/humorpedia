"""Reviewed KVN results. Invoke with a specific DB name and mode via the release runner."""
from collections import defaultdict
from copy import deepcopy
import hashlib
import json

from services.competitions import (build_participations, next_version, save_season,
                                   season_to_legacy, stable_id, version_filter)

# Each row is the team's slug, final total and official place. Games already in
# the database are read-only. Empty contest arrays indicate totals-only sources.
FIRST = 'kvn/1l-kvn/1l-2026'
PREMIER = 'kvn/premier-liga/pl-2026'
HIGH = 'kvn/vl-kvn/vl-2026'
GAMES = {
    FIRST: [
        ('2026-10-08', [('ne-sut', 93, 1), ('v-passivnom-poiske', 90, 2),
                        ('sbornaya-kurorta-evpatoriya', 89, 3), ('tomskaya-sbornaya', 87, 4)],
         'https://top68.ru/news/society/2026-10-09/tambovskaya-komanda-kvn-v-passivnom-poiske-vyshla-v-final-pervoy-ligi-347020'),
        ('2026-10-09', [('po-situaczii', 99, 1), ('plach-i-smotri', 90, 2),
                        ('kommunalka', 87, 3), ('tregub', 85, 4)], 'https://telegram.me/s/kvn_brn'),
        ('2026-12-10', [('ne-sut', 89, 1), ('v-passivnom-poiske', 87, 2),
                        ('po-situaczii', 84, 3), ('plach-i-smotri', 80, 4)], 'https://t.me/Liga1KVN/650'),
    ],
    PREMIER: [
        ('2026-10-04', [('sbornaya-irkutskoj-oblasti', 18.8, 1), ('omskaya-sbornaya', 17.8, 2),
                        ('moskvichi-kvn', 17, 3), ('gentleman-udachi', 16.8, 4), ('izhau', 16.6, 5)],
         'https://likeable.ru/news/omskaya-sbornaya-vyshla-v-final-kvn-2026-10-05'),
        ('2026-10-05', [('samaya-grustnaya-rok-gruppa', 19.2, 1), ('oleg', 17.6, 2),
                        ('dal-vorota', 17.4, 3), ('s-privkusom', 16.8, 4), ('ingeborga-dapkunaite', 16, 5)],
         'https://tg.me/premier_kvn'),
        ('2026-12-04', [('oleg', 19, 1), ('samaya-grustnaya-rok-gruppa', 19, 1),
                        ('omskaya-sbornaya', 17.2, 2), ('sbornaya-irkutskoj-oblasti', 16.8, 3),
                        ('dal-vorota', 16.4, 4)], 'https://glagol38.ru/text/07-12-2026/003'),
    ],
}
INTROS = {
    FIRST: '<p>В 2026 году Первая лига КВН впервые прошла в Тамбове. Весной 18 команд сыграли в 1/8 финала. '
           'В четвертьфиналах к ним присоединились три команды из Премьер-лиги. '
           'В финале 10 декабря «Не суть» из Краснодара набрала 89 баллов и обошла тамбовскую команду '
           '«В пассивном поиске» на два балла.</p>',
    PREMIER: '<p>В 2026 году Премьер-лига КВН впервые прошла в Перми. В финале 4 декабря «Место действия» '
             'из Челябинска и «Самая грустная рок-группа» из Армавира набрали по 19 баллов и разделили чемпионство.</p>',
    HIGH: '<p>В сороковом сезоне Высшей лиги КВН сыграли 20 команд. В финал 23 декабря вышли «Это они», '
          '«Титаны» и «Оборович». По итогам третьего полуфинала в финал также пригласили «Леон Киллер».</p>',
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def checksum(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


def update_results(original, reviewed):
    path = original["page_path"]
    season = deepcopy(original)
    intro = season.get("intro_html", "")
    if intro.startswith(INTROS[path]):
        return season
    require(season.get("year") == 2026 and not season.get("winners"), path)
    for key in ("intro_html", "teams", "stages"):
        require(checksum(season[key]) == reviewed[path][key], f"Changed {path} {key}")
    if path == HIGH:
        season["intro_html"] = INTROS[path] + intro[intro.index("<a href="):].replace("<a href=", "<p><a href=", 1)
        return season
    if path == PREMIER:
        season["intro_html"] = INTROS[path] + "<p>" + intro[intro.index("Ведущий"):]
    else:
        season["intro_html"] = INTROS[path] + "<p>" + intro[intro.index("<a href="):]
    teams = {t["slug"]: t for t in season["teams"]}
    games = GAMES[path]
    finalists = {slug for slug, _, _ in games[2][1]}
    qualified = {row["slug"] for g in season["stages"][-1]["games"] for row in g["results"] if row["passed"]}
    require(qualified == {slug for _, rows, _ in games[:2] for slug, _, _ in rows}, path)
    season["winners"] = [deepcopy(teams[slug]) for slug, _, place in games[2][1] if place == 1]
    for code, title, matches in (("1/2", "Полуфиналы", games[:2]), ("final", "Финал", games[2:])):
        stage_id = stable_id(season["_id"], "stage", len(season["stages"]))
        extra = code == "1/2" and path == PREMIER
        stage = dict(id=stage_id, code=code, name=title, order=len(season["stages"])+1, games=[],
                     extra={}, comment="", notes="", additional_teams=["Дальневосточные ворота"] if extra else [],
                     additional_notes="По решению жюри в финал также прошли «Дальневосточные ворота»." if extra else "")
        for i, (date, scores, url) in enumerate(matches):
            final = code == "final"
            gid = stable_id(season["_id"], "game", len(season["stages"]), i)
            game = dict(id=gid, legacy_id=gid, had_legacy_id=True, date=date, date_raw=None, order=i+1,
                        name=title if final else ("Первый полуфинал", "Второй полуфинал")[i], host=season.get("host") or "",
                        contests=[], jury=[], results=[], extra={}, is_cancelled=None,
                        notes=f'<a href="{url}">Итоговые оценки</a>')
            for slug, total, place in scores:
                team = teams[slug]
                require(team.get("team_id"), slug)
                game["results"].append(dict(slug=slug, team_id=team["team_id"], name=team["name"],
                                           city=team.get("city") or "", legacy_team_id=None, person_id=None,
                                           place=place, total=total, scores={}, passed=not final and slug in finalists,
                                           is_winner=final and place == 1, is_additional=extra and slug == "dal-vorota", extra={}))
            stage["games"].append(game)
        season["stages"].append(stage)
    return season



def replace_once(value, change):
    old, new = change["old"], change["new"]
    if "before" in change:
        digest = hashlib.sha256(value.encode()).hexdigest()
        if digest == change["after"]:
            return value
        start = change["start"]
        require(digest == change["before"] and value[start:start + len(old)] == old, change["slug"])
        result = value[:start] + new + value[start + len(old):]
        require(hashlib.sha256(result.encode()).hexdigest() == change["after"], change["slug"])
        return result
    if new and new in value and old != new and old not in value.replace(new, ""):
        return value
    require(old and value.count(old) == 1, f"Expected one match: {change['slug']} {old[:70]}")
    return value.replace(old, new, 1)


def edit_document(doc, changes):
    result = deepcopy(doc)
    for edit in changes:
        field = edit["field"]
        old, new, key = edit["old"], edit["new"], edit.get("key", "")
        if field == "fact":
            facts = result.setdefault("facts", {})
            current = facts.get(key) or ""
            updated = replace_once(current, edit) if old else new
            require(old or current in ("", new), f"New fact exists: {edit['slug']} {key}")
            facts[key] = updated
            if isinstance(result.get("facts_order"), list) and key not in result["facts_order"]:
                result["facts_order"].append(key)
            for module in result.get("modules", []):
                if module.get("type") != "facts_table":
                    continue
                copy = module.get("data", {}).get("facts")
                if not isinstance(copy, dict):
                    continue
                require(copy.get(key) in (None, "", current, updated), f"Inconsistent fact: {edit['slug']} {key}")
                copy[key] = updated
        elif field in ("intro", "text"):
            candidates = []
            for module in result.get("modules", []):
                if module.get("type") != "text_block" or not module.get("visible", True) or not module.get("enabled", True):
                    continue
                text = module["data"].get("content") or ""
                if "before" in edit:
                    matches = hashlib.sha256(text.encode()).hexdigest() in (edit["before"], edit["after"])
                else:
                    matches = old in text or new in text
                if matches:
                    candidates.append(module["data"])
            require(len(candidates) == 1, f"Ambiguous text: {edit['slug']} {old[:50]}")
            candidates[0]["content"] = replace_once(candidates[0]["content"], edit)
        elif field == "bio":
            result["bio"][key] = replace_once(result["bio"][key], edit)
        else:
            require(field in ("description", "intro_text"), field)
            result[field] = replace_once(result.get(field) or "", edit)
    return {k: v for k, v in result.items() if doc.get(k) != v}


async def editorial_plan(db, changes):
    groups = defaultdict(list)
    for edit in changes:
        groups[edit["collection"], edit["slug"]].append(edit)
    plan = []
    for (collection, slug), edits in groups.items():
        require(collection in ("kvn", "teams", "people"), collection)
        query = {"full_path" if collection == "kvn" else "slug": slug, "status": "published"}
        if collection == "teams":
            query.update(show_id=None, team_type="kvn")
        hits = await db[collection].find(query).limit(2).to_list(2)
        require(len(hits) == 1, f"Ambiguous target: {collection}/{slug}")
        doc = hits[0]
        require(all(e["id"] == str(doc["_id"]) for e in edits), f"Changed ID: {slug}")
        patch = edit_document(doc, edits)
        if patch:
            require(not edit_document({**doc, **patch}, edits), f"Not repeatable: {slug}")
            plan.append((collection, doc, patch))
    return plan


async def season_plan(db, fingerprints):
    targets = []
    for path in (FIRST, PREMIER, HIGH):
        season = await db.seasons.find_one({"page_path": path, "status": "published"})
        page = await db.kvn.find_one({"full_path": path, "status": "published"})
        require(season and page and str(page["_id"]) == season["page_id"] and
                season["_id"] == stable_id("kvn-page", season["page_id"]), f"Identity: {path}")
        require(not season.get("_write_claim") and not page.get("_season_write_claim")
                and (season.get("_projection") or {}).get("state", "ready") == "ready", f"Write in progress: {path}")
        current = deepcopy(season)
        current.pop("_projection", None)
        planned = update_results(current, fingerprints)
        if planned == current:
            continue
        legacy = season_to_legacy(current)
        for field in ("stages", "winners", "intro_html"):
            require(legacy.get(field) == page["season_data"].get(field), f"Diverged: {path} {field}")
        targets.append((season, page, planned))
    return targets


async def confirm(db):
    for path, games in GAMES.items():
        season = await db.seasons.find_one({"page_path": path, "status": "published"})
        page = await db.kvn.find_one({"full_path": path, "status": "published"})
        legacy = season_to_legacy(season)
        require(all(page["season_data"].get(k) == legacy.get(k) for k in ("winners", "stages", "intro_html")), path)
        require([w["slug"] for w in season["winners"]] == [s for s, _, p in games[-1][1] if p == 1], path)
        played = [game for stage in season["stages"][-2:] for game in stage["games"]]
        require(len(played) == len(games), path)
        for game, (date, scores, _) in zip(played, games):
            require(game["date"] == date and [(r["slug"], r["total"], r["place"]) for r in game["results"]] == scores, date)
        rows = await db.participations.find({"season_id": season["_id"], "kind": "season"}).to_list(None)
        actual = {r["slug"]: (r["best_stage_code"], r["is_champion"]) for r in rows}
        for r in build_participations(season):
            if r["kind"] == "season":
                require(actual.get(r["slug"]) == (r["best_stage_code"], r["is_champion"]), r["slug"])
    higher = await db.seasons.find_one({"page_path": HIGH})
    require(not higher["winners"] and higher["stages"][-1]["code"] == "1/2", "Check Higher league final")


async def execute(db, target, reviewed, mode, expected=None):
    require(db.name == target and mode in ("plan", "apply", "verify"), "Wrong target")
    changes = reviewed["changes"]
    edits = await editorial_plan(db, changes)
    seasons = await season_plan(db, reviewed["fingerprints"])
    summary = {"editorial": len(edits), "seasons": len(seasons),
               "changes": checksum([(c, str(d["_id"]), p) for c, d, p in edits] +
                                   [(s["page_path"], p["stages"], p["intro_html"]) for s, _, p in seasons])}
    if mode == "plan":
        backup = {c: [] for c in ("kvn", "teams", "people", "seasons", "participations")}
        for col, doc, patch in edits:
            backup[col].append({"_id": doc["_id"], **{k:doc.get(k) for k in [*patch,"updated_at"]}})
        for s, page, _ in seasons:
            backup["seasons"].append(s)
            backup["kvn"].append({"_id":page["_id"], "updated_at":page.get("updated_at"), "season_data":page["season_data"]})
            backup["participations"].extend(await db.participations.find({"season_id":s["_id"]}).to_list(None))
        return summary, backup
    if mode == "apply" and (edits or seasons):
        require(expected == summary, "Repeat preflight after new edits")
        for old, page, planned in seasons:
            saved = await save_season(db, planned, write_page=True, expected_updated_at=old["updated_at"],
                                      expected_page_updated_at=page.get("updated_at"))
            require(saved["projection_status"] == "ready", "Check season projection")
        for collection, before, patch in edits:
            condition = {"_id":before["_id"], "status":"published", **version_filter(before)}
            condition.update({k: {"$eq":before[k]} if k in before else {"$exists":False} for k in patch})
            updated = await db[collection].update_one(condition, {"$set":{**patch, "updated_at":next_version(before.get("updated_at"))}})
            require(updated.modified_count == 1, f"Concurrent update: {collection}/{before['_id']}")
        from services.cache import cache_service
        await cache_service.invalidate_everywhere(db)
    require(not await editorial_plan(db, changes), "Editorial edits incomplete")
    require(not await season_plan(db, reviewed["fingerprints"]), "Season update incomplete")
    await confirm(db)
    return summary, None
