"""Roster tags with independent, per-membership editorial identity decisions."""
from __future__ import annotations

from collections import defaultdict
import hashlib
import json
import re

from services.memberships import LINK_CONFIRMED, PersonLookup, membership_review_status, name_key

PERSON_TAG_FIELDS = {field: 1 for field in (
    "_id", "slug", "full_name", "title", "aliases", "old_urls", "primary_tag", "status",
)}
TEAM_TAG_FIELDS = {field: 1 for field in (
    "_id", "slug", "name", "title", "tags", "primary_tag", "membership_tags", "membership_tag_history",
    "show_id", "full_path", "team_type", "logo", "status",
)}
MEMBERSHIP_TAG_FIELDS = {field: 1 for field in (
    "_id", "team_id", "person_name", "name_key", "person_id", "candidate_person_id", "person_slug",
    "person_link_disabled", "matched_by", "link_review_status", "tag_name", "tag_disabled", "tag_reviewed_by",
    "tag_reviewed_at", "updated_at", "roles", "from_year", "to_year", "status", "note", "roster_section",
    "source", "source_ref", "order",
)}
TAG_DECISION_FIELDS = ("tag_name", "tag_disabled", "tag_reviewed_by", "tag_reviewed_at")
_REVIEW_FIELDS = ("_id", *TAG_DECISION_FIELDS, "team_id", "person_name", "person_id", "candidate_person_id",
                  "person_slug", "person_link_disabled", "matched_by", "link_review_status", "updated_at")


def membership_tag_guard(row):
    return {"_id": row["_id"], **{field: row[field] if field in row else {"$exists": False}
                                    for field in _REVIEW_FIELDS}}


def membership_tag_review_token(row):
    payload = {field: [field in row, row.get(field)] for field in _REVIEW_FIELDS}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def _valid_name(value):
    words = value.split()
    prose = {"состав", "команды", "команда", "выступали", "участвовали", "участники", "авторы", "также",
             "капитан", "редактор", "сезон", "сезоне", "году", "бывшие", "приглашенные", "и", "в", "на"}
    def valid_word(word):
        parts = re.split("[-'’]", word)
        return (len(word) >= 2 and word[0].isupper()
                and all(part and all(char.isalpha() for char in part) for part in parts))
    return (1 <= len(words) <= 4 and all(valid_word(word) for word in words)
            and not any(word.casefold().replace("ё", "е") in prose for word in words))


class MembershipTagContext:
    """One complete snapshot; a newly added namesake affects earlier teams too."""

    def __init__(self, teams, memberships, people, tags=()):
        self.people = {str(person["_id"]): person for person in people}
        self.lookup = PersonLookup(people)
        self.by_name = defaultdict(list)
        self.person_tag_names = defaultdict(set)
        self.person_primary_owners = defaultdict(set)
        self.person_name_keys = defaultdict(set)
        self.team_primary_tags = set()
        self.manual_tags = set()
        self.manual_tag_teams = defaultdict(set)
        tag_spellings = {}
        history = set()
        for person in people:
            for key in self.lookup.keys_by_id.get(str(person["_id"]), set()):
                self.person_name_keys[key].add(str(person["_id"]))
            tag = (person.get("primary_tag") or "").strip()
            if tag:
                self.person_tag_names[name_key(tag)].add(str(person["_id"]))
                self.person_primary_owners[tag.casefold()].add(str(person["_id"]))
        for row in memberships:
            self.by_name[name_key(row.get("person_name") or "")].append(row)
        for team in teams:
            managed = {tag.casefold() for tag in team.get("membership_tags") or [] if isinstance(tag, str)}
            history.update(managed)
            history.update(tag.casefold() for tag in team.get("membership_tag_history") or [] if isinstance(tag, str))
            self.manual_tags.update(tag.casefold() for tag in team.get("tags") or []
                                    if isinstance(tag, str) and tag.casefold() not in managed)
            for tag in team.get("tags") or []:
                if isinstance(tag, str):
                    tag_spellings[tag.casefold()] = tag
                    if tag.casefold() not in managed:
                        self.manual_tag_teams[tag.casefold()].add(team["_id"])
            if team.get("primary_tag"):
                self.team_primary_tags.add(team["primary_tag"].strip().casefold())
                tag_spellings[team["primary_tag"].strip().casefold()] = team["primary_tag"].strip()
        tag_spellings.update({tag["name"].strip().casefold(): tag["name"].strip() for tag in tags if isinstance(tag.get("name"), str)})
        self.occupied = {tag["name"].strip().casefold() for tag in tags if isinstance(tag.get("name"), str)} - history
        self.occupied_tag_options = defaultdict(list)
        for tag in sorted(self.team_primary_tags | self.manual_tags | self.occupied):
            self.occupied_tag_options[name_key(tag)].append(tag_spellings.get(tag, tag))
        self.occupied_name_keys = set(self.occupied_tag_options)

    def confirmed_person(self, row):
        person = self.people.get(str(row.get("person_id") or ""))
        if (person and person.get("status") != "archived" and not row.get("person_link_disabled")
                and membership_review_status(row, self.lookup) == LINK_CONFIRMED):
            return person
        return None

    def review_token(self, row, reason):
        key = name_key(row.get("person_name") or "")
        people_ids = self.person_name_keys.get(key, set()) | self.person_tag_names.get(key, set())
        people_ids = people_ids | {str(value) for value in (row.get("person_id"), row.get("candidate_person_id"))
                                   if value and str(value) in self.people}
        context = {
            "row": membership_tag_review_token(row), "reason": reason,
            "related": sorted(membership_tag_review_token(other) for other in self.by_name.get(key, [])),
            "people": sorted((person_id, self.people[person_id].get("primary_tag"), self.people[person_id].get("status"))
                             for person_id in people_ids),
            "occupied": key in self.occupied_name_keys,
        }
        return hashlib.sha256(json.dumps(context, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()

    def decision(self, row, *, details=True):
        def result(tag=None, source=None, reason=None, occupied_key=None):
            if not details:
                return {"tag_name": tag, "tag_source": source, "reason": reason}
            key = name_key(row.get("person_name") or "")
            matches = self.person_name_keys.get(key, set()) | self.person_tag_names.get(key, set())
            return {"membership": row, "tag": tag, "tag_name": tag, "tag_source": source,
                    "reason": reason, "review_status": "pending" if reason else "resolved",
                    "review_token": self.review_token(row, reason), "matching_people": [
                        {"id": person_id, "title": self.people[person_id].get("full_name") or self.people[person_id].get("title"),
                         "primary_tag": self.people[person_id].get("primary_tag")}
                        for person_id in sorted(matches)
                    ], "occupied_tags": self.occupied_tag_options.get(occupied_key or key, []) if reason == "tag_collision" else []}

        if row.get("tag_disabled"):
            return result(source="disabled")
        explicit = (row.get("tag_name") or "").strip()
        if explicit:
            return result(explicit, "manual")
        person = self.confirmed_person(row)
        if person and (person.get("primary_tag") or "").strip():
            tag = person["primary_tag"].strip()
            # Parenthetical qualifiers are an existing explicit disambiguation.
            # The lossy human-name key must never collapse canonical card tags.
            owners = self.person_primary_owners.get(tag.casefold(), set())
            if len(owners) > 1 or tag.casefold() in self.team_primary_tags:
                return result(reason="tag_collision", occupied_key=name_key(tag))
            return result(tag, "person")
        name = " ".join((row.get("person_name") or "").split())
        if not _valid_name(name):
            return result(reason="invalid_name")
        key = name_key(name)
        if len(self.by_name.get(key, [])) > 1:
            return result(reason="ambiguous_name")
        if key in self.lookup.by_key or self.person_tag_names.get(key):
            return result(reason="person_candidate")
        own_manual = self.manual_tag_teams.get(name.casefold()) == {row.get("team_id")}
        own_manual = own_manual and name.casefold() not in self.team_primary_tags and all(
            option.casefold() == name.casefold() for option in self.occupied_tag_options.get(key, [])
        )
        if key in self.occupied_name_keys and not own_manual:
            return result(reason="tag_collision")
        return result(name, "auto_name")


def team_membership_tag_plan(team, memberships, people, lookup=None, *, context=None):
    """Only tags actually added by this feature may later be automatically removed."""
    context = context or MembershipTagContext([team], memberships, people)
    desired, skipped, auto_names = {}, defaultdict(int), []
    for row in memberships:
        if row.get("team_id") != team["_id"]:
            continue
        decision = context.decision(row, details=False)
        if decision["reason"]:
            skipped[decision["reason"]] += 1
        tag = decision["tag_name"]
        if tag:
            desired.setdefault(tag.casefold(), tag)
            if decision["tag_source"] == "auto_name":
                auto_names.append(tag)
    previous = {tag.casefold() for tag in team.get("membership_tags") or [] if isinstance(tag, str)}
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
    # Remember generated names even while a collision temporarily withdraws them.
    # An unused tag registry entry must not turn a later replay into a false collision.
    history = list(team.get("membership_tag_history") or [])
    history_keys = {tag.casefold() for tag in history}
    generated_keys = previous | {tag.casefold() for tag in added}
    for tag in auto_names:
        if tag.casefold() in generated_keys and tag.casefold() not in history_keys:
            history.append(tag)
            history_keys.add(tag.casefold())
    return {"team_id": team["_id"], "tags": tags, "membership_tags": managed,
            "membership_tag_history": history, "added": added, "removed": removed, "skipped": dict(skipped)}


def plan_membership_tags(teams, memberships, people, tags=(), *, include_review=True, context=None):
    context = context or MembershipTagContext(teams, memberships, people, tags)
    grouped = defaultdict(list)
    for row in memberships:
        grouped[row.get("team_id")].append(row)
    changes, skipped = [], defaultdict(int)
    for team in teams:
        plan = team_membership_tag_plan(team, grouped[team["_id"]], people, context=context)
        for reason, count in plan["skipped"].items():
            skipped[reason] += count
        if any(plan[field] != (team.get(field) or []) for field in ("tags", "membership_tags", "membership_tag_history")):
            changes.append({**plan, "slug": team.get("slug"), "show_id": team.get("show_id")})
    review = [context.decision(row) for row in memberships] if include_review else []
    registry_names = {tag["name"].casefold() for tag in tags if isinstance(tag.get("name"), str)}
    known_teams = {team["_id"] for team in teams}
    registry_missing = {}
    for row in memberships:
        tag = context.decision(row, details=False)["tag_name"]
        if tag and row.get("team_id") in known_teams and tag.casefold() not in registry_names:
            registry_missing.setdefault(tag.casefold(), tag)
    return {"changes": changes, "registry_missing": sorted(registry_missing.values(), key=str.casefold),
            "review": review, "summary": {
        "teams_checked": len(teams), "teams_changed": len(changes),
        "tags_added": sum(len(row["added"]) for row in changes),
        "tags_removed": sum(len(row["removed"]) for row in changes), "skipped": dict(skipped),
        "pending": sum(skipped.values()),
        "registry_tags_missing": len(registry_missing),
    }}


async def membership_tag_snapshot(db, *, full=False):
    projections = {"teams": TEAM_TAG_FIELDS, "memberships": MEMBERSHIP_TAG_FIELDS, "people": PERSON_TAG_FIELDS,
                   "tags": {"name": 1, "slug": 1}}
    snapshot = {name: await getattr(db, name).find({}, None if full else projections[name]).to_list(None)
                for name in ("teams", "memberships", "people")}
    collection = getattr(db, "tags", None)
    snapshot["tags"] = await collection.find({}, None if full else projections["tags"]).to_list(None) if collection is not None else []
    return snapshot


async def sync_membership_tags(db, team_ids=None, *, changed_rows=(), person_id=None, applied=None, registry_applied=None):
    meaningful_rows = any(row.get("team_id") and row.get("person_name") for row in changed_rows)
    if team_ids is not None and not any(team_ids) and not person_id and not meaningful_rows:
        return []
    # Global collision context is required even for one edited team. Read each
    # collection once, rather than rescanning the roster once per team/backfill.
    snapshot = await membership_tag_snapshot(db)
    context = MembershipTagContext(**snapshot)
    report = plan_membership_tags(**snapshot, include_review=False, context=context)
    teams = {team["_id"]: team for team in snapshot["teams"]}
    grouped = defaultdict(list)
    for row in snapshot["memberships"]:
        grouped[row.get("team_id")].append(row)
    affected = None
    if team_ids is not None or person_id:
        affected = {team_id for team_id in team_ids or [] if team_id}
        keys = {name_key(row.get("person_name") or "") for row in changed_rows}
        for team_id in list(affected):
            keys.update(name_key(row.get("person_name") or "") for row in grouped[team_id])
            # Also recover old names after deletion of the last source row.
            keys.update(name_key(tag) for tag in (teams.get(team_id) or {}).get("membership_tags") or [])
            if (teams.get(team_id) or {}).get("primary_tag"):
                keys.add(name_key(teams[team_id]["primary_tag"]))
        if person_id:
            keys.update(context.lookup.keys_by_id.get(str(person_id), set()))
            person = context.people.get(str(person_id)) or {}
            if person.get("primary_tag"):
                keys.add(name_key(person["primary_tag"]))
            for row in snapshot["memberships"]:
                if person_id in (row.get("person_id"), row.get("candidate_person_id")):
                    keys.add(name_key(row.get("person_name") or ""))
                    affected.add(row.get("team_id"))
        affected.update(row.get("team_id") for row in snapshot["memberships"]
                        if name_key(row.get("person_name") or "") in keys)
    changed = applied if applied is not None else []
    try:
        for plan in report["changes"]:
            if affected is not None and plan["team_id"] not in affected:
                continue
            team = teams[plan["team_id"]]
            for _attempt in range(3):
                guard = {"_id": team["_id"], **{field: team[field] if field in team else {"$exists": False}
                                               for field in ("tags", "membership_tags", "membership_tag_history")}}
                result = await db.teams.update_one(guard, {"$set": {
                    field: plan[field] for field in ("tags", "membership_tags", "membership_tag_history")
                }})
                if result.matched_count:
                    # Retain completed writes even when a later write/registry
                    # update fails, so the final backfill report remains useful.
                    changed.append(plan)
                    break
                team = await db.teams.find_one({"_id": team["_id"]})
                if not team:
                    break
                plan = team_membership_tag_plan(team, grouped[team["_id"]], snapshot["people"], context=context)
            else:
                raise RuntimeError(f"Теги команды {plan['team_id']} изменяются одновременно; повторите сохранение состава")
        # Repair the registry even when team tags already match the plan (e.g.
        # an earlier team write succeeded immediately before registry failure).
        registry_names = {tag["name"].casefold() for tag in snapshot["tags"] if isinstance(tag.get("name"), str)}
        missing = {}
        for row in snapshot["memberships"]:
            if row.get("team_id") not in teams or (affected is not None and row.get("team_id") not in affected):
                continue
            tag = context.decision(row, details=False)["tag_name"]
            if tag and tag.casefold() not in registry_names:
                missing.setdefault(tag.casefold(), tag)
        from services.tags import tag_service
        for tag in sorted(missing.values(), key=str.casefold):
            await tag_service.sync_tags([tag], db=db)
            if registry_applied is not None:
                registry_applied.append(tag)
    finally:
        if changed:
            from services.cache import cache_service
            cache_service.invalidate_team()
            cache_service.invalidate_team_lists()
    return changed


async def sync_person_membership_tags(db, person_id):
    # A card can also introduce ambiguity for an as-yet-unlinked roster name.
    return await sync_membership_tags(db, [], person_id=person_id)
