"""VPS-only HTTPS smoke. Creates and cleans only uniquely named temporary test data."""
import asyncio
import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import sys
import uuid

sys.path.insert(0, "/app")
import httpx
from PIL import Image
from models.user import User
from routes.auth import hash_password
from utils.auth import create_token
from utils.database import get_db, close_db


async def main():
    assert os.environ.get("ENVIRONMENT") == "production"
    assert os.environ.get("MONGO_HOST") == "mongodb"
    base = "https://77.105.139.231"
    marker = "vps-smoke-" + uuid.uuid4().hex
    password = secrets.token_hex(32)
    db = await get_db()
    before = {name: await db[name].count_documents({}) for name in ("users", "wiki", "media", "editorial_imports", "source_import_seen")}
    user = User(_id=marker, username=marker, email=marker + "@humorpedia.invalid", role="admin", password_hash=hash_password(password)).model_dump(mode="json", by_alias=True)
    media_id = wiki_id = None
    result = {}
    try:
        await db.users.insert_one(user)
        async with httpx.AsyncClient(base_url=base, timeout=45) as client:
            async def request(method, url, expected=200, **kwargs):
                await asyncio.sleep(0.13)
                response = await client.request(method, url, **kwargs)
                assert response.status_code == expected, f"{method} {url}: {response.status_code}"
                return response

            assert (await request("GET", "/api/health")).json()["status"] == "healthy"
            assert isinstance((await request("GET", "/api/stats")).json(), dict)
            assert "<html" in (await request("GET", "/")).text.lower()
            assert "window.location.origin" in (await request("GET", "/config.js")).text
            for url in ("/admin/login", "/admin/show-episodes"):
                assert "<html" in (await request("GET", url)).text.lower()
            for name in ("people", "teams", "shows", "news", "articles", "quizzes"):
                assert (await request("GET", f"/api/content/{name}?limit=1")).json()["items"], name
            for archive in ("kontakty", "gromkiy-vopros"):
                assert "episodes" in (await request("GET", "/api/show-episodes/archives/" + archive)).json()
            for url in ("/api/auth/me", "/api/media", "/api/show-episodes/drafts", "/api/mongo/collections", "/api/editorial-imports"):
                response = await client.get(url)
                assert response.status_code in (401, 403), url
            for url in ("/api/content/people", "/api/show-episodes/drafts/import", "/api/show-episodes/drafts/missing/publish"):
                response = await client.post(url, json={})
                assert response.status_code in (401, 403), url
            result["public_content_and_auth_guards"] = True

            await request("POST", "/api/auth/login", 401, json={"email": user["email"], "password": "invalid-password"})
            login = (await request("POST", "/api/auth/login", json={"email": user["email"], "password": password})).json()
            auth = {"Authorization": "Bearer " + login["access_token"]}
            assert (await request("GET", "/api/auth/me", headers=auth)).json()["role"] == "admin"
            await request("GET", "/api/show-episodes/drafts", headers=auth)
            original_admin = await db.users.find_one({"role": "admin", "_id": {"$ne": marker}, "banned": {"$ne": True}, "active": {"$ne": False}})
            assert original_admin, "Original administrator missing"
            token, _ = create_token(str(original_admin["_id"]), "admin")
            assert (await request("GET", "/api/auth/me", headers={"Authorization": "Bearer " + token})).json()["role"] == "admin"
            result["temporary_password_login_and_original_admin_jwt"] = True

            cors_headers = {"Origin": base, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization,content-type"}
            cors = await request("OPTIONS", "/api/content/people", headers=cors_headers)
            assert cors.headers["access-control-allow-origin"] == base
            assert cors.headers["access-control-allow-credentials"] == "true"
            denied = await client.options("/api/content/people", headers={**cors_headers, "Origin": "https://acceptance.invalid"})
            assert "access-control-allow-origin" not in denied.headers
            result["cors"] = True

            manifest = json.loads(Path("/snapshot/before.json").read_text())["media"]
            for prefix in ("uploads/", "images/", "media/imported/images/"):
                sample = next((name for name in sorted(manifest) if name.startswith(prefix)), None)
                if sample:
                    response = await request("GET", "/" + sample)
                    assert hashlib.sha256(response.content).hexdigest() == manifest[sample]["sha256"], sample
            result["original_media_each_nonempty_mount"] = True

            created = (await request("POST", "/api/content/wiki", json={"title": marker, "slug": marker, "modules": [], "status": "draft"}, headers=auth)).json()
            wiki_id = created.get("id") or created.get("_id")
            assert wiki_id
            await request("PUT", "/api/content/wiki/" + wiki_id, json={"title": marker + " updated"}, headers=auth)
            assert (await request("GET", "/api/content/wiki/" + wiki_id)).json()["title"] == marker + " updated"
            await request("DELETE", "/api/content/wiki/" + wiki_id, headers=auth)
            await request("GET", "/api/content/wiki/" + wiki_id, 404)
            payload = io.BytesIO()
            Image.new("RGB", (3, 3), "blue").save(payload, "PNG")
            media = (await request("POST", "/api/media/upload", files={"file": (marker + ".png", payload.getvalue(), "image/png")}, headers=auth)).json()
            media_id = media["id"]
            assert (await request("GET", media["url"])).content == payload.getvalue()
            await request("DELETE", "/api/media/" + media_id, headers=auth)
            result["content_crud_and_upload_read_delete"] = True
    finally:
        cleanup_errors = []
        try:
            try:
                document = await db.wiki.find_one({"slug": marker})
                if document:
                    assert document["title"] in (marker, marker + " updated")
                    await db.wiki.delete_one({"_id": document["_id"], "slug": marker})
            except Exception as error:
                cleanup_errors.append("wiki: " + type(error).__name__)
            try:
                document = await db.media.find_one({"original_name": marker + ".png", "uploaded_by": marker})
                if document:
                    file_path = Path(document["path"]).resolve()
                    assert file_path.is_relative_to(Path("/app/uploads")) and file_path.name == document["filename"]
                    file_path.unlink(missing_ok=True)
                    await db.media.delete_one({"_id": document["_id"], "original_name": marker + ".png", "uploaded_by": marker})
            except Exception as error:
                cleanup_errors.append("media: " + type(error).__name__)
            try:
                await db.users.delete_one({"_id": marker, "username": marker, "email": user["email"]})
            except Exception as error:
                cleanup_errors.append("users: " + type(error).__name__)
            after = {name: await db[name].count_documents({}) for name in before}
            assert after == before, "Test cleanup/queue count mismatch"
            assert not cleanup_errors, cleanup_errors
            assert await db.site_settings.count_documents({"_id": {"$regex": "^source_import_"}, "enabled": True}) == 0
        finally:
            await close_db()
    result["own_test_records_cleaned_and_schedulers_disabled"] = True
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    asyncio.run(main())
