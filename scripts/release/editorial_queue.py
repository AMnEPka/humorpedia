"""Apply explicit editorial deltas; this module never opens a database or copies files.

Example JSON (replace UUIDs/hashes and deliver media before calling run):
{
  "schema": 1, "id": "2f224b48-d704-47cf-aad3-146a3086fa44",
  "target_db": "humorpedia", "media": [],
  "changes": [{"op": "update", "collection": "news",
    "id": {"type": "string", "value": "2700d72a-222d-4139-a6bf-b9ec812e7921"},
    "slug": "example-news",
    "before": {"excerpt": {"exists": true, "value": "Before"}},
    "after": {"excerpt": {"exists": true, "value": "After"}}}]
}

Missing fields use {"exists": false}, distinctly from an existing null value.
Optional text leaves modules.0.data.content require module_ids={"0": "UUID"}
to pin the visible module's identity as well as its old text and page version.
For insert, only news is supported: before=null, after is a plain document with
title, status="published", published_at (timezone-aware ISO), and content or
visible text modules. slug/id are immutable selectors outside that document.
An optional media entry is {"href": "/uploads/editorial/<sha256>.jpg",
"sha256": "<64 lowercase hex>", "size": 123}. JPEG/PNG/WebP only. The trusted
delivery service puts the file under EDITORIAL_QUEUE_MEDIA_ROOT (default
/app/uploads/editorial); the queue only checks files, never writes/deletes them.

DB_NAME (or explicit EDITORIAL_QUEUE_TARGET_DB), db.name and target_db must agree.
plan and verify never write, including when verify has no release journal yet.
apply requires a server-side backup/serialised service supplied by the caller.
An interrupted applying claim must be inspected by an operator, never expired
automatically. A caught failure can be retried with the identical package.

Revoke an update by submitting a NEW UUID package with before/after swapped.
It conflicts if an editor has since changed those fields. Never replay a full
document backup over newer edits. New news is archived through the normal admin
workflow; this queue deliberately cannot delete or change publication status.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit
from uuid import UUID, uuid4


JOURNAL = "editorial_release_journal"
COMMON = {"title", "description", "intro_text", "facts", "facts_order", "seo", "modules"}
FIELDS = {
    "people": COMMON | {"full_name", "bio", "photo"},
    "teams": COMMON | {"name", "logo"},
    "shows": COMMON | {"name", "poster"},
    "kvn": COMMON,
    "articles": {"title", "excerpt", "content", "cover_image", "modules", "seo"},
    "news": {"title", "excerpt", "content", "cover_image", "sources", "modules", "seo"},
}
MODULE_FIELDS = {
    "text_block": {"title", "content"}, "text": {"title", "content"},
    "html": {"title", "content", "html"}, "facts_table": {"title", "facts", "facts_order"},
    "image": {"url", "image", "alt", "caption", "thumbnail"},
    "gallery": {"title", "images", "columns"}, "quote": {"text", "author", "source"},
    "table": {"title", "headers", "rows", "sortable"},
}
IDENTITY = re.compile(r"[a-z0-9][a-z0-9_-]*\Z")
MEDIA = re.compile(r"/uploads/editorial/([a-f0-9]{64})\.(jpg|jpeg|png|webp)\Z")
LEAF = re.compile(r"modules\.(0|[1-9][0-9]*)\.data\.(content|html|title)\Z")
ABSENT = {"exists": False}


class QueueError(ValueError):
    """Invalid/unsafe input or a conflict; messages contain no field values."""


def require(condition, message):
    if not condition:
        raise QueueError(message)


def exact_keys(value, allowed, required=()):
    require(isinstance(value, dict) and set(required) <= value.keys() <= set(allowed), "Invalid object fields")


def uuid(value):
    require(isinstance(value, str), "Expected UUID")
    try:
        require(str(UUID(value)) == value, "Expected canonical UUID")
    except (ValueError, AttributeError) as exc:
        raise QueueError("Expected canonical UUID") from exc


def native_id(identity):
    exact_keys(identity, {"type", "value"}, {"type", "value"})
    value = identity["value"]
    if identity["type"] == "string":
        uuid(value)
        return value
    require(identity["type"] == "objectid" and isinstance(value, str)
            and re.fullmatch(r"[a-f0-9]{24}", value), "Invalid document ID")
    from bson import ObjectId
    return ObjectId(value)


def state(document, path):
    value = document
    for part in path.split("."):
        if isinstance(value, list) and part.isdigit() and int(part) < len(value):
            value = value[int(part)]
        elif isinstance(value, dict) and part in value:
            value = value[part]
        else:
            return deepcopy(ABSENT)
    return {"exists": True, "value": deepcopy(value)}


def same(left, right):
    # Python's True == 1 must not approve a changed value.
    return json.dumps(left, sort_keys=True, ensure_ascii=False, allow_nan=False) == json.dumps(
        right, sort_keys=True, ensure_ascii=False, allow_nan=False)


def equal_query(value):
    if not value["exists"]:
        return {"$exists": False}
    return {"$eq": value["value"], "$exists": True}


def safe_url(value, *, absolute=False):
    require(isinstance(value, str) and value and not any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value), "Invalid URL")
    decoded = unquote(unquote(value))
    require("\\" not in decoded and not any(ord(c) < 32 or ord(c) == 127 for c in decoded), "Invalid URL")
    if not absolute and (value.startswith("#") or value.startswith("/") and not decoded.startswith("//")):
        require(not value.startswith("/") or not any(p == ".." for p in decoded.split("/")), "Invalid local URL")
        return
    parts = urlsplit(value)
    require(bool(re.match(r"https?://[^/?#]", value, re.I)) and parts.scheme.lower() in {"http", "https"}
            and bool(parts.hostname) and parts.username is None and parts.password is None, "Expected absolute HTTP(S) URL")
    try:
        parts.port
    except ValueError as exc:
        raise QueueError("Invalid URL port") from exc


class Markup(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.media = set()

    def handle_starttag(self, tag, attrs):
        require(tag not in {"script", "iframe", "object", "embed", "base", "link", "meta", "style", "form", "input", "button", "select", "textarea", "svg", "math"}, "Unsafe editorial markup")
        for key, value in attrs:
            require(not key.lower().startswith("on") and key not in {"srcdoc", "style", "srcset"}, "Unsafe editorial attribute")
            if key in {"href", "src", "poster"}:
                safe_url(value)
                if key != "href":
                    self.media.add(value)

    handle_startendtag = handle_starttag


def markup(value):
    require(isinstance(value, str), "Expected editorial text")
    parser = Markup()
    parser.feed(value)
    parser.close()
    return parser.media


def public_json(value):
    if isinstance(value, dict):
        require(all(isinstance(k, str) and k and "\0" not in k and not k.startswith("$") for k in value), "Invalid editorial keys")
        for item in value.values():
            public_json(item)
    elif isinstance(value, list):
        for item in value:
            public_json(item)
    else:
        require(value is None or type(value) in (str, bool, int, float), "Expected JSON values")


def validate_value(field, value):
    """Return referenced media; reject hidden/service modules and private keys."""
    public_json(value)
    media = set()
    if LEAF.fullmatch(field) or field in {"description", "intro_text", "excerpt", "content"}:
        if value is not None:
            media |= markup(value)
    elif field in {"title", "name", "full_name"}:
        require(isinstance(value, str) and bool(value.strip()), "Expected nonempty title")
    elif field in {"photo", "logo", "poster", "cover_image"}:
        if value is not None:
            exact_keys(value, {"url", "alt", "caption", "thumbnail"}, {"url"})
            for key in ("url", "thumbnail"):
                if value.get(key):
                    safe_url(value[key])
                    media.add(value[key])
            require(all(v is None or isinstance(v, str) for v in value.values()), "Invalid media metadata")
    elif field == "sources":
        require(isinstance(value, list), "Expected news sources")
        for item in value:
            exact_keys(item, {"title", "url"}, {"title", "url"})
            require(isinstance(item["title"], str) and bool(item["title"].strip()), "Expected source title")
            safe_url(item["url"], absolute=True)
    elif field == "facts":
        require(isinstance(value, dict) and all(isinstance(v, str) for v in value.values()), "Expected public facts")
        for text in value.values():
            media |= markup(text)
    elif field == "facts_order":
        require(isinstance(value, list) and all(isinstance(v, str) for v in value), "Expected facts order")
    elif field == "seo":
        exact_keys(value, {"meta_title", "meta_description", "keywords", "og_image"})
        for key, item in value.items():
            if key == "keywords":
                require(isinstance(item, list) and all(isinstance(x, str) for x in item), "Invalid SEO keywords")
            else:
                require(item is None or isinstance(item, str), "Invalid SEO value")
        if value.get("og_image"):
            safe_url(value["og_image"])
            media.add(value["og_image"])
    elif field == "bio":
        exact_keys(value, {"birth_date", "death_date", "birth_place", "current_city", "occupation", "achievements"})
        for key, item in value.items():
            require((isinstance(item, list) and all(isinstance(x, str) for x in item)) if key in {"occupation", "achievements"}
                    else item is None or isinstance(item, str), "Invalid public biography")
    elif field == "modules":
        require(isinstance(value, list), "Expected modules")
        ids = set()
        for module in value:
            exact_keys(module, {"id", "type", "order", "title", "visible", "enabled", "data"}, {"id", "type", "data"})
            uuid(module["id"])
            require(module["id"] not in ids, "Duplicate module ID")
            ids.add(module["id"])
            require(module.get("visible", True) is True and module.get("enabled", True) is True, "Hidden modules require manual migration")
            require(type(module.get("order", 0)) is int and (module.get("title") is None or isinstance(module["title"], str)), "Invalid module metadata")
            require(module["type"] in MODULE_FIELDS, "Module requires manual migration")
            exact_keys(module["data"], MODULE_FIELDS[module["type"]])
            media |= nested_media(module["data"])
    return media


def nested_media(value, key=""):
    result = set()
    if isinstance(value, dict):
        for name, item in value.items():
            result |= nested_media(item, name)
    elif isinstance(value, list):
        for item in value:
            result |= nested_media(item, key)
    elif isinstance(value, str):
        if key in {"url", "image", "photo", "thumbnail", "poster"}:
            safe_url(value)
            result.add(value)
        elif key in {"href", "link", "source"} and value:
            safe_url(value)
        else:
            result |= markup(value)
    return result


def validate_states(values, collection):
    require(isinstance(values, dict) and bool(values), "Expected changed fields")
    fields = list(values)
    for field, entry in values.items():
        require(field in FIELDS[collection] or bool(LEAF.fullmatch(field)), "Field requires manual migration")
        require(not any(other != field and (field.startswith(other + ".") or other.startswith(field + ".")) for other in fields), "Overlapping fields")
        exact_keys(entry, {"exists", "value"}, {"exists"})
        require(type(entry["exists"]) is bool and ("value" in entry) == entry["exists"], "Invalid field state")
        if entry["exists"]:
            validate_value(field, entry["value"])
        else:
            require(field not in {"title", "name", "full_name"}, "Cannot remove required title")


def iso_date(value):
    require(isinstance(value, str), "Expected ISO date")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        require(parsed.tzinfo is not None, "Expected timezone-aware date")
        return parsed
    except ValueError as exc:
        raise QueueError("Expected timezone-aware ISO date") from exc


def validate(package, db):
    exact_keys(package, {"schema", "id", "target_db", "changes", "media"}, {"schema", "id", "target_db", "changes", "media"})
    require(type(package["schema"]) is int and package["schema"] == 1, "Unsupported schema")
    uuid(package["id"])
    expected = os.environ.get("EDITORIAL_QUEUE_TARGET_DB") or os.environ.get("DB_NAME")
    require(bool(expected) and expected not in {"admin", "local", "config"} and db.name == expected == package["target_db"], "Wrong database")
    require(isinstance(package["changes"], list) and bool(package["changes"]), "Expected changes")
    public_json(package)
    json.dumps(package, allow_nan=False)
    seen = set()
    inserted_slugs = set()
    for change in package["changes"]:
        exact_keys(change, {"op", "collection", "id", "slug", "path", "module_ids", "before", "after"}, {"op", "collection", "id", "slug", "before", "after"})
        require(change["collection"] in FIELDS and change["op"] in {"update", "insert"}, "Operation requires manual migration")
        native_id(change["id"])
        require(isinstance(change["slug"], str) and bool(IDENTITY.fullmatch(change["slug"])), "Invalid slug")
        if "path" in change:
            require(isinstance(change["path"], str) and all(IDENTITY.fullmatch(x) for x in change["path"].split("/")), "Invalid full path")
        identity = (change["collection"], change["id"]["type"], change["id"]["value"])
        require(identity not in seen, "Duplicate target")
        seen.add(identity)
        if change["op"] == "update":
            validate_states(change["before"], change["collection"])
            validate_states(change["after"], change["collection"])
            require(change["before"].keys() == change["after"].keys() and not same(change["before"], change["after"]), "Expected explicit before/after delta")
            indices = {LEAF.fullmatch(k)[1] for k in change["before"] if LEAF.fullmatch(k)}
            require(isinstance(change.get("module_ids", {}), dict) and set(change.get("module_ids", {})) == indices, "Text leaves require exact module_ids")
            for identity in change.get("module_ids", {}).values():
                uuid(identity)
        else:
            require(change["collection"] == "news" and change["id"]["type"] == "string" and change["before"] is None
                    and "module_ids" not in change, "Only new news can be inserted")
            require(change["slug"] not in inserted_slugs, "Duplicate inserted news slug")
            inserted_slugs.add(change["slug"])
            doc = change["after"]
            exact_keys(doc, FIELDS["news"] | {"status", "content_type", "published_at", "created_at"}, {"title", "status", "published_at"})
            require(doc["status"] == "published" and doc.get("content_type", "news") == "news", "Only published news can be inserted")
            iso_date(doc["published_at"])
            if "created_at" in doc:
                iso_date(doc["created_at"])
            require(bool(doc.get("content")) or bool(doc.get("modules")), "Expected news text")
            for key, value in doc.items():
                if key in FIELDS["news"]:
                    validate_value(key, value)
    return sha256(json.dumps(package, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def verify_media(package):
    require(isinstance(package["media"], list), "Expected media manifest")
    root = Path(os.environ.get("EDITORIAL_QUEUE_MEDIA_ROOT", "/app/uploads/editorial"))
    known = set()
    for asset in package["media"]:
        exact_keys(asset, {"href", "sha256", "size"}, {"href", "sha256", "size"})
        match = MEDIA.fullmatch(asset["href"]) if isinstance(asset["href"], str) else None
        require(match is not None and match[1] == asset["sha256"], "Invalid content-addressed media")
        require(type(asset["size"]) is int and asset["size"] > 0 and asset["href"] not in known, "Invalid media manifest")
        require(root.is_dir() and not root.is_symlink(), "Missing media directory")
        path = root / asset["href"].rsplit("/", 1)[-1]
        require(path.is_file() and not path.is_symlink() and path.resolve().parent == root.resolve(), "Unsafe or missing media file")
        require(path.stat().st_size == asset["size"], "Media size mismatch")
        digest = sha256()
        with path.open("rb") as stream:
            prefix = stream.read(16)
            digest.update(prefix)
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        valid = (prefix.startswith(b"\xff\xd8\xff") if match[2] in {"jpg", "jpeg"} else
                 prefix.startswith(b"\x89PNG\r\n\x1a\n") if match[2] == "png" else
                 prefix.startswith(b"RIFF") and prefix[8:12] == b"WEBP")
        require(valid and digest.hexdigest() == asset["sha256"], "Media type or SHA256 mismatch")
        known.add(asset["href"])
    return known


async def public_target(db, collection, doc):
    require(doc.get("status") == "published" and not doc.get("hidden") and not doc.get("excluded"), "Target is not published")
    require("season_data" not in doc and doc.get("page_format") != "season"
            and not doc.get("_write_claim") and not doc.get("_season_write_claim"), "Season requires manual migration")
    visited = set()
    current = doc
    while current.get("parent_id") and collection in {"shows", "kvn"}:
        parent = str(current["parent_id"])
        require(parent not in visited, "Parent cycle")
        visited.add(parent)
        options = [parent]
        if re.fullmatch(r"[a-f0-9]{24}", parent):
            from bson import ObjectId
            options.append(ObjectId(parent))
        hits = await db[collection].find({"$or": [{"_id": {"$in": options}}, {"id": parent}]}).limit(2).to_list(2)
        require(len(hits) == 1, "Missing or ambiguous parent")
        current = hits[0]
        require(current.get("status") == "published" and not current.get("hidden") and not current.get("excluded"), "Parent is not published")
    if collection == "teams" and doc.get("show_id"):
        parent = str(doc["show_id"])
        options = [parent]
        if re.fullmatch(r"[a-f0-9]{24}", parent):
            from bson import ObjectId
            options.append(ObjectId(parent))
        hits = await db.shows.find({"$or": [{"_id": {"$in": options}}, {"id": parent}]}).limit(2).to_list(2)
        require(len(hits) == 1, "Missing or ambiguous show")
        await public_target(db, "shows", hits[0])


def next_version(old):
    now = datetime.now(timezone.utc)
    if isinstance(old, str):
        try:
            old = datetime.fromisoformat(old.replace("Z", "+00:00"))
        except ValueError:
            old = None
    if isinstance(old, datetime):
        old = old.replace(tzinfo=old.tzinfo or timezone.utc)
        now = max(now, old + timedelta(microseconds=1))
    return now.isoformat()


async def preflight(db, package, media, *, verify=False, journal=None):
    entries = []
    for index, change in enumerate(package["changes"]):
        collection = db[change["collection"]]
        doc = await collection.find_one({"_id": native_id(change["id"])})
        if change["op"] == "insert":
            matches = await collection.find({"slug": change["slug"]}).limit(2).to_list(2)
            require(not matches or len(matches) == 1 and doc is not None and matches[0]["_id"] == doc["_id"], "News slug collision")
            indexes = await collection.index_information()
            require(any(item.get("unique") and item.get("key") == [("slug", 1)] and not item.get("partialFilterExpression") for item in indexes.values()), "Unique news slug index required")
            before_media = set()
            after_media = set().union(*(validate_value(k, v) for k, v in change["after"].items() if k in FIELDS["news"]))
            if doc is not None:
                await public_target(db, "news", doc)
                require(doc.get("slug") == change["slug"] and all(same(state(doc, k), {"exists": True, "value": v}) for k, v in change["after"].items()), "Inserted news differs")
            status = "after" if doc is not None else "before"
        else:
            require(doc is not None and doc.get("slug") == change["slug"], "Missing target or changed slug")
            if "path" in change:
                require(doc.get("full_path") == change["path"], "Changed full path")
            await public_target(db, change["collection"], doc)
            for key in change["before"]:
                match = LEAF.fullmatch(key)
                if match:
                    module = state(doc, "modules." + match[1])
                    require(module["exists"] and isinstance(module["value"], dict)
                            and module["value"].get("id") == change["module_ids"][match[1]]
                            and module["value"].get("visible", True) is True and module["value"].get("enabled", True) is True
                            and module["value"].get("type") in {"text_block", "text", "html"}, "Module requires manual migration")
            current = {k: state(doc, k) for k in change["before"]}
            before_media = set().union(*(validate_value(k, v["value"]) for k, v in change["before"].items() if v["exists"]))
            after_media = set().union(*(validate_value(k, v["value"]) for k, v in change["after"].items() if v["exists"]))
            status = "after" if same(current, change["after"]) else "before" if same(current, change["before"]) else "conflict"
            require(status != "conflict", f"Editorial conflict at change {index}")
        require(after_media - before_media <= media, f"Unverified new media at change {index}")
        require(not verify or status == "after", f"Change {index} is not applied")
        entry = {"state": status, "version": state(doc or {}, "updated_at")}
        if journal is not None:
            previous = journal["entries"][index]
            if previous["state"] == "written":
                require(status == "after", f"Previously applied change {index} was edited")
            elif previous.get("write_version") and status == "after":
                require(state(doc, "updated_at") == {"exists": True, "value": previous["write_version"]}, f"Concurrent completion at change {index}")
        entries.append(entry)
    return entries


async def invalidate(db):
    # Same durable signal as services.cache; unlike its convenience method,
    # propagate failures so an incomplete invalidation is retried explicitly.
    await db.cache_meta.update_one({"_id": "version"}, {"$inc": {"v": 1}}, upsert=True)


async def run(db, package, phase):
    """Return ready/applied/verified, or raise; there is no implicit get_db()."""
    require(phase in {"plan", "apply", "verify"}, "Unknown phase")
    digest = validate(package, db)
    media = verify_media(package)
    journals = db[JOURNAL]
    old = await journals.find_one({"_id": package["id"]})
    require(old is None or old.get("digest") == digest, "Package ID was reused with different contents")
    require(phase == "verify" or old is None or old.get("status") != "applying", "Package is already applying; operator inspection required")
    entries = await preflight(db, package, media, verify=phase == "verify" or bool(old and old["status"] == "applied"), journal=old)
    result = {"status": {"plan": "ready", "apply": "applied", "verify": "verified"}[phase],
              "id": package["id"], "digest": digest, "changes": len(entries),
              "pending": sum(e["state"] == "before" for e in entries), "media": len(media)}
    if phase != "apply":
        return result
    if old and old["status"] == "applied":
        return result
    require(old is None or old["status"] in {"error", "conflict"}, "Package is already applying; operator inspection required")
    token = str(uuid4())
    if old is None:
        record = {"_id": package["id"], "digest": digest, "status": "applying", "token": token,
                  "entries": entries, "changes": deepcopy(package["changes"]), "created_at": datetime.now(timezone.utc).isoformat()}
        try:
            await journals.insert_one(record)
        except Exception as exc:
            raise QueueError("Cannot claim package; retry after inspecting its journal") from exc
    else:
        claimed = await journals.update_one({"_id": package["id"], "digest": digest, "status": old["status"], "token": old["token"]}, {"$set": {"status": "applying", "token": token}})
        require(claimed.modified_count == 1, "Package claim conflict")
        entries = old["entries"]
    touched = False
    try:
        for index, (change, entry) in enumerate(zip(package["changes"], entries)):
            if entry["state"] in {"after", "written"}:
                continue
            # Recheck the live document and CAS fields immediately before writing.
            single = {**package, "changes": [change]}
            previous = {"entries": [old["entries"][index]]} if old is not None else None
            current = (await preflight(db, single, media, journal=previous))[0]
            if current["state"] == "after":
                require(entry.get("write_version") == current["version"].get("value"), "Unowned concurrent completion")
            else:
                version = next_version(current["version"].get("value"))
                entry["version"] = current["version"]
                entry["write_version"] = version
                saved = await journals.update_one({"_id": package["id"], "token": token, "status": "applying"}, {"$set": {f"entries.{index}": entry}})
                require(saved.matched_count == 1, "Package claim lost")
                collection = db[change["collection"]]
                identity = native_id(change["id"])
                if change["op"] == "insert":
                    doc = {**deepcopy(change["after"]), "_id": identity, "slug": change["slug"], "content_type": "news", "updated_at": version}
                    doc.setdefault("created_at", version)
                    await collection.insert_one(doc)
                else:
                    condition = {"_id": identity, "slug": change["slug"], "status": "published", "updated_at": equal_query(current["version"]),
                                 "hidden": {"$in": [None, False]}, "excluded": {"$in": [None, False]},
                                 "season_data": {"$exists": False}, "page_format": {"$ne": "season"},
                                 "_write_claim": {"$in": [None, False]}, "_season_write_claim": {"$in": [None, False]}}
                    condition.update({key: equal_query(value) for key, value in change["before"].items()})
                    condition.update({f"modules.{index}.id": {"$eq": identity} for index, identity in change.get("module_ids", {}).items()})
                    patch = {"$set": {"updated_at": version}}
                    for key, value in change["after"].items():
                        patch.setdefault("$set" if value["exists"] else "$unset", {})[key] = deepcopy(value.get("value")) if value["exists"] else ""
                    written = await collection.update_one(condition, patch)
                    require(written.modified_count == 1, f"CAS conflict at change {index}")
                touched = True
            entry["state"] = "written"
            saved = await journals.update_one({"_id": package["id"], "token": token, "status": "applying"}, {"$set": {f"entries.{index}": entry}})
            require(saved.matched_count == 1, "Package claim lost after write")
        await preflight(db, package, media, verify=True)
        await invalidate(db)
        done = await journals.update_one({"_id": package["id"], "token": token, "status": "applying"}, {"$set": {"status": "applied", "completed_at": datetime.now(timezone.utc).isoformat()}})
        require(done.modified_count == 1, "Package completion conflict")
    except Exception:
        try:
            if touched:
                await invalidate(db)
        finally:
            await journals.update_one({"_id": package["id"], "token": token, "status": "applying"}, {"$set": {"status": "error"}})
        raise
    result["pending"] = 0
    return result
