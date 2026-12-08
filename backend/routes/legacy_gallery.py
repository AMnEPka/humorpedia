"""Narrow legacy gallery image alias; only existing imported files are public."""
from pathlib import Path
from stat import S_ISREG

from fastapi import APIRouter, HTTPException
from starlette.responses import FileResponse
from starlette.staticfiles import StaticFiles

_IMAGE_TYPES = {".jpg":"image/jpeg", ".jpeg":"image/jpeg", ".png":"image/png", ".gif":"image/gif", ".webp":"image/webp", ".avif":"image/avif"}


def register_legacy_gallery(app, media_directory):
    media = Path(media_directory).resolve()
    router = APIRouter()

    @router.api_route("/assets/gallery/{relative_path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    async def gallery_image(relative_path: str):
        try:
            root = (media / "imported" / "assets" / "gallery").resolve()
            if not root.is_relative_to(media) or "\\" in relative_path or "\x00" in relative_path:
                raise HTTPException(404, "Image not found")
            # StaticFiles checks the resolved path against its root, including symlinks.
            candidate, file_stat = StaticFiles(directory=root, check_dir=False).lookup_path(relative_path)
            content_type = _IMAGE_TYPES.get(Path(candidate).suffix.lower())
            if file_stat is None or not content_type or not S_ISREG(file_stat.st_mode):
                raise HTTPException(404, "Image not found")
            return FileResponse(candidate, media_type=content_type, headers={"Cache-Control":"public, max-age=86400", "X-Content-Type-Options":"nosniff"})
        except (OSError, ValueError):
            raise HTTPException(404, "Image not found") from None

    app.include_router(router)
