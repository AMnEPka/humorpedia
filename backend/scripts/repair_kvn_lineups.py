#!/usr/bin/env python3
"""Точечная правка игровых ссылок по утверждённой редакционной конфигурации.

По умолчанию read-only: --report /app/.../lineups.json.
Запись требует --apply; --snapshot-dir позволяет исследовать BSON-снимок без БД.
Карточки команд, HTML, составы людей и сами специальные события не создаются.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import gzip
import hashlib
import html
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.repair_kvn_team_links import apply_repair_plan, write_report  # noqa: E402
from services.competitions import TeamLookup, build_participations, now_iso, to_int  # noqa: E402

DEFAULT_CONFIG = Path(__file__).resolve().parents[1] / "data" / "kvn_lineup_links.json"
_MISSING = object()


def _key(value):
    return TeamLookup.name_key(value)


def _city(value):
    return _key(re.sub(r"<[^>]*>", " ", html.unescape(str(value or ""))))


def _target_error(rule, by_id, by_slug):
    target = rule.get("target")
    if not target:
        return "target_not_approved"
    team = by_id.get(target.get("id"))
    if not team:
        return "target_not_found"
    if team.get("show_id") or team.get("slug") != target.get("slug"):
        return "target_identity_changed"
    if by_slug.get(target["slug"]) != {target["id"]}:
        return "target_slug_ambiguous"
    actual_names = {_key(n) for n in [team.get("name"), team.get("title"), *(team.get("aliases") or [])] if n}
    if not actual_names.intersection({_key(n) for n in target.get("names", [])}):
        return "target_name_changed"
    city = _city((team.get("facts") or {}).get("Город") or team.get("city"))
    if target.get("cities") and city not in {_city(c) for c in target["cities"]}:
        return "target_city_changed"
    return None


def _target_identity(team):
    if team is None:
        return None
    return {"id": str(team["_id"]), "slug": team.get("slug"), "show_id": team.get("show_id"),
            "name": team.get("name"), "title": team.get("title"), "aliases": team.get("aliases") or [],
            "city": _city((team.get("facts") or {}).get("Город") or team.get("city"))}


def _select(ref, name_field, slug_field, year, tournament, path, config, by_id, by_slug):
    name, slug = ref.get(name_field) or "", ref.get(slug_field) or ""
    suffix = re.fullmatch(r"(.*?)\s*\(([^()]*)\)\s*", name)
    eligible, rejected = [], []
    for rule in config["rules"]:
        names = {_key(n) for n in rule["names"]}
        exact = _key(name) in names
        base_match = bool(suffix and _key(suffix.group(1)) in names)
        if not exact and not base_match:
            continue
        cities = {_city(c) for c in rule.get("cities", [])}
        suffix_city = _city(suffix.group(2)) if suffix and not exact else ""
        explicit_city = _city(ref.get("city"))
        years = rule.get("years") or {}
        reason = None
        if path in rule.get("exclude_page_paths", []):
            reason = "excluded_page"
        elif rule.get("page_paths") and path not in rule["page_paths"]:
            reason = "page_not_approved"
        elif rule.get("tournaments") and tournament not in rule["tournaments"]:
            reason = "tournament_not_approved"
        elif rule.get("scopes") and not any(
                (not scope.get("tournament") or scope["tournament"] == tournament)
                and (not scope.get("path") or scope["path"].strip("/") == path)
                and (not scope.get("years") or year in scope["years"])
                for scope in rule["scopes"]):
            reason = "competition_not_approved"
        elif year is None and years:
            reason = "missing_year"
        elif years and (("only" in years and year not in years["only"])
                        or ("min" in years and year < years["min"])
                        or ("max" in years and year > years["max"])):
            reason = "year_not_approved"
        elif suffix_city and suffix_city not in cities:
            reason = "name_city_disagrees"
        elif explicit_city and explicit_city not in cities:
            reason = "city_disagrees"
        elif not (explicit_city or suffix_city) and not rule.get("allow_empty_city"):
            reason = "missing_city"
        elif slug and slug not in rule.get("source_slugs", []):
            reason = "source_slug_not_approved"
        else:
            reason = _target_error(rule, by_id, by_slug)
        if reason:
            rejected.append({"rule": rule["key"], "reason": reason})
        else:
            eligible.append((rule, bool(explicit_city or suffix_city)))
    if len(eligible) == 1:
        return eligible[0][0], eligible[0][1], None
    if eligible:
        return None, False, {"reason": "ambiguous_rules", "rules": [{"rule": r[0]["key"], "reason": "ambiguous_rules"} for r in eligible]}
    if rejected:
        priority = {"target_not_found": 0, "target_not_approved": 0, "city_disagrees": 0,
                    "name_city_disagrees": 0, "excluded_page": 1}
        primary = min(rejected, key=lambda r: priority.get(r["reason"], 2))
        return None, False, {"reason": primary["reason"], "rules": rejected}
    return None, False, None


def _refs(document, legacy=False):
    root, prefix = (document.get("season_data") or {}, "season_data.") if legacy else (document, "")
    for field in (("all_teams", "winners") if legacy else ("teams", "winners")):
        for index, ref in enumerate(root.get(field) or []):
            if isinstance(ref, dict):
                yield ref, f"{prefix}{field}.{index}", False
    for si, stage in enumerate(root.get("stages") or []):
        for gi, game in enumerate(stage.get("games") or []):
            field = "teams" if legacy else "results"
            for ri, ref in enumerate(game.get(field) or []):
                yield ref, f"{prefix}stages.{si}.games.{gi}.{field}.{ri}", True


def _linked_ids(season):
    return {str(ref["team_id"]) for ref, _, _ in _refs(season) if ref.get("team_id")}


def build_lineup_plan(config, teams, seasons, pages, rows, *, rebuild_season_ids=()):
    """Чистая функция: только явно утверждённые составы, остальные ссылки не угадываются."""
    if config.get("version") != 1 or not isinstance(config.get("rules"), list):
        raise ValueError("Неподдерживаемая конфигурация составов")
    keys = [rule["key"] for rule in config["rules"]]
    if len(keys) != len(set(keys)):
        raise ValueError("Повторяется ключ правила составов")
    by_id = {str(t["_id"]): t for t in teams}
    by_slug = {}
    for team in teams:
        if not team.get("show_id") and team.get("slug"):
            by_slug.setdefault(team["slug"], set()).add(str(team["_id"]))
    report = {"version": 1, "repair": "kvn_lineups", "created_at": now_iso(), "mode": "dry_run",
              "status": "planned", "source_changes": [], "derived_changes": [], "unresolved": [],
              "matches": [], "applied": [], "cache_flush_required": False,
              "config_sha256": hashlib.sha256(json.dumps(config, ensure_ascii=False, sort_keys=True).encode()).hexdigest()}
    fixed_seasons = {str(s["_id"]): copy.deepcopy(s) for s in seasons}
    fixed_pages = {str(p["_id"]): copy.deepcopy(p) for p in pages}
    originals = {("seasons", str(s["_id"])): s for s in seasons}
    originals.update({("kvn", str(p["_id"])): p for p in pages})
    changes_by_source, replacements, affected, target_ids = {}, {}, set(rebuild_season_ids), set()
    by_page = {str(s.get("page_id")): str(s["_id"]) for s in seasons if s.get("page_collection") == "kvn"}

    def set_field(ref, path, field, value, rule, context):
        before = ref.get(field, _MISSING)
        if before == value:
            return
        ref[field] = copy.deepcopy(value)
        changes_by_source.setdefault((context["collection"], context["document_id"]), []).append({
            "field": f"{path}.{field}" if path else field, "before": None if before is _MISSING else copy.deepcopy(before),
            "after": copy.deepcopy(value), "existed_before": before is not _MISSING, "rule": rule["key"],
        })

    for collection, documents, legacy in (("seasons", fixed_seasons, False), ("kvn", fixed_pages, True)):
        for doc_id, document in documents.items():
            root = document.get("season_data") or {} if legacy else document
            path = (document.get("full_path") if legacy else document.get("page_path")) or ""
            path = path.strip("/")
            year = to_int(root.get("year"))
            parts = path.split("/")
            tournament = root.get("league_slug") if legacy else document.get("tournament_slug")
            tournament = tournament or (parts[1] if len(parts) >= 3 else "")
            context = {"collection": collection, "document_id": doc_id, "page_path": path, "year": year}
            # Безгородной строке нельзя приписывать город карточки, если протокол явно указывает другой.
            conflicting_city_rules = set()
            for ref, _, result in _refs(document, legacy):
                nf, sf = ("team_name", "team_slug") if legacy and result else ("name", "slug")
                _, _, issue = _select(ref, nf, sf, year, tournament, path, config, by_id, by_slug)
                if issue:
                    conflicting_city_rules.update(r["rule"] for r in issue.get("rules", [])
                                                   if r["reason"] in ("city_disagrees", "name_city_disagrees"))
            for ref, ref_path, result in _refs(document, legacy):
                name_field, slug_field = ("team_name", "team_slug") if legacy and result else ("name", "slug")
                rule, has_city, issue = _select(ref, name_field, slug_field, year, tournament, path, config, by_id, by_slug)
                if rule and not has_city and rule["key"] in conflicting_city_rules:
                    issue = {"reason": "ambiguous_city_in_document", "rule": rule["key"]}
                    rule = None
                if issue:
                    report["unresolved"].append({**context, "path": ref_path, "name": ref.get(name_field),
                                                 "slug": ref.get(slug_field), **issue})
                if not rule:
                    continue
                target = rule["target"]
                target_ids.add(target["id"])
                report["matches"].append({**context, "path": ref_path, "rule": rule["key"], "target_id": target["id"]})
                season_id = by_page.get(doc_id) if legacy else doc_id
                if season_id:
                    affected.add(season_id)
                old_slug, old_id = ref.get(slug_field), ref.get("team_id")
                old_ids = {str(v) for v in (old_id, ref.get("legacy_team_id")) if v}
                old_ids.update(by_slug.get(old_slug, set()))
                page_id = doc_id if legacy else str(document.get("page_id") or "")
                for previous in old_ids - {target["id"]}:
                    replacements.setdefault(page_id, {}).setdefault(previous, set()).add(target["id"])
                slug_changed, id_changed = old_slug != target["slug"], str(old_id or "") != target["id"]
                set_field(ref, ref_path, slug_field, target["slug"], rule, context)
                if not legacy or "team_id" in ref or (result and slug_changed):
                    set_field(ref, ref_path, "team_id", target["id"], rule, context)
                if not legacy and result and (slug_changed or id_changed or ref.get("legacy_team_id")):
                    set_field(ref, ref_path, "legacy_team_id", target["id"], rule, context)
                display = rule.get("display") or {}
                if year in display.get("years", []):
                    label = display["name_with_city"] if has_city else display["name"]
                    set_field(ref, ref_path, name_field, label, rule, context)
                # team_link не влияет на историческую подпись; исправляем лишь существующую внутреннюю ссылку.
                link_container = ref if legacy else ref.get("extra") or {}
                link = link_container.get("team_link")
                parsed_link = urlsplit(link) if link else None
                if parsed_link and (not parsed_link.netloc or parsed_link.hostname in {"humorpedia.ru", "www.humorpedia.ru"}) and parsed_link.path.strip("/").removesuffix(".html") in {
                    f"kvn/teams/{s}" for s in rule.get("source_slugs", [])
                }:
                    link_path = ref_path if legacy else ref_path + ".extra"
                    set_field(link_container, link_path, "team_link", f"/kvn/teams/{target['slug']}", rule, context)

    for page_id, mappings in replacements.items():
        page = fixed_pages.get(page_id)
        if not page or not page.get("team_ids"):
            continue
        season_id = by_page.get(page_id)
        in_use = _linked_ids(fixed_seasons[season_id]) if season_id else set()
        linked = []
        for old_id in page["team_ids"]:
            targets = mappings.get(str(old_id), set())
            values = ([old_id] if not targets or str(old_id) in in_use else []) + sorted(targets)
            linked.extend(value for value in values if value not in linked)
        if linked != page["team_ids"]:
            set_field(page, "", "team_ids", linked, {"key": "page_backlinks"}, {"collection": "kvn", "document_id": page_id})

    sources = []
    for (collection, doc_id), changes in changes_by_source.items():
        fixed = fixed_seasons[doc_id] if collection == "seasons" else fixed_pages[doc_id]
        sources.append({"collection": collection, "original": originals[(collection, doc_id)], "fixed": fixed, "changes": changes})
        report["source_changes"].append({"collection": collection, "document_id": doc_id, "changes": changes})
    derived = []
    for season_id in sorted(affected):
        if season_id not in fixed_seasons:
            report["unresolved"].append({"season_id": season_id, "reason": "missing_season_on_resume"})
            continue
        season = fixed_seasons[season_id]
        expected_rows = [r for r in build_participations(season) if r["kind"] in ("season", "game")]
        expected = {r["_id"]: r for r in expected_rows}
        if len(expected) != len(expected_rows):
            raise ValueError(f"Повторяются ID производных строк сезона {season_id}")
        existing = {r["_id"]: r for r in rows if str(r.get("season_id")) == season_id and r.get("kind") in ("season", "game")}
        upserts = [r for key, r in expected.items() if existing.get(key) != r]
        remove = [r for key, r in existing.items() if key not in expected]
        if upserts or remove:
            derived.append({"season": season, "upserts": upserts, "remove": remove, "existing": existing})
            report["derived_changes"].append({"season_id": season_id, "upsert_ids": [r["_id"] for r in upserts],
                                               "remove_ids": [r["_id"] for r in remove]})
    report["summary"] = {"source_documents": len(sources), "source_fields": sum(len(s["changes"]) for s in sources),
                          "derived_seasons": len(derived), "derived_upserts": sum(len(d["upserts"]) for d in derived),
                          "derived_removals": sum(len(d["remove"]) for d in derived),
                          "matched_refs": len(report["matches"]), "unresolved": len(report["unresolved"])}
    return {"report": report, "sources": sources, "derived": derived, "targets": [by_id[k] for k in sorted(target_ids)]}


async def apply_lineup_plan(db, plan, report_path):
    """CAS включает строки, порядок, год и путь; производные используют общий безопасный writer."""
    report = plan["report"]
    report.update(mode="apply", status="applying")
    write_report(report_path, report)
    try:
        for target in plan["targets"]:
            current = await db.teams.find_one({"_id": target["_id"]})
            if _target_identity(current) != _target_identity(target):
                raise RuntimeError(f"Карточка команды изменилась после проверки: {target['_id']}")
        for source in plan["sources"]:
            original, changes = source["original"], source["changes"]
            fields = {c["field"].split(".")[0] for c in changes}
            fields.update({"updated_at", "full_path", "season_data"} if source["collection"] == "kvn" else
                          {"updated_at", "year", "page_path", "tournament_slug"})
            query = {"_id": original["_id"], **{k: original[k] if k in original else {"$exists": False} for k in fields}}
            result = await db[source["collection"]].update_one(query, {"$set": {c["field"]: c["after"] for c in changes}})
            if result.matched_count != 1:
                raise RuntimeError(f"Источник изменился после проверки: {source['collection']}/{original['_id']}")
            report["applied"].append({"collection": source["collection"], "document_id": str(original["_id"])})
            report["cache_flush_required"] = True
            write_report(report_path, report)
        await apply_repair_plan(db, {"report": report, "sources": [], "derived": plan["derived"]}, report_path)
    except Exception as exc:
        report.update(status="interrupted", error=str(exc))
        write_report(report_path, report)
        raise


async def main(args):
    config = json.loads(args.config.read_text(encoding="utf-8"))
    db = None
    if args.snapshot_dir:
        if args.apply:
            raise ValueError("BSON-снимок доступен только для dry-run")
        import bson
        load = lambda collection: bson.decode_all(gzip.decompress((args.snapshot_dir / f"{collection}-before.bson.gz").read_bytes()))
        teams, seasons, pages, rows = [load(c) for c in ("teams", "seasons", "kvn", "participations")]
    else:
        from dotenv import load_dotenv
        from utils.database import get_db
        load_dotenv()
        db = await get_db()
        teams = await db.teams.find({"show_id": None}).to_list(None)
        seasons = await db.seasons.find({"show": "kvn"}).to_list(None)
        pages = await db.kvn.find({}).to_list(None)
        rows = await db.participations.find({"show": "kvn", "kind": {"$in": ["season", "game"]}}).to_list(None)
    try:
        previous = json.loads(args.report.read_text(encoding="utf-8")) if args.report.exists() else {}
        resume = ()
        if previous.get("repair") == "kvn_lineups":
            if previous.get("status") in ("applying", "interrupted"):
                resume = tuple(d["season_id"] for d in previous.get("derived_changes", []))
            elif previous.get("status") == "planned":
                resume = tuple(previous.get("resumed_season_ids", []))
        plan = build_lineup_plan(config, teams, seasons, pages, rows, rebuild_season_ids=resume)
        if resume:
            write_report(args.report.with_name(args.report.stem + ".previous.json"), previous)
            plan["report"]["resumed_season_ids"] = list(resume)
        write_report(args.report, plan["report"])
        if args.apply:
            try:
                await apply_lineup_plan(db, plan, args.report)
            finally:
                if plan["report"]["cache_flush_required"]:
                    from services.cache import cache_service
                    await cache_service.invalidate_everywhere(db)
                    plan["report"]["cache_flush_required"] = False
                    write_report(args.report, plan["report"])
        print(json.dumps(plan["report"]["summary"], ensure_ascii=False))
        print(f"Отчёт: {args.report}")
    finally:
        if db is not None:
            from utils.database import close_db
            await close_db()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--snapshot-dir", type=Path)
    parser.add_argument("--apply", action="store_true")
    asyncio.run(main(parser.parse_args()))
