"""Read the selected show's public cast without rebuilding participation records."""

import re
from urllib.parse import unquote, urlsplit

from services.show_appearances import Node, Tree, module_parts, table_grid, text


AVAILABLE = {"status": "published"}
META_FIELDS = {field: 1 for field in (
    "id", "slug", "full_path", "title", "name", "aliases", "parent_id",
    "status", "visible", "enabled", "hidden",
)}
CAST_HEADING = re.compile(r"участник|резидент|состав|акт[её]р|комики|победител|финалист|ведущ|гост|зв[её]зд", re.I)
OTHER_HEADING = re.compile(r"жюри|наставник|автор|продюсер|история|правила|формат", re.I)
CAST_SENTENCE = re.compile(
    r"^(?:в состав\b|состав\b|(?:основн\w+\s+)?участник\w*\b|"
    r"(?:основн\w+\s+)?участниц\w*\b|акт[её]ры\b|комики\b|резиденты\b|ведущ\w*\b|"
    r"(?:приглаш[её]нн\w+\s+)?(?:гости|зв[её]зды)\s*:|"
    r"в\s+[^:]{0,160}\bв качестве\s+(?:приглаш[её]нн\w+\s+)?(?:зв[её]зд|гостей)\s+выступали\s*:)", re.I,
)
CAST_COLUMN = re.compile(r"^(?:участники?|участницы?|акт[её]ры?|комики?|резиденты?|"
                         r"состав(?: команды)?|команды?|победител[ьи]|финалисты?|"
                         r"ведущ(?:ий|ая|ие)|(?:приглаш[её]нн\w+ |зв[её]здн\w+ )?"
                         r"(?:гост[ьи]|гость|зв[её]зд[аы])(?: выпуска)?)$", re.I)
SITE_HOSTS = {"humorpedia.ru", "www.humorpedia.ru", "dev.humorpedia.ru"}


def visible(item):
    return (item.get("status") != "archived" and item.get("visible") is not False
            and item.get("enabled") is not False and item.get("hidden") is not True)


def season_page(show):
    # These are the actual season slug conventions, including money-mic-2-y-sezon.
    slug = show.get("slug") or (show.get("full_path") or "").rsplit("/", 1)[-1]
    return bool(re.search(r"(?:^|[-_])(?:(?:season|sezon)[-_]?\d+|"
                          r"\d+[-_](?:y[-_])?(?:season|sezon))(?:$|[-_])", slug, re.I)
                or re.match(r"^Сезон\s+\d+\b", show.get("title") or "", re.I))


def service_page(show):
    if not show.get("parent_id"):
        return False
    return bool(re.fullmatch(r"rounds|raundy|texts?|text\d+|teksty|teams|komandy|league",
                             show.get("slug") or "", re.I)
                or re.match(r"^(?:Раунды?|Тексты|Команды|Сцены?)(?:\s|$)",
                            show.get("title") or show.get("name") or "", re.I))


async def public_shows(db):
    """Only small hierarchy metadata is read across shows, never all page modules."""
    rows = await db.shows.find(AVAILABLE, META_FIELDS).to_list(None)
    by_id = {row["_id"]: row for row in rows if visible(row)}

    def reachable(row):
        seen = set()
        while row.get("parent_id"):
            parent_id = row["parent_id"]
            if parent_id in seen or parent_id not in by_id:
                return False
            seen.add(parent_id)
            row = by_id[parent_id]
        return True

    return {key: row for key, row in by_id.items() if reachable(row)}


def show_scope(shows, value):
    needle = str(value).strip().casefold().strip("/")
    selected = {key for key, row in shows.items() if needle in {
        str(row.get(field) or "").strip("/").casefold() for field in ("_id", "id", "full_path")
    }}
    if not selected:
        selected = {key for key, row in shows.items() if needle in {
            str(label).casefold() for label in (
                row.get("slug"), row.get("title"), row.get("name"), *(row.get("aliases") or []),
            ) if label
        }}
    scope = set(selected)
    for key, row in shows.items():
        while row["_id"] not in selected and (season_page(row) or service_page(row)):
            row = shows.get(row.get("parent_id"))
            if not row:
                break
        if row and row["_id"] in selected:
            scope.add(key)
    return scope


def link_target(url):
    try:
        parts = urlsplit(str(url or "").strip())
        if parts.scheme not in ("", "http", "https") or (parts.netloc and parts.hostname not in SITE_HOSTS):
            return None
        path = "/" + unquote(parts.path).strip("/").removesuffix(".html")
    except ValueError:
        return None
    if re.fullmatch(r"/people/[\w-]+", path):
        return "slug", path.rsplit("/", 1)[-1]
    if re.fullmatch(r"/kvn/teams/[\w-]+", path) or re.fullmatch(r"/shows/.+/teams/[\w-]+", path):
        return "team", path
    return None


def node_visible(node):
    while node and isinstance(node, Node):
        attrs = node.attrs
        if ("hidden" in attrs or attrs.get("aria-hidden") == "true"
                or re.search(r"(?:display\s*:\s*none|visibility\s*:\s*hidden)", attrs.get("style") or "", re.I)):
            return False
        node = node.parent
    return True


def cast_links(node, *, roster=False):
    """Keep a roster's names, not links in the biographical tail after a dash."""
    value = text(node)
    sentence = bool(CAST_SENTENCE.search(value))
    anchors = list(node.find("a"))
    first_name = text(anchors[0]) if anchors else ""
    first_end = value.find(first_name) + len(first_name) if first_name else 0
    # A role's separator precedes the first name; a biography's separator follows it.
    boundary = re.search(r"\s+[–—]\s+|[.!?]\s+", value[first_end:])
    if boundary:
        value = value[:first_end + boundary.start()]
    last_end = 0
    for anchor in anchors:
        label = text(anchor)
        start = value.find(label, last_end) if label else -1
        if start < 0 or not node_visible(anchor):
            continue
        between = value[last_end:start].strip(" ,;:/()«»\"&")
        if not sentence and between and between not in {"и", "а также"}:
            break
        target = link_target(anchor.attrs.get("href"))
        if target and (roster or sentence):
            yield target
        last_end = start + len(label)


def page_cast(page):
    """Exact person/team links in participant cards and explicitly labelled rosters."""
    for person_id in page.get("participant_ids") or []:
        yield "id", person_id
    for team_id in page.get("team_ids") or []:
        yield "team_id", team_id
    for module in page.get("modules") or []:
        if not visible(module):
            continue
        data = module.get("data") or {}
        if module.get("type") in {"participants", "team_members"}:
            for item in data.get("items") or data.get("members") or []:
                if not isinstance(item, dict) or not visible(item):
                    continue
                if item.get("person_id"):
                    yield "id", item["person_id"]
                elif item.get("person_slug"):
                    yield "slug", item["person_slug"]
                elif item.get("person_url"):
                    target = link_target(item["person_url"])
                    if target:
                        yield target
        for heading, tree in module_parts(module):
            for table in tree.find("table"):
                if not node_visible(table):
                    continue
                grid = table_grid(table)
                if not grid:
                    continue
                columns = [index for index, cell in enumerate(grid[0]) if CAST_COLUMN.fullmatch(text(cell))]
                for cells in grid[1:]:
                    for index in columns:
                        if index < len(cells):
                            yield from cast_links(cells[index], roster=True)
            roster = bool(CAST_HEADING.search(text(heading)) and not OTHER_HEADING.search(text(heading)))
            for node in tree.find("li", "p", "div"):
                parent = node.parent
                nested = False
                while parent and parent is not tree:
                    if parent.tag in {"table", "li", "p"}:
                        nested = True
                        break
                    parent = parent.parent
                if nested or not node_visible(node) or (node.tag == "div" and any(node.find("li", "p", "div"))):
                    continue
                yield from cast_links(node, roster=roster)


def source_visible(row, page):
    if not page or page.get("status") != "published" or not visible(page) or not visible(row):
        return False
    ref = row.get("source_module_id") or row.get("source_ref")
    title = row.get("source_title")
    modules = page.get("modules") or []
    matches = [m for m in modules if (ref and m.get("id") == ref) or (
        not ref and title and title in {m.get("title"), (m.get("data") or {}).get("title")}
    )]
    return any(visible(m) for m in matches) if matches else not ref


async def show_people_condition(db, value):
    shows = await public_shows(db)
    scope = show_scope(shows, value)
    if not scope:
        return {"_id": {"$in": []}}
    pages = {p["_id"]: p for p in await db.shows.find(
        {"_id": {"$in": list(scope)}, **AVAILABLE},
        {"modules": 1, "participant_ids": 1, "team_ids": 1, "status": 1},
    ).to_list(None)}
    scope &= pages.keys()
    if not scope:
        return {"_id": {"$in": []}}
    tokens = {token for page in pages.values() for token in page_cast(page)}
    rows = await db.show_appearances.find({"show_id": {"$in": list(scope)}}).to_list(None)
    team_ids = {value for kind, value in tokens if kind == "team_id"}
    team_paths = {value for kind, value in tokens if kind == "team"}
    referenced = {r["team_id"] for r in rows if r.get("team_id")}
    teams = await db.teams.find({"$or": [
        {"show_id": {"$in": list(scope)}}, {"_id": {"$in": list(team_ids | referenced)}},
        {"full_path": {"$in": [p.removeprefix("/shows/") for p in team_paths if p.startswith("/shows/")]}},
        {"slug": {"$in": [p.rsplit("/", 1)[-1] for p in team_paths if p.startswith("/kvn/")]}, "show_id": None},
    ], **AVAILABLE}).to_list(None)
    teams = {t["_id"]: t for t in teams if visible(t)}
    memberships = await db.memberships.find({"team_id": {"$in": list(teams)}}).to_list(None)
    by_team = {key: [] for key in teams}
    for member in memberships:
        by_team[member["team_id"]].append(member)
    for team_id, team in teams.items():
        path = "/shows/" + team.get("full_path", "") if team.get("show_id") else "/kvn/teams/" + team.get("slug", "")
        if team.get("show_id") not in scope and team_id not in team_ids and path not in team_paths:
            continue
        for person_id in team.get("member_ids") or []:
            tokens.add(("id", person_id))
        if not by_team[team_id]:
            tokens.update(page_cast(team))
        for member in by_team[team_id]:
            if (not member.get("person_id") or member.get("excluded") or member.get("person_link_disabled")
                    or member.get("link_review_status") == "rejected" or not source_visible(member, team)):
                continue
            roles = member.get("roles") or []
            if roles and all(re.search(r"автор|администратор|директор|продюсер", role, re.I) for role in roles):
                continue
            tokens.add(("id", member["person_id"]))
    confirmed, excluded, excluded_slugs = set(), set(), set()
    for row in rows:
        person_id = row.get("manual_person_id", row.get("person_id"))
        if row.get("excluded") or ("manual_person_id" in row and person_id is None):
            if person_id or row.get("person_id"):
                excluded.add(person_id or row["person_id"])
            if row.get("person_slug"):
                excluded_slugs.add(row["person_slug"])
            continue
        if "manual_person_id" in row and row.get("person_slug"):
            excluded_slugs.add(row["person_slug"])
        if (person_id and source_visible(row, pages.get(row.get("source_page_id")))
                and (not row.get("team_id") or row["team_id"] in teams)):
            confirmed.add(person_id)
    ids = {value for kind, value in tokens if kind == "id"}
    slugs = {value for kind, value in tokens if kind == "slug"}
    people = await db.people.find({"$or": [
        {"_id": {"$in": list(ids | confirmed)}}, {"slug": {"$in": list(slugs)}},
        {"show_ids": {"$in": list(scope)}},
    ], **AVAILABLE}, {"slug": 1, "status": 1, "visible": 1, "enabled": 1, "hidden": 1}).to_list(None)
    result = {p["_id"] for p in people if visible(p) and (
        p["_id"] in confirmed or (p["_id"] not in excluded and p.get("slug") not in excluded_slugs)
    )}
    return {"_id": {"$in": sorted(result)}}
