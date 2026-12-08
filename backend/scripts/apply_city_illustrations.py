"""Replay the 56-city illustration change; dry-run unless a mode is selected.

Run from backend in its existing environment (dotenv + utils.database).
Files must already be staged in /app/uploads/city-illustrations/<slug>.webp.
This CLI never copies images. Only --purge unlinks old image bytes.

Manifest: {"cities": [{"slug": "moscow", "title": "Москва",
  "file": "moscow.webp", "sha256": "<64 hex>", "old_file": "moskva.jpg",
  "old_sha256": "<64 hex>"}, ...]}. Use old_file/old_sha256:null
for a city without a photograph; old_referenced:false for the unused Murmansk file.

Common args: --manifest FILE --expected-db NAME --report NEW_FILE
1. Dry-run; optionally --plan-out NEW_FILE (review its exact files/blocked list).
2. --apply --backup NEW_FILE (poster metadata only; no image backup).
3. --verify-http --base-url http://127.0.0.1:8001 --verification NEW_FILE
4. --purge --purge-plan REVIEWED_FILE --verification VERIFIED_FILE

Purge checks all current posters, HTTP bytes and the complete path/SHA list,
then repeats the public-content reference scan before deletion. Every expected
canonical old filename must be covered, including absent files on replay.
Referenced duplicates block completion; they are never rewritten automatically.
Run against a local copy only for this task; deployment is a separate action.
Reports contain IDs, field paths and media URLs, never publication text or auth.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
from datetime import datetime, timezone
import hashlib
import html
import json
import os
from pathlib import Path, PurePosixPath
import re
import sys
from urllib.parse import unquote, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener


class MigrationError(ValueError):
    """A guard failed; safe to display without database-driver details."""


# Explicit public-content projection. Do not iterate arbitrary DB collections:
# users, submissions, votes, comments, sessions and importer credentials are out.
COMMON = ("title", "slug", "poster", "photo", "image", "logo", "cover_image",
          "thumbnail", "content", "description", "bio", "facts", "modules", "seo", "body", "text", "html")
CONTENT_FIELDS = {name: COMMON + extra for name, extra in {
    "people": ("full_name",), "teams": ("name",), "cities": ("name", "updated_at"),
    "shows": (), "articles": ("excerpt",), "news": (), "quizzes": ("questions", "results"),
    "wiki": (), "sections": (), "kvn": ("season_data", "jury_cards"),
    "seasons": ("stages", "games", "season_data", "intro_html", "editor_data", "extra_sections", "metadata"), "tournaments": (),
    "templates": (), "polls": ("options", "question"), "show_episodes": ("questions",),
    "site_settings": ("hero", "blocks", "items", "featured", "slides", "cards", "links"),
    "media": ("url", "path", "filename", "original_name", "status", "variants"),
}.items()}
DEFAULT_ROOTS = {"images": Path("/app/images"), "imported": Path("/app/media/imported"),
                 "uploads": Path("/app/uploads")}
URL_PREFIXES = {"images": "/images", "imported": "/media/imported", "uploads": "/uploads"}
HEX = re.compile(r"[0-9a-f]{64}\Z")
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
URL_TOKEN = re.compile(r"(?:https?://[^\s<>\"'()\[\]{}]+|/?(?:media|images|uploads|assets)/[^\s<>\"'()\[\]{}]+)")


def require(condition, message):
    if not condition:
        raise MigrationError(message)


def canonical_hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    separators=(",", ":")).encode()).hexdigest()


def file_hash(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path, value, *, exclusive=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    # No BSON or source documents are serialized; all fields are metadata.
    with path.open("x" if exclusive else "w", encoding="utf-8") as output:
        json.dump(value, output, ensure_ascii=False, indent=2)
        output.write("\n")


def safe_file(root, relative):
    rel = PurePosixPath(relative)
    require(bool(relative) and "\\" not in relative and not rel.is_absolute()
            and ".." not in rel.parts and str(rel) == relative, "Небезопасный относительный путь")
    root = Path(root).absolute()
    require(root.is_dir() and not root.is_symlink(), "Нет безопасного корня медиа")
    target = root.joinpath(*rel.parts)
    current = root
    for component in rel.parts:
        current = current / component
        require(not current.is_symlink(), "Символическая ссылка в пути медиа запрещена")
    require(target.resolve().is_relative_to(root.resolve()), "Путь вышел из корня медиа")
    return target


def validate_manifest(manifest, expected_count=56):
    rows = manifest.get("cities") if isinstance(manifest, dict) else None
    require(isinstance(rows, list) and len(rows) == expected_count, f"Ожидалось городов: {expected_count}")
    slugs = set()
    old_hashes = {}
    for row in rows:
        require(isinstance(row, dict), "Запись города должна быть объектом")
        slug = row.get("slug", "")
        require(isinstance(slug, str) and SLUG.fullmatch(slug) and slug not in slugs, "Некорректный/повторный slug")
        slugs.add(slug)
        require(isinstance(row.get("title"), str) and row["title"].strip(), f"Нет названия: {slug}")
        require(row.get("file") == f"{slug}.webp", f"Неожиданное имя WebP: {slug}")
        require(isinstance(row.get("sha256"), str) and HEX.fullmatch(row["sha256"]), f"Нет SHA256 WebP: {slug}")
        require("old_file" in row, f"Требуется old_file, в том числе null: {slug}")
        old = row["old_file"]
        if old is None:
            require(row.get("old_sha256") is None and not row.get("old_referenced"), f"Нет старого файла: {slug}")
        else:
            require(isinstance(old, str) and bool(old) and old not in (".", "..")
                    and "/" not in old and "\\" not in old and ":" not in old, f"Небезопасный old_file: {slug}")
            sha = row.get("old_sha256")
            require(isinstance(sha, str) and HEX.fullmatch(sha), f"Нет old_sha256: {slug}")
            require(old not in old_hashes or old_hashes[old] == sha, "Разные SHA одного old_file")
            old_hashes[old] = sha
        require(type(row.get("old_referenced", True)) is bool, "old_referenced должен быть boolean")
    return rows


def new_url(row):
    return f"/uploads/city-illustrations/{row['file']}"


def path_url(value):
    if not isinstance(value, str) or not value.strip():
        return None
    value = html.unescape(value).replace("\\/", "/")
    for _ in range(2):
        value = unquote(value)
    return "/" + urlsplit(value).path.lstrip("/")


def poster_url(poster):
    return path_url(poster.get("url") or poster.get("thumbnail")) if isinstance(poster, dict) else path_url(poster)


def is_empty_poster(poster):
    url = poster_url(poster)
    return not url or bool(re.fullmatch(r"/media/imported/images/pattern/[1-4]\.jpg", url))


def aliases(root, relative):
    result = {f"{URL_PREFIXES[root]}/{relative}"}
    if root == "imported":
        if relative.startswith("images/"):
            result.add("/" + relative)
        # Legacy references are blockers even if their old alias is no longer served.
        for prefix in ("assets/", "images/assets/"):
            if relative.startswith(prefix):
                result.add("/assets/" + relative[len(prefix):])
    return sorted(result)


def inventory_old_files(rows, roots):
    expected = {row["old_sha256"] for row in rows if row["old_file"]}
    files = []
    for name, root in roots.items():
        require(root.is_dir() and not root.is_symlink(), f"Нет корня медиа: {name}")
        for directory, directories, names in os.walk(root, followlinks=False):
            for dirname in directories:
                require(not (Path(directory) / dirname).is_symlink(), f"Symlink в корне: {name}")
            for filename in names:
                relative = (Path(directory) / filename).relative_to(root).as_posix()
                path = safe_file(root, relative)
                require(path.is_file(), f"Ожидался обычный файл: {name}/{relative}")
                sha = file_hash(path)
                if sha in expected:
                    files.append({"root": name, "path": relative, "sha256": sha, "urls": aliases(name, relative)})
    return sorted(files, key=lambda f: (f["root"], f["path"]))


def check_new_files(rows, uploads):
    for row in rows:
        path = safe_file(uploads, f"city-illustrations/{row['file']}")
        require(path.is_file() and file_hash(path) == row["sha256"], f"Нет WebP с ожидаемым SHA: {row['slug']}")
        with path.open("rb") as source:
            header = source.read(12)
        require(header[:4] == b"RIFF" and header[8:12] == b"WEBP", f"Нет заголовка WebP: {row['slug']}")


def plan_cities(rows, documents, old_files):
    plan = []
    for row in rows:
        matches = [doc for doc in documents if doc.get("slug") == row["slug"]]
        require(len(matches) == 1, f"Нет единственного города: {row['slug']}")
        doc = matches[0]
        require((doc.get("name") or doc.get("title")) == row["title"], f"Неожиданное имя: {row['slug']}")
        before = doc.get("poster")
        url = new_url(row)
        after = dict(before) if isinstance(before, dict) else {"alt": row["title"], "caption": ""}
        after.update(url=url, thumbnail=url)
        applied = isinstance(before, dict) and before.get("url") == url and before.get("thumbnail") == url
        if not applied:
            if row["old_file"]:
                matches = [f for f in old_files if f["sha256"] == row["old_sha256"]
                           and PurePosixPath(f["path"]).name == row["old_file"]]
                require(matches, f"Не найден исходный файл с ожидаемым SHA: {row['slug']}")
            if row["old_file"] and row.get("old_referenced", True):
                # /images points at its own volume, not the imported alias.
                # A matching imported copy cannot prove the bytes served there.
                allowed = {f"{URL_PREFIXES[f['root']]}/{f['path']}" for f in old_files
                           if f["sha256"] == row["old_sha256"]}
                require(poster_url(before) in allowed, f"Неожиданный poster: {row['slug']}")
                thumbnail = path_url(before.get("thumbnail")) if isinstance(before, dict) else None
                require(not thumbnail or thumbnail in allowed or thumbnail == url, f"Неожиданный thumbnail: {row['slug']}")
            else:
                require(is_empty_poster(before), f"Ожидался пустой poster: {row['slug']}")
        plan.append({"id": str(doc["_id"]), "slug": row["slug"], "name": doc.get("name"),
                     "title": doc.get("title"), "present": "poster" in doc, "before": before,
                     "after": after, "state": "already-applied" if applied else "change"})
    return plan


def poster_guard(change):
    value = {"$eq": change["before"], "$exists": True} if change["present"] else {"$exists": False}
    return {"_id": change["id"], "slug": change["slug"], "poster": value,
            "name": change["name"], "title": change["title"]}


async def apply_posters(db, plan):
    for change in plan:
        if change["state"] == "already-applied":
            continue
        result = await db.cities.update_one(poster_guard(change), {"$set": {"poster": change["after"]}})
        require(result.matched_count == 1, f"Город изменился после чтения; повторите dry-run: {change['slug']}")


def strings(value, field=""):
    if isinstance(value, dict):
        for key, child in value.items():
            yield from strings(child, f"{field}.{key}" if field else key)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from strings(child, f"{field}.{index}")
    elif isinstance(value, str):
        yield field, value


def find_references(documents, files):
    known = {url for f in files for url in f["urls"]}
    references = []
    for collection, docs in documents.items():
        for doc in docs:
            for field, raw in strings(doc):
                text = html.unescape(raw).replace("\\/", "/")
                for _ in range(2):
                    # Decode separators before tokenizing, but retain %20 so a
                    # filename containing spaces does not become two tokens.
                    text = re.sub("%2f", "/", text.replace("%25", "%"), flags=re.IGNORECASE)
                found = {path_url(token.rstrip(".,;")) for token in URL_TOKEN.findall(text)} & known
                for url in sorted(found):
                    references.append({"collection": collection, "id": str(doc.get("_id", "")), "field": field, "url": url})
    return references


def project_city_posters(documents, plan):
    projected = copy.deepcopy(documents)
    changes = {p["id"]: p for p in plan}
    for doc in projected.get("cities", []):
        if str(doc["_id"]) in changes:
            doc["poster"] = changes[str(doc["_id"])]["after"]
    return projected


def make_purge_plan(manifest_hash, database, files, references):
    plan = {"schema": 1, "manifest_sha256": manifest_hash, "database": database, "files": [], "blocked": []}
    for entry in files:
        refs = [r for r in references if r["url"] in entry["urls"]]
        if refs:
            plan["blocked"].append({**entry, "references": refs})
        else:
            plan["files"].append(entry)
    return plan


def validate_purge_plan(plan, manifest_hash, database, rows, roots, references):
    require(plan.get("schema") == 1 and plan.get("manifest_sha256") == manifest_hash
            and plan.get("database") == database, "Purge plan относится к другому манифесту/БД")
    require(isinstance(plan.get("files"), list), "Нет списка файлов purge plan")
    require(plan.get("blocked") == [], "Purge plan содержит нерешённые ссылки/blocked файлы")
    expected = {row["old_sha256"] for row in rows if row["old_file"]}
    expected_sources = {(row["old_file"], row["old_sha256"]) for row in rows if row["old_file"]}
    covered_sources = set()
    seen = set()
    planned = {}
    for entry in plan["files"]:
        key = (entry.get("root"), entry.get("path"))
        require(key[0] in roots and key not in seen and entry.get("sha256") in expected, "Неожиданный файл/SHA в purge plan")
        seen.add(key)
        planned[key] = entry
        path = safe_file(roots[key[0]], key[1])
        urls = aliases(*key)
        require(entry.get("urls") == urls, "Изменились URL алиасы purge plan")
        require(not any(r["url"] in urls for r in references), f"Файл всё ещё используется: {key[0]}/{key[1]}")
        require(not path.exists() or (path.is_file() and file_hash(path) == entry["sha256"]),
                f"Изменились байты purge plan: {key[0]}/{key[1]}")
        for filename, sha in expected_sources:
            if entry["sha256"] == sha and key in (("images", f"city/{filename}"),
                                                  ("imported", f"images/city/{filename}")):
                covered_sources.add((filename, sha))
    # A complete reviewed plan remains valid on replay after earlier unlinks.
    # Missing files are allowed only as explicit entries, never as omissions of
    # the expected canonical sources or currently present duplicate candidates.
    require(covered_sources == expected_sources, "Purge plan пропускает ожидаемые canonical old_file/SHA")
    actual = inventory_old_files(rows, roots)
    require(all((entry["root"], entry["path"]) in planned
                and planned[(entry["root"], entry["path"])]["sha256"] == entry["sha256"]
                for entry in actual), "Purge plan пропускает фактические дубликаты старых SHA")


def require_no_old_files(rows, roots):
    remaining = inventory_old_files(rows, roots)
    require(not remaining, f"После purge остались файлы старых SHA: {len(remaining)}")


async def read_content(db):
    documents = {}
    for collection, fields in CONTENT_FIELDS.items():
        projection = {field: 1 for field in fields}
        query = {"_id": {"$in": ["homepage", "header", "footer", "navigation"]}} if collection == "site_settings" else {}
        documents[collection] = await db[collection].find(query, projection).to_list(None)
    return documents


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise MigrationError("HTTP вернул redirect вместо ожидаемого ресурса")


def verify_http(rows, plan, base_url):
    parts = urlsplit(base_url)
    require(parts.scheme in ("http", "https") and parts.hostname and not parts.username
            and not parts.password and parts.path in ("", "/") and not parts.query and not parts.fragment,
            "Нужен HTTP origin без credentials, path, query и fragment")
    # Disable inherited proxy settings: localhost must work inside backend.
    opener = build_opener(ProxyHandler({}), NoRedirect())
    ids = {p["slug"]: p["id"] for p in plan}
    checked = []
    for row in rows:
        url = new_url(row)
        with opener.open(f"{base_url.rstrip('/')}/api/cities/{row['slug']}?increment_views=false", timeout=15) as response:
            document = json.loads(response.read(10 * 1024 * 1024))
        require(str(document.get("_id")) == ids[row["slug"]]
                and document.get("poster", {}).get("url") == url
                and document.get("poster", {}).get("thumbnail") == url, f"HTTP poster не совпал: {row['slug']}")
        with opener.open(f"{base_url.rstrip('/')}{url}", timeout=15) as response:
            require(response.status == 200 and response.headers.get_content_type() == "image/webp", f"HTTP не WebP: {row['slug']}")
            sha = hashlib.sha256()
            while chunk := response.read(1024 * 1024):
                sha.update(chunk)
        require(sha.hexdigest() == row["sha256"], f"HTTP SHA не совпал: {row['slug']}")
        checked.append({"slug": row["slug"], "id": ids[row["slug"]], "url": url, "sha256": row["sha256"]})
    return checked


async def bump_cache(db):
    # Existing cache helper swallows driver errors; a migration must surface failure.
    await db.cache_meta.update_one({"_id": "version"}, {"$inc": {"v": 1}}, upsert=True)


async def run(args):
    manifest = read_json(args.manifest)
    rows = validate_manifest(manifest)
    fingerprint = canonical_hash(manifest)
    paths = [p.resolve() for p in (args.manifest, args.report, args.backup, args.plan_out,
                                    args.purge_plan, args.verification) if p]
    require(len(paths) == len(set(paths)), "Входные и выходные файлы должны различаться")
    require(not args.report.exists(), "Для отчёта требуется новый файл")
    require(not args.apply or (args.backup and not args.backup.exists()), "Для apply требуется новый --backup")
    require(not args.verify_http or (args.verification and not args.verification.exists()), "Для HTTP требуется новый --verification")
    require(not args.purge or (args.verification and args.purge_plan), "Для purge нужны --verification и --purge-plan")
    require(not args.plan_out or not args.plan_out.exists(), "Для plan-out требуется новый файл")
    # Reports/backups must not overwrite or add files to the public media trees.
    roots = DEFAULT_ROOTS
    for path in paths:
        require(not any(path.is_relative_to(root.resolve()) for root in roots.values()), "Метаданные должны лежать вне публичных media/uploads")
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from dotenv import load_dotenv
    from utils.database import close_db, get_db
    load_dotenv()
    db = await get_db()
    report = {"schema": 1, "manifest_sha256": fingerprint, "database": args.expected_db,
              "mode": "dry-run", "scanned_collections": list(CONTENT_FIELDS)}
    try:
        require(db.name == args.expected_db, "Подключена БД с неожиданным именем")
        check_new_files(rows, roots["uploads"])
        files = inventory_old_files(rows, roots)
        documents = await read_content(db)
        plan = plan_cities(rows, documents["cities"], files)
        # Backup/report are poster-only metadata, without modules or personal data.
        report["cities"] = plan
        references = find_references(project_city_posters(documents, plan), files)
        proposal = make_purge_plan(fingerprint, db.name, files, references)
        report["purge"] = proposal
        write_json(args.report, report, exclusive=True)
        if args.plan_out:
            write_json(args.plan_out, proposal, exclusive=True)
        if args.apply:
            write_json(args.backup, {"schema": 1, "manifest_sha256": fingerprint, "database": db.name,
                       "cities": [{key: p[key] for key in ("id", "slug", "present", "before")} for p in plan]}, exclusive=True)
            report["mode"] = "applying"
            write_json(args.report, report)
            try:
                await apply_posters(db, plan)
            finally:
                # Also after partial apply; replay is idempotent.
                await bump_cache(db)
            current = await db.cities.find({"slug": {"$in": [r["slug"] for r in rows]}}).to_list(None)
            require(all(p["state"] == "already-applied" for p in plan_cities(rows, current, files)), "Не все poster применены")
            report["mode"] = "applied"
        elif args.verify_http or args.purge:
            require(all(p["state"] == "already-applied" for p in plan), "Сначала примените все poster")
            base_url = args.base_url
            if args.purge:
                receipt = read_json(args.verification)
                require(receipt.get("manifest_sha256") == fingerprint and receipt.get("database") == db.name
                        and receipt.get("schema") == 1, "HTTP receipt относится к другой миграции/БД")
                base_url = receipt.get("base_url", "")
            checked = verify_http(rows, plan, base_url)
            if args.verify_http:
                write_json(args.verification, {"schema": 1, "manifest_sha256": fingerprint, "database": db.name,
                           "verified_at": datetime.now(timezone.utc).isoformat(), "base_url": base_url, "cities": checked}, exclusive=True)
                report["mode"] = "http-verified"
            else:
                require(receipt.get("cities") == checked, "Изменились HTTP identity/bytes после verification")
                purge_plan = read_json(args.purge_plan)
                fresh = await read_content(db)
                fresh_plan = plan_cities(rows, fresh["cities"], files)
                require(all(p["state"] == "already-applied" for p in fresh_plan), "Poster изменились перед purge")
                # Include planned files already absent on replay when checking refs.
                current_refs = find_references(fresh, purge_plan.get("files", []) + files)
                validate_purge_plan(purge_plan, fingerprint, db.name, rows, roots, current_refs)
                report.update(mode="purging", deleted=[], already_absent=[])
                write_json(args.report, report)
                for entry in purge_plan["files"]:
                    path = safe_file(roots[entry["root"]], entry["path"])
                    key = f"{entry['root']}/{entry['path']}"
                    if not path.exists():
                        report["already_absent"].append(key)
                    else:
                        require(file_hash(path) == entry["sha256"], f"SHA изменился перед unlink: {key}")
                        path.unlink()
                        report["deleted"].append(key)
                    write_json(args.report, report)
                require_no_old_files(rows, roots)
                report["mode"] = "purged"
        report["finished_at"] = datetime.now(timezone.utc).isoformat()
        write_json(args.report, report)
        print(json.dumps({"mode": report["mode"], "cities": len(plan), "changes": sum(p["state"] == "change" for p in plan),
                          "purge_candidates": len(proposal["files"]), "blocked_files": len(proposal["blocked"]),
                          "report": str(args.report)}, ensure_ascii=False))
    except Exception:
        if args.report.exists():
            report.update(mode="interrupted", error="Проверка не пройдена; подробности драйвера/credentials скрыты")
            write_json(args.report, report)
        raise
    finally:
        await close_db()


def parser():
    result = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    result.add_argument("--manifest", type=Path, required=True)
    result.add_argument("--expected-db", required=True, help="Проверить выбранное окружением имя БД")
    result.add_argument("--report", type=Path, required=True, help="Новый JSON отчёт вне публичных media")
    mode = result.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--verify-http", action="store_true")
    mode.add_argument("--purge", action="store_true")
    result.add_argument("--backup", type=Path)
    result.add_argument("--plan-out", type=Path)
    result.add_argument("--purge-plan", type=Path)
    result.add_argument("--verification", type=Path)
    result.add_argument("--base-url", default="http://127.0.0.1:8001")
    return result


if __name__ == "__main__":
    try:
        asyncio.run(run(parser().parse_args()))
    except MigrationError as error:
        print(f"Отказ: {error}", file=sys.stderr)
        sys.exit(2)
    except Exception:
        # Never print raw driver/HTTP exceptions: they may contain credentials.
        print("Отказ: ошибка чтения, HTTP или БД; параметры подключения скрыты.", file=sys.stderr)
        sys.exit(2)
