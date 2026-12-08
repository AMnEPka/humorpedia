"""Tags derived from confirmed team memberships, with editorial tags preserved."""
from __future__ import annotations

from collections import defaultdict

from services.memberships import LINK_CONFIRMED, PersonLookup, membership_review_status

PERSON_TAG_FIELDS = {field: 1 for field in (
    "_id", "slug", "full_name", "title", "aliases", "old_urls", "primary_tag", "status",
)}


def team_membership_tag_plan(team, memberships, people, lookup=None):
    """Only tags added by this feature are eligible for later automatic removal."""
    lookup = lookup or PersonLookup(people)
    by_id = {str(person["_id"]): person for person in people}
    desired = {}
    skipped = defaultdict(int)
    for row in memberships:
        if row.get("team_id") != team["_id"]:
            continue
        person = by_id.get(str(row.get("person_id") or ""))
        if row.get("person_link_disabled") or membership_review_status(row, lookup) != LINK_CONFIRMED:
            skipped["unconfirmed"] += 1
            continue
        if not person or person.get("status") == "archived":
            skipped["missing_or_archived_person"] += 1
            continue
        tag = (person.get("primary_tag") or "").strip()
        if not tag:
            skipped["missing_primary_tag"] += 1
            continue
        desired.setdefault(tag.casefold(), tag)

    previous = {tag.casefold() for tag in team.get("membership_tags") or [] if isinstance(tag, str)}
    # A team's own primary tag remains editorial even if data once claimed it.
    primary_key = (team.get("primary_tag") or "").casefold()
    tags, managed, removed = [], [], []
    for tag in team.get("tags") or []:
        key = tag.casefold() if isinstance(tag, str) else ""
        if key in previous and key != primary_key:
            if key not in desired:
                removed.append(tag)
                continue
            managed.append(tag)
        tags.append(tag)
    present = {tag.casefold() for tag in tags if isinstance(tag, str)}
    added = []
    for key, tag in sorted(desired.items()):
        if key not in present:
            tags.append(tag)
            managed.append(tag)
            added.append(tag)
            present.add(key)
    return {"team_id": team["_id"], "tags": tags, "membership_tags": managed,
            "added": added, "removed": removed, "skipped": dict(skipped)}


def plan_membership_tags(teams, memberships, people):
    lookup = PersonLookup(people)
    grouped = defaultdict(list)
    for row in memberships:
        grouped[row.get("team_id")].append(row)
    changes = []
    skipped = defaultdict(int)
    for team in teams:
        plan = team_membership_tag_plan(team, grouped[team["_id"]], people, lookup)
        for reason, count in plan["skipped"].items():
            skipped[reason] += count
        if plan["tags"] != (team.get("tags") or []) or plan["membership_tags"] != (team.get("membership_tags") or []):
            changes.append({**plan, "slug": team.get("slug"), "show_id": team.get("show_id")})
    return {"changes": changes, "summary": {"teams_checked": len(teams), "teams_changed": len(changes),
            "tags_added": sum(len(row["added"]) for row in changes),
            "tags_removed": sum(len(row["removed"]) for row in changes), "skipped": dict(skipped)}}


async def sync_membership_tags(db, team_ids):
    team_ids = sorted({team_id for team_id in team_ids if team_id})
    if not team_ids:
        return []
    people = await db.people.find({}, PERSON_TAG_FIELDS).to_list(None)
    lookup = PersonLookup(people)
    changed = []
    for team_id in team_ids:
        for _attempt in range(3):
            team = await db.teams.find_one({"_id": team_id})
            if not team:
                break
            memberships = await db.memberships.find({"team_id": team_id}).to_list(None)
            plan = team_membership_tag_plan(team, memberships, people, lookup)
            if plan["tags"] == (team.get("tags") or []) and plan["membership_tags"] == (team.get("membership_tags") or []):
                break
            # Do not overwrite a concurrent editorial save of the tag list.
            guard = {"_id": team_id, **{key: team[key] if key in team else {"$exists": False}
                                       for key in ("tags", "membership_tags")}}
            result = await db.teams.update_one(guard, {"$set": {
                "tags": plan["tags"], "membership_tags": plan["membership_tags"],
            }})
            if result.matched_count:
                if plan["added"]:
                    from services.tags import tag_service
                    await tag_service.sync_tags(plan["added"], db=db)
                changed.append(plan)
                break
        else:
            raise RuntimeError(f"Теги команды {team_id} изменяются одновременно; повторите сохранение состава")
    if changed:
        from services.cache import cache_service
        cache_service.invalidate_team()
        cache_service.invalidate_team_lists()
    return changed


async def sync_person_membership_tags(db, person_id):
    rows = await db.memberships.find({"person_id": person_id}, {"team_id": 1}).to_list(None)
    return await sync_membership_tags(db, [row.get("team_id") for row in rows])
