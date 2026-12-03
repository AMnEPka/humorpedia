#!/usr/bin/env python3
"""Создать утверждённый каталог команд ВУЛ и связать только редакционные строки.

Без --apply записывается только отчёт. JSON version=1, league_slug="vul", teams:
key/slug/name/city/description/sources/aliases/seasons, необязательные existing_id,
primary_tag. Scope: path/names/slugs/cities/expected_refs, необязательные
display_name/reference_city и selector={game_id,result_index}, {roster_index},
{winner_index} или {kind:"roster"}. previous_id допустим только с selector. seasons=[] создаёт карточку
без вымышленных сезонов. Все сравнения исходных подписей буквальные.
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

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.repair_kvn_lineups import _target_identity  # noqa: E402
from scripts.repair_kvn_team_links import apply_repair_plan, write_report  # noqa: E402
from services.competitions import TeamLookup, build_participations, now_iso, stable_id  # noqa: E402

DEFAULT_CONFIG = ROOT / "data" / "vul_team_catalog.json"
_MISSING = object()


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _strings(value, *, empty=False):
    return (isinstance(value, list) and bool(value)
            and all(isinstance(v, str) and (empty or bool(v.strip())) for v in value)
            and len(set(value)) == len(value))


def _validate(config):
    _require(config.get("version") == 1 and config.get("league_slug") == "vul"
             and isinstance(config.get("teams"), list), "Неподдерживаемый пакет каталога ВУЛ")
    keys, slugs, ids = set(), set(), set()
    for team in config["teams"]:
        for field in ("key", "slug", "name", "city") + (() if team.get("existing_id") else ("description",)):
            _require(isinstance(team.get(field), str) and bool(team[field].strip()), f"Пустое поле команды: {field}")
        _require(re.fullmatch(r"[a-z0-9]+(?:[-_][a-z0-9]+)*", team["slug"]), "Некорректный slug команды")
        _require(team["key"] not in keys and team["slug"] not in slugs, "Повторяется key или slug команды")
        keys.add(team["key"])
        slugs.add(team["slug"])
        if "existing_id" in team:
            _require(isinstance(team["existing_id"], str) and bool(team["existing_id"])
                     and team["existing_id"] not in ids, "Некорректный или повторный existing_id")
            ids.add(team["existing_id"])
        if "primary_tag" in team:
            _require(isinstance(team["primary_tag"], str) and bool(team["primary_tag"].strip()), "Пустой primary_tag")
        _require(isinstance(team.get("aliases", []), list)
                 and all(isinstance(a, str) and a.strip() for a in team.get("aliases", [])), "Некорректные aliases")
        _require(_strings(team.get("sources")), "Для каждой команды нужны источники")
        for source in team["sources"]:
            url = urlsplit(source)
            _require(url.scheme in ("http", "https") and bool(url.netloc), "Некорректный URL источника")
        _require(isinstance(team.get("seasons"), list), "seasons должен быть списком")
        for scope in team["seasons"]:
            _require(isinstance(scope.get("path"), str)
                     and re.fullmatch(r"kvn/vul/[^/]+", scope["path"]), "Scope вне ВУЛ")
            for field in ("names", "slugs", "cities"):
                _require(_strings(scope.get(field), empty=field != "names"), f"Некорректный scope.{field}")
            _require(type(scope.get("expected_refs")) is int and scope["expected_refs"] > 0, "Нужен положительный expected_refs")
            for field in ("display_name", "reference_city", "previous_id"):
                if field in scope:
                    _require(isinstance(scope[field], str) and bool(scope[field].strip()), f"Пустой {field}")
            selector = scope.get("selector")
            if selector is not None:
                _require(isinstance(selector, dict), "Некорректный selector")
                if selector == {"kind": "roster"}:
                    pass  # Единственность подтверждается точными names/slugs/cities и expected_refs=1.
                elif set(selector) == {"game_id", "result_index"}:
                    _require(isinstance(selector["game_id"], str) and bool(selector["game_id"])
                             and type(selector["result_index"]) is int and selector["result_index"] >= 0,
                             "Некорректный selector игры")
                else:
                    _require(set(selector) in ({"roster_index"}, {"winner_index"})
                             and type(next(iter(selector.values()), None)) is int
                             and next(iter(selector.values())) >= 0, "Некорректный selector списка")
                _require(scope["expected_refs"] == 1, "Точный selector требует expected_refs=1")
            _require(not scope.get("previous_id") or selector is not None, "previous_id требует точный selector")
            _require(not ({"display_name", "reference_city"} & set(scope)) or selector is not None,
                     "Изменение подписи/города требует точный selector")


def team_id(spec):
    return spec.get("existing_id") or stable_id("vul-team-catalog", spec["key"], spec["slug"])


def _primary_tag(spec):
    return spec.get("primary_tag") or f"{spec['name']} ({spec['city']})"


def _card_stub(spec):
    return {"_id": team_id(spec), "slug": spec["slug"], "name": spec["name"], "title": spec["name"],
            "facts": {"Город": spec["city"]}, "aliases": list(spec.get("aliases", [])),
            "show_id": None, "team_type": "kvn", "status": "published", "primary_tag": _primary_tag(spec)}


def _card_check(spec, teams):
    """Не превращать найденную по одному slug/названию карточку в утверждённую."""
    wanted = team_id(spec)
    by_id = [t for t in teams if str(t["_id"]) == wanted]
    _require(len(by_id) <= 1, f"Повторяется ID карточки {wanted}")
    current = by_id[0] if by_id else None
    _require(not spec.get("existing_id") or current is not None, f"Не найден existing_id {wanted}")
    slug_owners = {str(t["_id"]) for t in teams if not t.get("show_id") and t.get("slug") == spec["slug"]}
    _require(slug_owners <= {wanted}, f"Slug уже принадлежит другой команде КВН: {spec['slug']}")
    if current:
        _require(not current.get("show_id") and current.get("team_type", "kvn") == "kvn"
                 and current.get("slug") == spec["slug"] and current.get("status") != "archived",
                 f"Изменилась принадлежность карточки {wanted}")
        names = {TeamLookup.name_key(v) for v in (current.get("name"), current.get("title"), *(current.get("aliases") or [])) if v}
        expected_names = {TeamLookup.name_key(v) for v in (spec["name"], *spec.get("aliases", []))}
        _require(bool(names & expected_names)
                 and TeamLookup.name_key((current.get("facts") or {}).get("Город") or current.get("city")) == TeamLookup.name_key(spec["city"]),
                 f"Имя/город карточки не подтверждены: {spec['slug']}")
        _require(bool(spec.get("existing_id")) or current.get("status") == "published",
                 "Ранее созданная карточка больше не опубликована")
    else:
        for other in teams:
            names = {TeamLookup.name_key(v) for v in (other.get("name"), other.get("title"), *(other.get("aliases") or [])) if v}
            city = TeamLookup.name_key((other.get("facts") or {}).get("Город") or other.get("city"))
            _require(other.get("show_id") or city != TeamLookup.name_key(spec["city"])
                     or not names.intersection({TeamLookup.name_key(v) for v in (spec["name"], *spec.get("aliases", []))}),
                     f"Уже существует одноимённая команда этого города: {other['_id']}")
            _require(str(other.get("primary_tag") or "").casefold() != _primary_tag(spec).casefold(),
                     f"Занят primary_tag: {_primary_tag(spec)}")
    return current


def _refs(season):
    for field in ("teams", "winners"):
        for index, ref in enumerate(season.get(field) or []):
            yield (field, index), ref, f"{field}.{index}", None
    for si, stage in enumerate(season.get("stages") or []):
        for gi, game in enumerate(stage.get("games") or []):
            for ri, ref in enumerate(game.get("results") or []):
                yield ("game", si, gi, ri), ref, f"stages.{si}.games.{gi}.results.{ri}", game


def _selected(address, game, selector):
    if selector is None:
        return True
    if selector == {"kind": "roster"}:
        return address[0] == "teams"
    if "roster_index" in selector:
        return address == ("teams", selector["roster_index"])
    if "winner_index" in selector:
        return address == ("winners", selector["winner_index"])
    return address[0] == "game" and game.get("id") == selector["game_id"] and address[-1] == selector["result_index"]


def _matches(ref, scope, spec, *, legacy=False, result=False):
    if not isinstance(ref, dict):
        return False
    nf, sf = ("team_name", "team_slug") if legacy and result else ("name", "slug")
    original = ((ref.get(nf) or "") in scope["names"] and (ref.get(sf) or "") in scope["slugs"]
                and (ref.get("city") or "") in scope["cities"])
    # Уже исправленное состояние допускается только при собственном ID и slug.
    corrected = (str(ref.get("team_id") or "") == team_id(spec) and ref.get(sf) == spec["slug"]
                 and (ref.get(nf) or "") in scope["names"] + [scope.get("display_name", "")]
                 and (ref.get("city") or "") in scope["cities"] + [scope.get("reference_city", "")])
    return original or corrected


def _mirror(page, address, game):
    root = page["season_data"]
    if address[0] != "game":
        field = "all_teams" if address[0] == "teams" else "winners"
        return root[field][address[1]], f"season_data.{field}.{address[1]}"
    _, si, gi, ri = address
    raw_game = root["stages"][si]["games"][gi]
    _require(raw_game.get("name", "") == game.get("name", "")
             and raw_game.get("id") in (None, "", game.get("legacy_id"), game.get("id"))
             and len(raw_game.get("teams") or []) == len(game.get("results") or []), "Игровое зеркало изменилось")
    return raw_game["teams"][ri], f"season_data.stages.{si}.games.{gi}.teams.{ri}"


def _key(ref):
    if ref.get("team_id"):
        return f"team:{ref['team_id']}"
    if ref.get("slug"):
        return f"slug:{ref['slug']}"
    if ref.get("name"):
        return f"name:{ref['name'].strip().lower()}"
    return None


def _guard_ref(ref, scope, spec, *, legacy=False, result=False):
    _require(_matches(ref, scope, spec, legacy=legacy, result=result), "Строка не соответствует утверждённым значениям")
    allowed = {team_id(spec), scope.get("previous_id"), None, ""}
    for container in (ref, ref.get("extra") or {}):
        _require(isinstance(container, dict) and not container.get("person_id"), "Ссылка принадлежит человеку")
        for field in ("team_id", "legacy_team_id"):
            _require(container.get(field) in allowed, f"Чужой {field}: {container.get(field)}")
    extra = ref.get("extra") or {}
    for field in ("slug", "team_slug"):
        if field in extra:
            _require((extra[field] or "") in scope["slugs"] + [spec["slug"]], "В extra скрыт другой slug")
    for field in ("name", "team_name"):
        if field in extra:
            _require((extra[field] or "") in scope["names"] + [scope.get("display_name", "")], "В extra скрыто другое имя")
    if "city" in extra:
        _require((extra["city"] or "") in scope["cities"] + [scope.get("reference_city", "")], "В extra скрыт другой город")


def _source_guard(document, legacy):
    fields = ("full_path", "season_data", "team_ids", "updated_at") if legacy else (
        "show", "tournament_id", "tournament_slug", "page_collection", "page_id", "page_path",
        "year", "teams", "winners", "stages", "extra", "updated_at")
    return {field: copy.deepcopy(document[field]) if field in document else {"$exists": False} for field in fields}


def _derived_plan(season, rows, target_ids, old_keys, game_allowed, previous_ids):
    generated_list = [r for r in build_participations(season) if r["kind"] in ("season", "game")]
    generated = {r["_id"]: r for r in generated_list}
    _require(len(generated) == len(generated_list), "Повторяется ID производной строки")
    relevant = [r for r in rows if str(r.get("season_id")) == str(season["_id"]) and r.get("kind") in ("season", "game")]
    existing = {r["_id"]: r for r in relevant}
    _require(len(existing) == len(relevant), "Повторяется существующее участие")

    def check_context(old):
        _require(all(old.get(field) == season.get(field) for field in ("show", "tournament_id", "tournament_slug")),
                 "Производная строка относится к другому шоу/турниру")

    desired = {key: row for key, row in generated.items()
               if (row["kind"] == "season" and row.get("team_id") in target_ids | previous_ids)
               or (row["kind"] == "game" and key in game_allowed and row.get("team_id") in target_ids)}
    expected = {}
    for key, row in desired.items():
        old = existing.get(key)
        if old:
            check_context(old)
            allowed = game_allowed.get(key, {}).get("ids", {row.get("team_id")})
            _require(old.get("kind") == row["kind"] and not old.get("person_id")
                     and old.get("team_id") in allowed | {None, ""}, "Чужая производная строка на месте целевой")
            if row["kind"] == "game":
                keys = game_allowed.get(key, {}).get("keys", {row["participant_key"]})
                _require(old.get("game_id") == row.get("game_id") and old.get("participant_key") in keys,
                         "Изменились game_id или участник игровой строки")
            else:
                _require(old.get("participant_key") == row.get("participant_key"), "Изменился ключ сезонного участия")
        if old and row["kind"] == "game":
            # Это ремонт ссылок: даже у выбранной игровой строки ручные баллы,
            # место, переход и прочие поля протокола не возвращаются из canonical.
            fields = {"team_id", "slug", "participant_key"} | game_allowed[key]["display_fields"]
            expected[key] = {**copy.deepcopy(old), **{field: row[field] for field in fields}}
        else:
            expected[key] = {**copy.deepcopy(old or {}), **row}
    remove = []
    for participant_key, owners in sorted(old_keys.items()):
        row_id = stable_id(season["_id"], "season", participant_key)
        old = existing.get(row_id)
        if old is None or row_id in generated:
            continue
        check_context(old)
        _require(len(owners) == 1, "Старый сезонный итог объединяет разные подтверждённые команды")
        target = next(iter(owners))
        allowed_id = participant_key.removeprefix("team:") if participant_key.startswith("team:") else None
        _require(old.get("kind") == "season" and old.get("participant_key") == participant_key
                 and not old.get("person_id") and old.get("team_id") in {None, "", allowed_id},
                 "Удаляемый сезонный итог имеет чужую идентичность")
        target_summary = stable_id(season["_id"], "season", f"team:{target}")
        _require(target_summary in expected, "Нет нового сезонного итога для переноса данных")
        for field, value in old.items():
            if field not in generated[target_summary]:
                _require(field not in expected[target_summary] or expected[target_summary][field] == value,
                         f"Конфликт дополнительного поля участия: {field}")
                expected[target_summary][field] = copy.deepcopy(value)
        remove.append(old)
    upserts = [row for key, row in expected.items() if existing.get(key) != row]
    return {"season": season, "existing": existing, "upserts": upserts, "remove": remove} if upserts or remove else None


def build_catalog_plan(config, teams, seasons, pages, rows):
    """Чистый all-or-nothing план; неполный/чужой источник запрещает весь apply."""
    _validate(config)
    report = {"version": 1, "repair": "vul_team_catalog", "created_at": now_iso(), "mode": "dry_run",
              "status": "planned", "config_sha256": hashlib.sha256(json.dumps(config, ensure_ascii=False, sort_keys=True).encode()).hexdigest(),
              "creations": [], "source_changes": [], "derived_changes": [], "matches": [], "unresolved": [],
              "applied": [], "cache_flush_required": False}
    empty = lambda: {"report": report, "creations": [], "sources": [], "derived": [], "targets": [], "guards": []}
    try:
        creations, targets, all_teams = [], {}, list(teams)
        for spec in config["teams"]:
            current = _card_check(spec, all_teams)
            if current is None:
                creations.append(copy.deepcopy(spec))
                current = _card_stub(spec)
                all_teams.append(current)
                report["creations"].append({**copy.deepcopy(spec), "id": team_id(spec), "status": "published"})
            targets[team_id(spec)] = current
        by_id = {str(t["_id"]): t for t in all_teams}
        season_pairs = {}
        for spec in config["teams"]:
            for scope in spec["seasons"]:
                path = scope["path"]
                if path not in season_pairs:
                    candidates = [s for s in seasons if s.get("page_path", "").strip("/") == path]
                    _require(len(candidates) == 1, f"Сезон не найден или повторяется: {path}")
                    original = candidates[0]
                    _require(original.get("show") == "kvn" and original.get("tournament_slug") == "vul"
                             and original.get("participant_type", "team") == "team" and original.get("page_collection") == "kvn",
                             f"Источник не является сезоном команд ВУЛ: {path}")
                    matched_pages = [p for p in pages if str(p["_id"]) == str(original.get("page_id"))]
                    _require(len(matched_pages) == 1, f"Нет единственного зеркала сезона: {path}")
                    original_page = matched_pages[0]
                    _require(original_page.get("full_path", "").strip("/") == path
                             and isinstance(original_page.get("season_data"), dict), f"Изменилось зеркало {path}")
                    _require(original_page["season_data"].get("year") in (None, original.get("year")), "Год зеркала не совпадает")
                    season_pairs[path] = {"season": copy.deepcopy(original), "page": copy.deepcopy(original_page),
                                          "old_season": original, "old_page": original_page, "changes": {"seasons": [], "kvn": []},
                                          "targets": set(), "previous": set(), "old_keys": {}, "game_allowed": {}, "selected": set()}
                pair = season_pairs[path]
                season, page = pair["season"], pair["page"]
                previous = scope.get("previous_id")
                if previous:
                    old_team = by_id.get(previous)
                    _require(previous != team_id(spec) and old_team is not None and not old_team.get("show_id")
                             and old_team.get("team_type", "kvn") == "kvn", "previous_id не является другой командой КВН")
                    targets[previous] = old_team
                    pair["previous"].add(previous)
                refs = [(a, r, p, g) for a, r, p, g in _refs(season)
                        if _selected(a, g, scope.get("selector")) and _matches(r, scope, spec)]
                _require(len(refs) == scope["expected_refs"], f"{spec['key']} / {path}: expected_refs={scope['expected_refs']}, найдено {len(refs)}")
                target = team_id(spec)
                pair["targets"].add(target)
                # Конфигурация хранит и прежние ключи: новый dry-run чинит derived после любого прерывания.
                old_keys = {f"name:{name.strip().lower()}" for name in scope["names"]}
                old_keys.update(f"slug:{slug}" for slug in scope["slugs"] if slug)
                if previous:
                    old_keys.add(f"team:{previous}")
                for key in old_keys:
                    pair["old_keys"].setdefault(key, set()).add(target)

                def put(collection, container, base, field, value):
                    old = container.get(field, _MISSING)
                    if old == value:
                        return
                    pair["changes"][collection].append({"field": f"{base}.{field}" if base else field,
                                                         "before": None if old is _MISSING else copy.deepcopy(old),
                                                         "existed_before": old is not _MISSING, "after": copy.deepcopy(value)})
                    container[field] = copy.deepcopy(value)

                for address, ref, ref_path, game in refs:
                    _require(address not in pair["selected"], "Два правила выбирают одну строку")
                    pair["selected"].add(address)
                    result = address[0] == "game"
                    raw, raw_path = _mirror(page, address, game)
                    _guard_ref(ref, scope, spec, result=result)
                    _guard_ref(raw, scope, spec, legacy=True, result=result)
                    before_key = _key(ref)
                    if before_key:
                        pair["old_keys"].setdefault(before_key, set()).add(target)
                    if result:
                        row_id = stable_id(season["_id"], "game", game["id"], address[-1])
                        pair["game_allowed"][row_id] = {"ids": {target, previous},
                            "keys": old_keys | {f"team:{target}"} | ({before_key} if before_key else set()),
                            "display_fields": ({"name"} if "display_name" in scope else set())
                                              | ({"city"} if "reference_city" in scope else set())}
                    for collection, current, base, legacy in (("seasons", ref, ref_path, False), ("kvn", raw, raw_path, True)):
                        nf, sf = ("team_name", "team_slug") if legacy and result else ("name", "slug")
                        put(collection, current, base, sf, spec["slug"])
                        put(collection, current, base, "team_id", target)
                        if not legacy and result:
                            put(collection, current, base, "legacy_team_id", target)
                        for config_field, field in (("display_name", nf), ("reference_city", "city")):
                            if config_field in scope:
                                put(collection, current, base, field, scope[config_field])
                        if not legacy:
                            # _legacy_team_ref возвращает extra поверх обычных полей.
                            extra = copy.deepcopy(current.get("extra") or {})
                            if not result:
                                extra["team_id"] = target
                            desired = {"team_id": target, "legacy_team_id": target, "slug": spec["slug"], "team_slug": spec["slug"],
                                       "name": current.get(nf), "team_name": current.get(nf), "city": current.get("city")}
                            for field in set(extra) & set(desired):
                                extra[field] = desired[field]
                            if extra != (current.get("extra") or {}):
                                put(collection, current, base, "extra", extra)
                        elif current.get("legacy_team_id"):
                            put(collection, current, base, "legacy_team_id", target)
                    report["matches"].append({"key": spec["key"], "path": path, "field": ref_path, "target_id": target})
        sources, derived, guards = [], [], []
        for path, pair in season_pairs.items():
            for collection, old_key, fixed_key in (("seasons", "old_season", "season"), ("kvn", "old_page", "page")):
                old = pair[old_key]
                guard = _source_guard(old, collection == "kvn")
                guards.append({"collection": collection, "_id": old["_id"], "fields": guard})
                changes = pair["changes"][collection]
                if changes:
                    sources.append({"collection": collection, "original": old, "fixed": pair[fixed_key], "changes": changes})
                    report["source_changes"].append({"collection": collection, "document_id": str(old["_id"]), "changes": changes})
            item = _derived_plan(pair["season"], rows, pair["targets"], pair["old_keys"], pair["game_allowed"], pair["previous"])
            if item:
                derived.append(item)
                report["derived_changes"].append({"season_id": str(pair["season"]["_id"]),
                                                   "upsert_ids": [r["_id"] for r in item["upserts"]],
                                                   "remove_ids": [r["_id"] for r in item["remove"]]})
        report["summary"] = {"new_cards": len(creations), "selected_refs": len(report["matches"]),
                             "source_documents": len(sources), "source_fields": sum(len(s["changes"]) for s in sources),
                             "derived_upserts": sum(len(d["upserts"]) for d in derived),
                             "derived_removals": sum(len(d["remove"]) for d in derived), "unresolved": 0}
        return {"report": report, "creations": creations, "sources": sources, "derived": derived,
                "targets": list(targets.values()), "guards": guards}
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        report["unresolved"].append({"reason": str(exc)})
        report["summary"] = {"unresolved": len(report["unresolved"])}
        return empty()


def make_team_model(spec):
    """Обычная модель и штатный scaffold; никаких выдуманных состава/капитана/года."""
    from models.content import Team
    from routes.content_teams import _ensure_team_scaffold_fields, _team_placeholder_logo
    content = f"<p>{html.escape(spec['description'])}</p><p>Источники: " + ", ".join(
        f'<a href="{html.escape(url, quote=True)}">{index + 1}</a>' for index, url in enumerate(spec["sources"])) + ".</p>"
    intro = {"id": stable_id(team_id(spec), "intro"), "type": "text_block", "order": 10, "visible": True, "data": {"content": content}}
    facts, order, modules = _ensure_team_scaffold_fields({"facts": {"Город": spec["city"]}, "modules": [intro]},
                                                       name=spec["name"], city=spec["city"])
    # Стабильные ID облегчают проверку и не меняются между dry-run/retry.
    for index, module in enumerate(modules):
        module["id"] = stable_id(team_id(spec), "module", index, module["type"])
    return Team(_id=team_id(spec), title=spec["name"], name=spec["name"], slug=spec["slug"],
                show_id=None, team_type="kvn", status="published", aliases=spec.get("aliases", []),
                primary_tag=_primary_tag(spec), tags=[], logo=_team_placeholder_logo(spec["slug"]),
                facts=facts, facts_order=order, modules=modules,
                seo={"meta_title": f"{spec['name']} ({spec['city']}) — команда КВН", "meta_description": spec["description"],
                     "keywords": [spec["name"], spec["city"], "КВН", "Высшая украинская лига"]})


async def _create_card(db, spec):
    from services.crud import create_content
    await create_content("teams", make_team_model(spec), published_status="published")


async def apply_catalog_plan(db, plan, report_path):
    """Новые карточки → CAS источников → штатный безопасный writer производных."""
    report = plan["report"]
    _require(not report["unresolved"], "Применение заблокировано: проверьте unresolved")
    # Даже apply без новых записей завершает сброс кеша после прежнего сбоя;
    # это не зависит от пути отчёта и промежуточных dry-run.
    report.update(mode="apply", status="applying", cache_flush_required=True)
    write_report(report_path, report)
    try:
        for guard in plan["guards"]:
            query = {"_id": guard["_id"], **guard["fields"]}
            if not await db[guard["collection"]].find_one(query):
                raise RuntimeError(f"Источник изменился после проверки: {guard['collection']}/{guard['_id']}")
        for target in plan["targets"]:
            if any(team_id(spec) == str(target["_id"]) for spec in plan["creations"]):
                continue
            current = await db.teams.find_one({"_id": target["_id"]})
            if _target_identity(current) != _target_identity(target) or current.get("status") != target.get("status"):
                raise RuntimeError(f"Карточка изменилась после проверки: {target['_id']}")
        if plan["creations"]:
            indexes = await db.teams.index_information()
            _require(any(index.get("unique") and list(index.get("key", [])) == [("show_id", 1), ("slug", 1)]
                         and not index.get("partialFilterExpression") and not index.get("sparse")
                         for index in indexes.values()), "Нет уникального индекса show_id+slug; создание запрещено")
        for spec in plan["creations"]:
            live_teams = await db.teams.find({}).to_list(None)
            _require(_card_check(spec, live_teams) is None, "Карточка появилась после dry-run; запустите проверку заново")
            # После любой ошибки CRUD могли измениться tags или teams; кеш сбрасывается и при прерывании.
            report["cache_flush_required"] = True
            await _create_card(db, spec)
            current = await db.teams.find_one({"_id": team_id(spec)})
            _require(current is not None and _card_check(spec, [current]) is not None, "Не подтверждена созданная карточка")
            plan["targets"] = [current if str(t["_id"]) == team_id(spec) else t for t in plan["targets"]]
            report["applied"].append({"collection": "teams", "document_id": team_id(spec), "slug": spec["slug"]})
            write_report(report_path, report)
        for source in plan["sources"]:
            guard = next(g for g in plan["guards"] if g["collection"] == source["collection"]
                         and g["_id"] == source["original"]["_id"])
            result = await db[source["collection"]].update_one(
                {"_id": guard["_id"], **guard["fields"]},
                {"$set": {change["field"]: change["after"] for change in source["changes"]}})
            if result.matched_count != 1:
                raise RuntimeError(f"Источник изменился после проверки: {source['collection']}/{guard['_id']}")
            report["applied"].append({"collection": source["collection"], "document_id": str(guard["_id"])})
            report["cache_flush_required"] = True
            write_report(report_path, report)
        await apply_repair_plan(db, {"report": report, "sources": [], "derived": plan["derived"]}, report_path)
    except Exception as exc:
        report.update(status="interrupted", error=str(exc))
        write_report(report_path, report)
        raise


def load_snapshot(directory, suffix):
    import bson
    return [bson.decode_all(gzip.decompress((directory / f"{collection}-{suffix}.bson.gz").read_bytes()))
            for collection in ("teams", "seasons", "kvn", "participations")]


async def _load_live(db):
    teams = await db.teams.find({}).to_list(None)
    seasons = await db.seasons.find({"show": "kvn", "tournament_slug": "vul"}).to_list(None)
    pages = await db.kvn.find({"_id": {"$in": [s["page_id"] for s in seasons if s.get("page_collection") == "kvn"]}}).to_list(None)
    rows = await db.participations.find({"season_id": {"$in": [s["_id"] for s in seasons]}, "kind": {"$in": ["season", "game"]}}).to_list(None)
    return teams, seasons, pages, rows


async def main(args):
    config = json.loads(args.config.read_text(encoding="utf-8"))
    if args.snapshot_dir:
        _require(not args.apply, "BSON-снимок доступен только для dry-run")
        plan = build_catalog_plan(config, *load_snapshot(args.snapshot_dir, args.snapshot_suffix))
        write_report(args.report, plan["report"])
    else:
        from dotenv import load_dotenv
        from utils.database import close_db, get_db
        load_dotenv()
        db = await get_db()
        try:
            if args.apply:
                from services.season_import import import_lock
                async with import_lock(db):
                    plan = build_catalog_plan(config, *await _load_live(db))
                    write_report(args.report, plan["report"])
                    try:
                        await apply_catalog_plan(db, plan, args.report)
                    finally:
                        if plan["report"]["cache_flush_required"]:
                            from services.cache import cache_service
                            await cache_service.invalidate_everywhere(db)
                            plan["report"].update(cache_flush_required=False, cache_flushed=True)
                            write_report(args.report, plan["report"])
            else:
                plan = build_catalog_plan(config, *await _load_live(db))
                write_report(args.report, plan["report"])
        finally:
            await close_db()
    print(json.dumps(plan["report"]["summary"], ensure_ascii=False))
    if plan["report"]["unresolved"]:
        raise SystemExit(2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--snapshot-dir", type=Path)
    parser.add_argument("--snapshot-suffix", choices=("before", "after", "final"), default="after")
    parser.add_argument("--apply", action="store_true")
    asyncio.run(main(parser.parse_args()))
