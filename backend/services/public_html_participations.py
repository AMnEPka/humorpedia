"""Safe text/table projection of the existing public TeamParticipations DTO."""
from decimal import Decimal, ROUND_HALF_UP
from html import escape
from urllib.parse import quote
import math
import re

from services.html_text import safe_url
from services.kvn_stage_labels import kvn_stage_label


_STAGE_RESULTS = {"final":"Финалист", "1/2":"Полуфинал", "1/4":"Четвертьфинал", "1/8":"1/8 финала"}


def _string(value):
    return str(value) if value is not None else ""


def _link(label, path):
    label = escape(_string(label))
    target = safe_url(path if path.startswith("/") else "/" + path) if isinstance(path, str) and path else None
    return '<a href="' + escape(target, quote=True) + '">' + label + '</a>' if target else label


def _title(tournament):
    return tournament.get("title") or tournament.get("short_title") or tournament.get("slug") or ""


def _same_name(first, second):
    def normalized(value):
        return re.sub('[«»"]', "", re.sub(r"\([^)]*\)", "", _string(value).lower().replace("ё", "е"))).strip()
    return not second or normalized(first) == normalized(second)


def _date(value):
    value = _string(value)
    match = re.match(r"^(\d{4})-(\d{2})-(\d{2})", value)
    return f"{match[3]}.{match[2]}.{match[1]}" if match else value


def _score(value):
    if value is None or value == "": return ""
    try: number = float(value)
    except (ValueError, TypeError): return _string(value)
    if math.isnan(number): return _string(value)
    if math.isinf(number): return "Infinity" if number > 0 else "-Infinity"
    if number.is_integer(): return str(int(number))
    # JS toFixed rounds the binary Number, with ties away from zero.
    rounded = Decimal.from_float(number).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return format(rounded, ".2f").rstrip("0").replace(".", ",")


def _season_result(season, *, kvn=False):
    if season.get("is_champion"):
        return "Чемпион"
    result = _STAGE_RESULTS.get(season.get("best_stage_code")) or season.get("best_stage_name") or "Участник сезона"
    return kvn_stage_label(result) if kvn else result


def _games_table(season, games, *, kvn=False):
    parts = ["<table><thead><tr><th>Этап</th><th>Игра</th><th>Дата</th><th>Место</th><th>Баллы</th></tr></thead><tbody>"]
    for game in games:
        name = _string(game.get("game_name") or game.get("stage_name") or "Игра")
        stage_name = _string(game.get("stage_name"))
        if kvn:
            name = kvn_stage_label(name, numbered=True)
            stage_name = kvn_stage_label(stage_name)
        season_path = game.get("season_path") or season.get("season_path") or ""
        game_id = _string(game.get("game_id"))
        if game_id.strip() and season_path.lstrip("/").startswith("kvn/"):
            target = season_path.split("#", 1)[0] + "#game-" + quote(game_id, safe="~!*'()-._")
            name = _link(name, target)
        else:
            name = escape(name)
        if game.get("passed"):
            name += " прошла дальше"
        if game.get("is_additional"):
            name += " добор"
        place = _string(game.get("place")) if game.get("place") else ""
        if place and game.get("participants_count"):
            place += " из " + str(game["participants_count"])
        cells = [escape(stage_name), name,
                 escape(_date(game.get("date"))), escape(place), escape(_score(game.get("total")))]
        parts.append("<tr>" + "".join("<td>" + cell + "</td>" for cell in cells) + "</tr>")
    parts.append("</tbody></table>")
    return "".join(parts)


def _game_count(count):
    if count % 100 in {11, 12, 13, 14}:
        noun = "игр"
    else:
        noun = {1: "игра", 2: "игры", 3: "игры", 4: "игры"}.get(count % 10, "игр")
    return f"{count} {noun}"


def _season_order(season):
    year = _string(season.get("season_year"))
    tournament_order = (season.get("tournament") or {}).get("order")
    return -(int(year) if year.isdecimal() else 0), tournament_order if tournament_order is not None else 999


def render_kvn_team_seasons(data, team_name):
    seasons = data.get("seasons") or []
    if not seasons:
        return ""
    parts = [
        '<span id="results"></span><span id="season-results"></span>',
        '<table><thead><tr><th scope="col">Сезон</th><th scope="col">Лига</th>'
        '<th scope="col">Итог</th><th scope="col">Игры</th></tr></thead><tbody>',
    ]
    for season in sorted(seasons, key=_season_order):
        year = _string(season.get("season_year") or "—")
        label = _title(season.get("tournament") or {}) or season.get("season_title") or "Сезон"
        league = _link(label, season.get("season_path"))
        if season.get("name") and not _same_name(season["name"], team_name):
            league += "<div>как «" + escape(season["name"]) + "»</div>"
        games = season.get("games") or []
        disclosure = "Нет протоколов"
        if games:
            count = _game_count(len(games))
            summary = escape(f"{count} за {year} год, {label}", quote=True)
            disclosure = f'<details><summary aria-label="{summary}">{count}</summary>{_games_table(season, games, kvn=True)}</details>'
        identifier = escape(_string(season.get("season_id") or season.get("_id")), quote=True)
        parts.append(
            f'<tr id="participation-season-{identifier}"><th scope="row">{escape(year)}</th>'
            f'<td>{league}</td><td>{escape(_season_result(season, kvn=True))}</td><td>{disclosure}</td></tr>'
        )
    parts.append("</tbody></table>")
    return "".join(parts)


def render_team_participations(data, team_name):
    seasons = data.get("seasons") or []
    if not seasons: return ""
    groups = {}
    for season in seasons:
        group = groups.setdefault(season.get("tournament_id"), {"tournament":season.get("tournament") or {}, "seasons":[]})
        group["seasons"].append(season)
    parts = []
    champions = [season for season in seasons if season.get("is_champion")]
    if champions:
        labels = [f"{_title(season.get('tournament') or {})} {season.get('season_year') or ''}" for season in champions]
        parts.append("<p>Чемпион: " + escape(", ".join(labels)) + "</p>")
    ordered = sorted(groups.values(), key=lambda group: group["tournament"].get("order") if group["tournament"].get("order") is not None else 999)
    for group in ordered:
        tournament = group["tournament"]
        parts.append("<h3>" + _link(_title(tournament), tournament.get("page_path")) + "</h3>")
        for season in group["seasons"]:
            identifier = _string(season.get("season_id") or season.get("_id"))
            parts.append('<div id="participation-season-' + escape(identifier, quote=True) + '">')
            parts.append("<h4>" + _link(season.get("season_title"), season.get("season_path")) + "</h4>")
            result = _season_result(season)
            summary = _string(season.get("season_year") or "—") + " · " + result
            if season.get("name") and not _same_name(season["name"], team_name): summary += " · как «" + season["name"] + "»"
            games = season.get("games") or []
            if games:
                summary += " · игр: " + str(len(games))
                if season.get("wins"): summary += ", побед: " + str(season["wins"])
            parts.append("<p>" + escape(summary) + "</p>")
            if games:
                parts.append(_games_table(season, games))
            parts.append("</div>")
    return "".join(parts)
