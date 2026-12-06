#!/usr/bin/env python3
"""Точечные ссылки КВН по манифесту; по умолчанию только JSON dry-run.

--apply использует get_db, CAS и штатный writer производных. BSON snapshot
(*-before.bson.gz по умолчанию) доступен только для чтения. Неизвестные ID,
архивные карточки, изменения протокола или зеркала блокируют весь план.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import hashlib
import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.repair_kvn_lineups import _target_identity, _refs  # noqa: E402
from scripts.repair_kvn_team_links import write_report  # noqa: E402
from scripts.repair_vul_team_catalog import (  # noqa: E402
    _derived_plan, _guard_ref, _mirror, _require, _source_guard,
    apply_catalog_plan, load_snapshot,
)
from services.competitions import TeamLookup, now_iso, stable_id  # noqa: E402

DEFAULT_CONFIG = ROOT / "data" / "kvn_unresolved_20261206.json"
_MISSING = object()


def _validate(config):
    _require(config.get("version") == 1 and isinstance(config.get("rules"), list), "Неподдерживаемый манифест")
    addresses = set()
    for rule in config["rules"]:
        _require(re.fullmatch(r"kvn/[^/]+/[^/]+", rule.get("season_path", "")), "Некорректный season_path")
        _require(rule.get("where") in {"teams", "results"} and type(rule.get("index")) is int and rule["index"] >= 0,
                 "Нужны точные where/index")
        _require(isinstance(rule.get("slug"), str), "Нужен исходный slug, в том числе пустой")
        for field in ("name", "target_slug", "target_id") + (("game_id",) if rule["where"] == "results" else ()):
            _require(isinstance(rule.get(field), str) and bool(rule[field].strip()), f"Нужен {field}")
        _require(rule["where"] == "results" or "game_id" not in rule, "game_id допустим только для results")
        for field in ("display", "expected_team_id"):
            _require(field not in rule or isinstance(rule[field], str) and bool(rule[field].strip()), f"Пустой {field}")
        address = (rule["season_path"], rule["where"], rule.get("game_id"), rule["index"])
        _require(address not in addresses, "Два правила выбирают одну строку")
        addresses.add(address)
    _require(isinstance(config.get("new_teams", []), list), "new_teams должен быть списком")
    ids, slugs = set(), set()
    for spec in config.get("new_teams", []):
        for field in ("id", "slug", "name", "city", "description"):
            _require(isinstance(spec.get(field), str) and bool(spec[field].strip()), f"Нужен new_teams.{field}")
        _require(re.fullmatch(r"[a-z0-9]+(?:[-_][a-z0-9]+)*", spec["slug"]), "Некорректный slug новой команды")
        _require(spec["id"] not in ids and spec["slug"] not in slugs, "Повторяется новая команда")
        _require(isinstance(spec.get("aliases", []), list) and all(isinstance(a, str) and a.strip() for a in spec.get("aliases", [])),
                 "Некорректные aliases новой команды")
        ids.add(spec["id"])
        slugs.add(spec["slug"])


def _new_team_check(spec, teams):
    wanted = spec["id"]
    owners = [t for t in teams if str(t["_id"]) == wanted]
    _require(len(owners) <= 1, f"Повторяется ID {wanted}")
    current = owners[0] if owners else None
    key = TeamLookup.name_key
    expected_names = {key(n) for n in (spec["name"], *spec.get("aliases", []))}
    for other in teams:
        if str(other["_id"]) == wanted:
            continue
        names = {key(n) for n in (other.get("name"), other.get("title"), *(other.get("aliases") or [])) if n}
        _require(other.get("show_id") or other.get("slug") != spec["slug"], f"Slug занят: {spec['slug']}")
        _require(other.get("show_id") or key((other.get("facts") or {}).get("Город") or other.get("city")) != key(spec["city"])
                 or not names.intersection(expected_names), f"Уже существует одноимённая команда: {other['_id']}")
        _require(key(other.get("primary_tag")) != key(f"{spec['name']} ({spec['city']})"), "Занят primary_tag новой команды")
    if current:
        _require(not current.get("show_id") and current.get("team_type", "kvn") == "kvn"
                 and current.get("status") == "published" and current.get("slug") == spec["slug"]
                 and key(spec["name"]) in {key(current.get("name")), key(current.get("title"))}
                 and key((current.get("facts") or {}).get("Город") or current.get("city")) == key(spec["city"]),
                 f"Несовместимая существующая карточка: {wanted}")
    return current


def make_team_model(spec):
    """Обычный Team со штатным scaffold и без приписанных людей/года/достижений."""
    from models.content import Team
    from services.content_commands import _ensure_team_scaffold_fields, _team_placeholder_logo
    intro = {"type": "text_block", "order": 10, "visible": True, "data": {"content": f"<p>{html.escape(spec['description'])}</p>"}}
    facts, order, modules = _ensure_team_scaffold_fields({"facts": {"Город": spec["city"]}, "modules": [intro]}, name=spec["name"], city=spec["city"])
    for i, module in enumerate(modules):
        module["id"] = stable_id(spec["id"], "module", i, module["type"])
    return Team(_id=spec["id"], name=spec["name"], title=spec["name"], slug=spec["slug"], status="published",
                show_id=None, team_type="kvn", aliases=spec.get("aliases", []), primary_tag=f"{spec['name']} ({spec['city']})",
                facts=facts, facts_order=order, modules=modules, logo=_team_placeholder_logo(spec["slug"]),
                seo={"meta_title": f"{spec['name']} ({spec['city']}) — команда КВН", "meta_description": spec["description"],
                     "keywords": [spec["name"], spec["city"], "КВН"]})


async def _create_card(db, spec):
    from services.crud import create_content
    await create_content("teams", make_team_model(spec), db=db, published_status="published")


def build_repair_plan(config, teams, seasons, pages, rows):
    """All-or-nothing план: адрес, обе версии и все связи проверяются до записи."""
    report = {"version": 1, "repair": "kvn_unresolved_20261206", "created_at": now_iso(), "mode": "dry_run", "status": "planned",
              "config_sha256": hashlib.sha256(json.dumps(config, ensure_ascii=False, sort_keys=True).encode()).hexdigest(),
              "creations": [], "source_changes": [], "derived_changes": [], "matches": [], "unresolved": [], "applied": [], "cache_flush_required": False}
    empty = lambda: {"report": report, "creations": [], "sources": [], "derived": [], "targets": [], "guards": []}
    context = "манифест"
    try:
        _validate(config)
        all_teams, creations = list(teams), []
        for spec in config.get("new_teams", []):
            if _new_team_check(spec, all_teams) is None:
                creations.append(copy.deepcopy(spec))
                all_teams.append(make_team_model(spec).model_dump(by_alias=True))
                report["creations"].append(copy.deepcopy(spec))
        targets, pairs = {}, {}
        for rule in config["rules"]:
            path = rule["season_path"]
            context = f"{path}/{rule.get('game_id', 'teams')}[{rule['index']}]"
            target = [t for t in all_teams if str(t["_id"]) == rule["target_id"]]
            owners = [t for t in all_teams if not t.get("show_id") and t.get("slug") == rule["target_slug"]]
            _require(len(target) == 1 and len(owners) == 1 and target[0] is owners[0]
                     and target[0].get("team_type", "kvn") == "kvn" and target[0].get("status") == "published", "Не подтверждена единственная опубликованная команда")
            targets[rule["target_id"]] = target[0]
            previous = rule.get("expected_team_id")
            if previous:
                old = [t for t in teams if str(t["_id"]) == previous and not t.get("show_id") and t.get("team_type", "kvn") == "kvn"]
                _require(len(old) == 1 and previous != rule["target_id"], "expected_team_id не является другой существующей командой КВН")
                targets[previous] = old[0]
            if path not in pairs:
                selected = [s for s in seasons if s.get("page_path") == path]
                _require(len(selected) == 1, "Нет единственного canonical сезона")
                original = selected[0]
                _require(original.get("show") == "kvn" and original.get("participant_type", "team") == "team"
                         and original.get("page_collection") == "kvn" and original.get("tournament_slug") == path.split("/")[1], "Не совпадает принадлежность сезона")
                mirrors = [p for p in pages if str(p["_id"]) == str(original.get("page_id"))]
                _require(len(mirrors) == 1 and mirrors[0].get("full_path") == path and isinstance(mirrors[0].get("season_data"), dict), "Нет соответствующего raw зеркала")
                raw = mirrors[0]["season_data"]
                _require(raw.get("year") in (None, original.get("year")) and raw.get("league_slug") in (None, "", original.get("tournament_slug")), "Не совпадает год/лига raw зеркала")
                pairs[path] = {"season": copy.deepcopy(original), "page": copy.deepcopy(mirrors[0]), "old_season": original, "old_page": mirrors[0],
                               "changes": {"seasons": [], "kvn": []}, "targets": set(), "previous": set(), "old_keys": {}, "game_allowed": {}}
            pair = pairs[path]
            season, page = pair["season"], pair["page"]

            def put(collection, container, base, field, value):
                before = container.get(field, _MISSING)
                if before != value:
                    pair["changes"][collection].append({"field": f"{base}.{field}" if base else field,
                        "before": None if before is _MISSING else copy.deepcopy(before), "existed_before": before is not _MISSING, "after": copy.deepcopy(value)})
                    container[field] = copy.deepcopy(value)

            index, result = rule["index"], rule["where"] == "results"
            if result:
                games = [(si, gi, g) for si, s in enumerate(season.get("stages") or []) for gi, g in enumerate(s.get("games") or []) if g.get("id") == rule["game_id"]]
                _require(len(games) == 1, "Нет единственной игры с game_id")
                si, gi, game = games[0]
                ref = game["results"][index]
                address, ref_path = ("game", si, gi, index), f"stages.{si}.games.{gi}.results.{index}"
            else:
                game, address, ref_path = None, ("teams", index), f"teams.{index}"
                ref = season["teams"][index]
                _require(len(season["teams"]) == len(page["season_data"]["all_teams"]), "Не совпадают списки команд")
            raw, raw_path = _mirror(page, address, game)
            _require(isinstance(ref, dict) and isinstance(raw, dict), "Отсутствует объект выбранной строки")
            if result:
                raw_game = page["season_data"]["stages"][si]["games"][gi]
                _require((game.get("date") or "") == (raw_game.get("date") or "")
                         and season["stages"][si].get("name", "") == page["season_data"]["stages"][si].get("name", ""), "Не совпадают дата/этап игры")
                defaults = {"scores": {}, "city": "", "passed": False, "is_winner": False, "is_additional": False}
                _require(all(ref.get(k, default) == raw.get(k, default) for k, default in {**defaults, "total": None, "place": None}.items()), "Не совпадают поля canonical/raw результата")
            else:
                _require((ref.get("city") or "") == (raw.get("city") or ""), "Не совпадает город canonical/raw команды")
            scope = {"names": [rule["name"]], "slugs": [rule["slug"]], "cities": [ref.get("city") or ""]}
            if "display" in rule: scope["display_name"] = rule["display"]
            if previous: scope["previous_id"] = previous
            spec = {"existing_id": rule["target_id"], "slug": rule["target_slug"]}
            _guard_ref(ref, scope, spec, result=result)
            _guard_ref(raw, scope, spec, legacy=True, result=result)
            if previous:
                _require((ref.get("team_id") == previous and ref.get("name") == rule["name"] and (ref.get("slug") or "") == rule["slug"])
                         or (ref.get("team_id") == rule["target_id"] and ref.get("slug") == rule["target_slug"]
                             and ref.get("name") in {rule["name"], rule.get("display", rule["name"])}), "Не совпадает точный expected_team_id/name/slug")
                pair["previous"].add(previous)
            target_id = rule["target_id"]
            pair["targets"].add(target_id)
            old_keys = {f"name:{rule['name'].strip().lower()}"}
            if rule["slug"]: old_keys.add(f"slug:{rule['slug']}")
            if previous: old_keys.add(f"team:{previous}")
            for key in old_keys: pair["old_keys"].setdefault(key, set()).add(target_id)
            if result:
                pair["game_allowed"][stable_id(season["_id"], "game", game["id"], index)] = {
                    "ids": {target_id, previous}, "keys": old_keys | {f"team:{target_id}"}, "display_fields": {"name"} if "display" in rule else set()}
            for collection, current, base, legacy in (("seasons", ref, ref_path, False), ("kvn", raw, raw_path, True)):
                nf, sf = ("team_name", "team_slug") if legacy and result else ("name", "slug")
                put(collection, current, base, sf, rule["target_slug"])
                put(collection, current, base, "team_id", target_id)
                if not legacy and result or current.get("legacy_team_id"):
                    put(collection, current, base, "legacy_team_id", target_id)
                if "display" in rule: put(collection, current, base, nf, rule["display"])
                extra = copy.deepcopy(current.get("extra") or {})
                if not legacy and not result: extra["team_id"] = target_id
                values = {"team_id": target_id, "legacy_team_id": target_id, "slug": rule["target_slug"], "team_slug": rule["target_slug"], "name": current.get(nf), "team_name": current.get(nf)}
                for field in set(extra) & set(values): extra[field] = values[field]
                if extra != (current.get("extra") or {}): put(collection, current, base, "extra", extra)
            report["matches"].append({"path": path, "field": ref_path, "target_id": target_id})

        sources, derived, guards = [], [], []
        for path, pair in pairs.items():
            context = path
            page, season = pair["page"], pair["season"]
            # Сохраняем ручные поисковые связи; удаляем старый ID лишь без других использований.
            used = set()
            for document, legacy in ((season, False), (page, True)):
                for ref, _, _ in _refs(document, legacy):
                    for container in (ref, ref.get("extra") or {}):
                        used.update(str(container[k]) for k in ("team_id", "legacy_team_id") if container.get(k))
                    slug = ref.get("team_slug" if legacy and "team_slug" in ref else "slug")
                    used.update(str(t["_id"]) for t in all_teams if not t.get("show_id") and slug and t.get("slug") == slug)
            links = page.get("team_ids") or []
            _require(isinstance(links, list), "Некорректные team_ids страницы")
            links = [value for value in links if str(value) not in pair["previous"] or str(value) in used]
            links += sorted(pair["targets"] - set(links))
            if links != (page.get("team_ids") or []):
                before = pair["old_page"].get("team_ids", _MISSING)
                pair["changes"]["kvn"].append({"field": "team_ids", "before": None if before is _MISSING else copy.deepcopy(before), "existed_before": before is not _MISSING, "after": links})
                page["team_ids"] = links
            for collection, old_key, fixed_key in (("seasons", "old_season", "season"), ("kvn", "old_page", "page")):
                original = pair[old_key]
                guards.append({"collection": collection, "_id": original["_id"], "fields": _source_guard(original, collection == "kvn")})
                changes = pair["changes"][collection]
                if changes:
                    sources.append({"collection": collection, "original": original, "fixed": pair[fixed_key], "changes": changes})
                    report["source_changes"].append({"collection": collection, "document_id": str(original["_id"]), "changes": changes})
            summary_keys = set(pair["old_keys"]) | {f"team:{target}" for target in pair["targets"] | pair["previous"]}
            selected_ids = set(pair["game_allowed"]) | {stable_id(season["_id"], "season", key) for key in summary_keys}
            for row in rows:
                if row["_id"] in selected_ids:
                    _require(str(row.get("season_id")) == str(season["_id"]) and row.get("season_path") == path,
                             "Не совпадает ID/URL родительского сезона производной строки")
            item = _derived_plan(season, rows, pair["targets"], pair["old_keys"], pair["game_allowed"], pair["previous"])
            if item:
                derived.append(item)
                report["derived_changes"].append({"season_id": str(season["_id"]), "upsert_ids": [r["_id"] for r in item["upserts"]], "remove_ids": [r["_id"] for r in item["remove"]]})
        for spec in config.get("new_teams", []):
            targets[spec["id"]] = next(t for t in all_teams if str(t["_id"]) == spec["id"])
        report["summary"] = {"new_cards": len(creations), "selected_refs": len(report["matches"]), "source_documents": len(sources),
            "source_fields": sum(len(s["changes"]) for s in sources), "derived_upserts": sum(len(d["upserts"]) for d in derived),
            "derived_removals": sum(len(d["remove"]) for d in derived), "unresolved": 0}
        return {"report": report, "creations": creations, "sources": sources, "derived": derived, "targets": list(targets.values()), "guards": guards}
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        report["unresolved"].append({"reason": f"{context}: {exc}"})
        report["summary"] = {"unresolved": len(report["unresolved"])}
        return empty()


async def apply_repair_plan(db, plan, report_path):
    """Создание обычных карточек и общий guarded writer источников/производных."""
    report = plan["report"]
    _require(not report["unresolved"], "Применение заблокировано: проверьте unresolved")
    report.update(mode="apply", status="applying", cache_flush_required=True)
    write_report(report_path, report)
    try:
        for guard in plan["guards"]:
            if await db[guard["collection"]].find_one({"_id": guard["_id"], **guard["fields"]}) is None:
                raise RuntimeError(f"Источник изменился после проверки: {guard['collection']}/{guard['_id']}")
        creating = {spec["id"] for spec in plan["creations"]}
        for target in plan["targets"]:
            if str(target["_id"]) not in creating:
                current = await db.teams.find_one({"_id": target["_id"]})
                _require(_target_identity(current) == _target_identity(target) and current.get("status") == target.get("status"), "Карточка изменилась после проверки")
        if creating:
            indexes = await db.teams.index_information()
            _require(any(i.get("unique") and list(i.get("key", [])) == [("show_id", 1), ("slug", 1)] and not i.get("partialFilterExpression") and not i.get("sparse") for i in indexes.values()), "Нет уникального индекса show_id+slug")
        for spec in plan["creations"]:
            _require(_new_team_check(spec, await db.teams.find({}).to_list(None)) is None, "Карточка появилась после dry-run; повторите проверку")
            await _create_card(db, spec)
            current = await db.teams.find_one({"_id": spec["id"]})
            _require(current is not None and _new_team_check(spec, [current]) is not None, "Созданная карточка не подтверждена")
            plan["targets"] = [current if str(t["_id"]) == spec["id"] else t for t in plan["targets"]]
            report["applied"].append({"collection": "teams", "document_id": spec["id"]})
            write_report(report_path, report)
        await apply_catalog_plan(db, {**plan, "creations": []}, report_path)
    except Exception as exc:
        report.update(status="interrupted", error=str(exc))
        write_report(report_path, report)
        raise


async def main(args):
    config = json.loads(args.config.read_text(encoding="utf-8"))
    if args.snapshot_dir:
        _require(not args.apply, "BSON-снимок доступен только для dry-run")
        plan = build_repair_plan(config, *load_snapshot(args.snapshot_dir, args.snapshot_suffix))
        write_report(args.report, plan["report"])
    else:
        from dotenv import load_dotenv
        from utils.database import close_db, get_db
        load_dotenv()
        db = await get_db()
        try:
            _require(not args.expected_db or db.name == args.expected_db, f"Ожидалась БД {args.expected_db}, выбрана {db.name}")

            async def run():
                paths = sorted({rule["season_path"] for rule in config["rules"]})
                seasons = await db.seasons.find({"page_path": {"$in": paths}}).to_list(None)
                # В старых сезонах page_id хранится строкой даже для BSON ObjectId.
                # После выборки по адресу план сверяет и адрес, и идентификатор зеркала.
                pages = await db.kvn.find({"full_path": {"$in": paths}}).to_list(None)
                rows = await db.participations.find({"season_id": {"$in": [s["_id"] for s in seasons]}}).to_list(None)
                plan = build_repair_plan(config, await db.teams.find({}).to_list(None), seasons, pages, rows)
                write_report(args.report, plan["report"])
                if args.apply:
                    try:
                        await apply_repair_plan(db, plan, args.report)
                    finally:
                        if plan["report"]["cache_flush_required"]:
                            from services.cache import cache_service
                            await cache_service.invalidate_everywhere(db)
                            plan["report"].update(cache_flush_required=False, cache_flushed=True)
                            write_report(args.report, plan["report"])
                return plan

            if args.apply:
                from services.season_import import import_lock
                async with import_lock(db):
                    plan = await run()
            else:
                plan = await run()
        finally:
            await close_db()
    print(json.dumps(plan["report"]["summary"], ensure_ascii=False))
    if plan["report"]["unresolved"]:
        raise SystemExit(2)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    cli.add_argument("--report", required=True, type=Path)
    cli.add_argument("--snapshot-dir", type=Path)
    cli.add_argument("--snapshot-suffix", choices=("before", "after", "final"), default="before")
    cli.add_argument("--expected-db")
    cli.add_argument("--apply", action="store_true")
    asyncio.run(main(cli.parse_args()))
