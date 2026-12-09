"""
Humorpedia API Server
Main FastAPI application with modular content management
"""
from fastapi import FastAPI, APIRouter, Request, Depends
from fastapi.staticfiles import StaticFiles
from services.static_media import MediaStaticFiles
from fastapi.responses import JSONResponse
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
import os
import asyncio
import logging
import shutil
from pathlib import Path
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pymongo.errors import OperationFailure

# Load environment variables
ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

IS_PRODUCTION = os.environ.get("ENVIRONMENT") == "production"

# Rate limiter (общий экземпляр, default 1000/мин на IP)
from utils.rate_limit import limiter

# Use the single DB connection from utils.database (no duplication)
from utils.database import get_db, close_db
from utils.auth import require_admin, SAFE_METHODS
from models.correction_suggestion import CLOSED_SUGGESTION_STATUSES
from services.admin_bootstrap import ensure_admin_from_env
from services.competitions import ensure_competitions_synced, create_competition_indexes
from services.recommendations import create_recommendation_indexes
from services.memberships import ensure_rosters_imported, create_membership_indexes
from services.show_appearances import ensure_show_appearances, create_show_appearance_indexes


def ensure_placeholder_images() -> int:
    """Copy the four legacy Humorpedia patterns into the persistent public media volume."""
    source_dir = Path(os.environ.get("BACKUP_DIR", "/app/backups")) / "images" / "pattern"
    target_dir = Path("/app/media/imported/images/pattern")
    if not source_dir.is_dir():
        logger.warning("Placeholder image source is missing: %s", source_dir)
        return 0
    target_dir.mkdir(parents=True, exist_ok=True)
    copied = 0
    for index in range(1, 5):
        source = source_dir / f"{index}.jpg"
        target = target_dir / source.name
        if not source.is_file():
            logger.warning("Placeholder image is missing: %s", source)
            continue
        if not target.exists() or source.stat().st_size != target.stat().st_size:
            shutil.copy2(source, target)
            copied += 1
    return copied


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan - startup and shutdown"""
    # Startup
    logger.info("Starting Humorpedia API server...")
    copied_patterns = ensure_placeholder_images()
    logger.info("Humorpedia placeholder images ready%s", f" ({copied_patterns} copied)" if copied_patterns else "")

    # Single DB connection via get_db() — shared with all routes and services
    db = await get_db()
    app.state.db = db  # keep for backward compat (sections.py, cities.py, stats)

    # Create indexes
    await create_indexes(db)
    
    # Первый администратор из ADMIN_EMAIL / ADMIN_PASSWORD (если админов ещё нет)
    await ensure_admin_from_env(db)

    # Модель соревнований: первичная синхронизация из страниц КВН, если сезонов ещё нет
    await ensure_competitions_synced(db)
    await ensure_rosters_imported(db)
    await ensure_show_appearances(db)
    
    # Запускаем батчевый счётчик просмотров
    from services.views_counter import views_counter
    await views_counter.start(db)
    from services.source_import_scheduler import scheduler_loop, stop_tasks
    source_scheduler = asyncio.create_task(scheduler_loop(db), name='source-import-scheduler')

    db_name = os.environ.get('DB_NAME', 'humorpedia')
    logger.info(f"Connected to MongoDB: {db_name}")
    
    yield
    
    # Shutdown
    logger.info("Shutting down...")
    source_scheduler.cancel()
    await asyncio.gather(source_scheduler, return_exceptions=True)
    await stop_tasks()
    await views_counter.stop()
    await close_db()


_index_failures: list[str] = []
_required_indexes: list[dict] = []


async def _ensure_index(collection, keys, **kwargs):
    """Создать индекс; ошибка одного индекса (например, дубликаты в данных) не мешает остальным."""
    if kwargs.get("unique") or "expireAfterSeconds" in kwargs:
        _required_indexes.append({"collection": collection.name,
                                  "keys": [(keys, 1)] if isinstance(keys, str) else list(keys),
                                  "options": dict(kwargs)})
    try:
        await collection.create_index(keys, **kwargs)
    except OperationFailure as e:
        if e.code in (85, 86):  # IndexOptionsConflict / IndexKeySpecsConflict: индекс уже есть с другими опциями
            logger.info(f"Index {collection.name} {keys} уже существует с другими параметрами — оставлен как есть")
            return
        _index_failures.append(f"{collection.name}.{keys}")
        logger.error(f"Index {collection.name} {keys} {kwargs} not created: {e}")
    except Exception as e:
        _index_failures.append(f"{collection.name}.{keys}")
        logger.error(f"Index {collection.name} {keys} {kwargs} not created: {e}")


async def _drop_unique_index(collection, name: str):
    """Удалить уникальный индекс, если он есть (при смене схемы на неуникальный)."""
    try:
        info = await collection.index_information()
        if info.get(name, {}).get("unique"):
            await collection.drop_index(name)
            logger.info(f"Index {collection.name}.{name}: уникальный индекс удалён")
    except Exception as e:
        logger.error(f"Index {collection.name}.{name} not dropped: {e}")


async def create_indexes(db):
    """Create MongoDB indexes for optimal performance"""
    _index_failures.clear()
    _required_indexes.clear()
    app.state.indexes_initialized = False
    try:
        # People indexes
        await _ensure_index(db.people, "slug", unique=True)
        await _ensure_index(db.people, "id", unique=True, sparse=True)
        await _ensure_index(db.people, "title")
        await _ensure_index(db.people, "full_name")
        await _ensure_index(db.people, "tags")
        await _ensure_index(db.people, "status")
        await _ensure_index(db.people, "foreign_agent")
        await _ensure_index(db.people, [("title", "text"), ("full_name", "text")])
        await _ensure_index(db.people, "old_urls")
        
        # Teams indexes
        # slug уникален в пределах шоу (у команд КВН show_id пустой); адрес команды шоу — full_path
        await _drop_unique_index(db.teams, "slug_1")
        await _ensure_index(db.teams, "slug")
        await _ensure_index(db.teams, [("show_id", 1), ("slug", 1)], unique=True, name="show_id_1_slug_1")
        await _ensure_index(db.teams, "full_path", unique=True,
                            partialFilterExpression={"full_path": {"$type": "string"}})
        await _ensure_index(db.teams, "id", unique=True, sparse=True)
        await _ensure_index(db.teams, "name")
        await _ensure_index(db.teams, "team_type")
        await _ensure_index(db.teams, "tags")
        await _ensure_index(db.teams, "status")
        await _ensure_index(db.teams, [("status", 1), ("name", 1)], name="status_name_1")
        await _ensure_index(db.teams, [("name", "text"), ("title", "text")])
        await _ensure_index(db.teams, "old_urls")
        
        # Shows indexes
        # slug уникален только среди соседей (у разных шоу бывают «season1»), адрес — full_path
        await _drop_unique_index(db.shows, "slug_1")
        await _ensure_index(db.shows, "slug")
        await _ensure_index(db.shows, "full_path", unique=True,
                            partialFilterExpression={"full_path": {"$type": "string"}})
        await _ensure_index(db.shows, "parent_id")
        await _ensure_index(db.shows, "id", unique=True, sparse=True)  # у импортированных шоу поля id нет
        await _ensure_index(db.shows, "name")
        await _ensure_index(db.shows, "tags")
        await _ensure_index(db.shows, "status")
        await _ensure_index(db.shows, [("name", "text"), ("title", "text")])
        await _ensure_index(db.shows, "old_urls")
        
        # Articles indexes
        await _ensure_index(db.articles, "slug", unique=True)
        await _ensure_index(db.articles, "tags")
        await _ensure_index(db.articles, "status")
        await _ensure_index(db.articles, "published_at")
        await _ensure_index(db.articles, "featured")
        await _ensure_index(db.articles, "old_id", unique=True, sparse=True)
        await _ensure_index(db.articles, "old_urls")
        await _ensure_index(db.articles, [("title", "text")])
        
        # News indexes
        await _ensure_index(db.news, "slug", unique=True)
        await _ensure_index(db.news, "tags")
        await _ensure_index(db.news, "status")
        await _ensure_index(db.news, "published_at")
        await _ensure_index(db.news, [("related_person_ids", 1), ("published_at", -1)])
        await _ensure_index(db.news, [("related_team_ids", 1), ("published_at", -1)])
        await _ensure_index(db.news, [("related_show_ids", 1), ("published_at", -1)])
        await _ensure_index(db.news, "old_id", unique=True, sparse=True)
        await _ensure_index(db.news, "old_urls")
        await _ensure_index(db.news, [("title", "text")])
        
        # Quizzes indexes
        await _ensure_index(db.quizzes, "slug", unique=True)
        await _ensure_index(db.quizzes, "tags")
        await _ensure_index(db.quizzes, "status")
        await _ensure_index(db.quizzes, "published_at")
        await _ensure_index(db.quizzes, "old_id", unique=True, sparse=True)
        await _ensure_index(db.quizzes, "old_urls")
        
        # Wiki indexes
        await _ensure_index(db.wiki, "slug", unique=True)
        await _ensure_index(db.wiki, "tags")
        await _ensure_index(db.wiki, "status")
        await _ensure_index(db.wiki, [("title", "text")])
        
        # Users indexes
        await _ensure_index(db.users, "email", unique=True, sparse=True)
        await _ensure_index(db.users, "username", unique=True)
        await _ensure_index(db.users, "oauth.vk_id", sparse=True)
        await _ensure_index(db.users, "oauth.yandex_id", sparse=True)
        
        # Comments indexes
        await _ensure_index(db.comments, [("resource_type", 1), ("resource_id", 1)])
        await _ensure_index(db.comments, "user_id")
        await _ensure_index(db.comments, "parent_id")
        await _ensure_index(db.comments, "created_at")

        # Public correction suggestions and the editorial queue
        await _ensure_index(db.correction_suggestions, [("status", 1), ("created_at", -1)])
        await _ensure_index(db.correction_suggestions, "page_path")
        await _ensure_index(db.correction_suggestions, "created_at")
        await _ensure_index(
            db.correction_suggestions, "expires_at", expireAfterSeconds=0,
            partialFilterExpression={"status": {"$in": CLOSED_SUGGESTION_STATUSES}},
        )

        # Editor-reviewed research proposals; fingerprint makes repeated imports idempotent.
        await _ensure_index(db.editorial_proposals, "fingerprint", unique=True)
        await _ensure_index(db.editorial_proposals, [("status", 1), ("updated_at", -1)])
        await _ensure_index(db.editorial_imports, [("status", 1), ("updated_at", -1)])
        await _ensure_index(db.editorial_imports, "source.url")

        # Polls: one active vote per user and poll. Result counts are derived
        # from this collection, so retries and concurrent requests stay safe.
        await _ensure_index(db.polls, "old_id", unique=True, sparse=True)
        await _ensure_index(db.polls, "status")
        await _ensure_index(
            db.poll_votes,
            [("poll_id", 1), ("user_id", 1)],
            unique=True,
            name="poll_id_1_user_id_1",
        )
        await _ensure_index(db.poll_votes, [("poll_id", 1), ("option_id", 1)])

        # Anonymous ratings. A deterministic _id in addition to the unique
        # compound index keeps a retried/concurrent vote idempotent.
        await _ensure_index(
            db.rating_votes,
            [("entity_type", 1), ("entity_id", 1), ("voter_hash", 1)],
            unique=True,
            name="entity_type_1_entity_id_1_voter_hash_1",
        )
        await _ensure_index(db.rating_votes, [("entity_type", 1), ("entity_id", 1)])
        await _ensure_index(
            db.rating_baselines,
            [("entity_type", 1), ("entity_id", 1)],
            unique=True,
            name="entity_type_1_entity_id_1",
        )
        
        # Tags indexes
        await _ensure_index(db.tags, "slug", unique=True)
        await _ensure_index(db.tags, "name", unique=True)
        await _ensure_index(db.tags, "usage_count")
        await _ensure_index(db.tags, [("usage_count", -1)], name="usage_count_desc")
        await _ensure_index(db.tags, "type")
        
        # KVN indexes (основная коллекция — самая нагруженная)
        await _ensure_index(db.kvn, "full_path", unique=True, sparse=True)
        await _ensure_index(db.kvn, "slug")
        await _ensure_index(db.kvn, "id", unique=True)
        await _ensure_index(db.kvn, [("parent_id", 1), ("status", 1)], name="parent_id_status_1")
        await _ensure_index(db.kvn, 
            [("season_data.league_slug", 1), ("season_data.year", 1)],
            sparse=True,
            name="league_slug_year_1"
        )
        await _ensure_index(db.kvn, "status")
        await _ensure_index(db.kvn, [("name", "text"), ("title", "text")])
        await _ensure_index(db.kvn, "old_urls")
        
        # Media indexes
        await _ensure_index(db.media, "url")
        await _ensure_index(db.media, "uploaded_at")
        await _ensure_index(db.media, "status")
        
        # Templates indexes
        await _ensure_index(db.templates, "name", unique=True)
        await _ensure_index(db.templates, "content_type")
        
        # Sections indexes
        await _ensure_index(db.sections, "slug")
        await _ensure_index(db.sections, "full_path", unique=True)
        await _ensure_index(db.sections, "parent_id")
        await _ensure_index(db.sections, "level")
        await _ensure_index(db.sections, "status")
        await _ensure_index(db.sections, "in_main_menu")
        await _ensure_index(db.sections, "tags")
        await _ensure_index(db.sections, [("title", "text")])
        
        # Cities indexes
        await _ensure_index(db.cities, "slug", unique=True)
        await _ensure_index(db.cities, "title")
        await _ensure_index(db.cities, "name")
        await _ensure_index(db.cities, "tags")
        await _ensure_index(db.cities, "status")
        await _ensure_index(db.cities, [("title", "text"), ("name", "text")])

        # Соревнования: турниры, сезоны, перекрёстные ссылки
        await create_competition_indexes(_ensure_index, db)
        await create_recommendation_indexes(_ensure_index, db)
        await create_membership_indexes(_ensure_index, db)
        await create_show_appearance_indexes(_ensure_index, db)
        await _ensure_index(db.show_episodes, [('archive_key', 1), ('status', 1), ('episode_number', -1), ('_id', 1)])
        
        if _index_failures:
            logger.warning(f"MongoDB indexes: {len(_index_failures)} not created: {_index_failures}")
        else:
            logger.info("MongoDB indexes created successfully")
        app.state.indexes_initialized = not _index_failures
    except Exception as e:
        logger.error(f"Error creating indexes: {e}")


# Create FastAPI app
app = FastAPI(
    title="Humorpedia API",
    description="API для энциклопедии российского юмора и КВН",
    version="1.0.0",
    lifespan=lifespan,
    redirect_slashes=False  # Disable trailing slash redirects to avoid HTTP/HTTPS issues
)

app.state.indexes_initialized = False
app.state.required_indexes = _required_indexes

# Create API router
api_router = APIRouter(prefix="/api")


# Health check
@api_router.get("/")
@limiter.limit("100/minute")
async def root(request: Request):
    return {"message": "Humorpedia API", "version": "1.0.0"}


@api_router.get("/health")
async def health_check():
    return {"status": "healthy"}


from routes.health import router as health_router
api_router.include_router(health_router)

# Import and include routers
# Content routes (split from monolithic content.py)
from routes.content_people import router as content_people_router
from routes.content_teams import router as content_teams_router
from routes.content_shows import router as content_shows_router
from routes.content_kvn import router as content_kvn_router
from routes.content_articles import router as content_articles_router
from routes.content_news import router as content_news_router
from routes.content_quizzes import router as content_quizzes_router
from routes.content_wiki import router as content_wiki_router
from routes.content_search import router as content_search_router

from routes.auth import router as auth_router
from routes.users import router as users_router
from routes.tags import router as tags_router
from routes.media import router as media_router
from routes.templates import router as templates_router
from routes.sections import router as sections_router
from routes.mongo_admin import router as mongo_admin_router
from routes.cities import router as cities_router
from routes.redirects import router as redirects_router
from routes.competitions import router as competitions_router
from routes.memberships import router as memberships_router
from routes.show_appearances import router as show_appearances_router
from routes.show_episodes import router as show_episodes_router
from routes.recommendations import router as recommendations_router
from routes.polls import router as polls_router
from routes.homepage import router as homepage_router
from routes.ratings import router as ratings_router
from routes.related_news import router as related_news_router
from routes.correction_suggestions import router as correction_suggestions_router
from routes.editorial_proposals import router as editorial_proposals_router
from routes.editorial_imports import router as editorial_imports_router
from routes.page_packages import router as page_packages_router
from services.page_builder import enabled as page_builder_enabled

# Content routes (order matters — specific routes before generic catch-alls)
api_router.include_router(content_articles_router)
api_router.include_router(content_news_router)
api_router.include_router(content_quizzes_router)
api_router.include_router(content_wiki_router)
api_router.include_router(content_people_router)
api_router.include_router(content_teams_router)
api_router.include_router(content_shows_router)
api_router.include_router(content_kvn_router)
api_router.include_router(content_search_router)

api_router.include_router(auth_router)
api_router.include_router(users_router)
api_router.include_router(tags_router)
api_router.include_router(media_router)
api_router.include_router(templates_router)
api_router.include_router(sections_router)
api_router.include_router(mongo_admin_router)
api_router.include_router(cities_router)
api_router.include_router(redirects_router)
api_router.include_router(competitions_router)
api_router.include_router(memberships_router)
api_router.include_router(show_appearances_router)
api_router.include_router(show_episodes_router)
api_router.include_router(recommendations_router)
api_router.include_router(polls_router)
api_router.include_router(homepage_router)
api_router.include_router(ratings_router)
api_router.include_router(related_news_router)
api_router.include_router(correction_suggestions_router)
api_router.include_router(editorial_proposals_router)
api_router.include_router(editorial_imports_router)
api_router.include_router(page_packages_router)
if page_builder_enabled():
    from routes.page_builder import router as page_builder_router
    api_router.include_router(page_builder_router)


# ─── Cache management endpoints ───────────────────────────────────────────────
from services.cache import cache_service
from services.views_counter import views_counter as vc_instance

@api_router.get("/cache/stats", dependencies=[Depends(require_admin)])
async def get_cache_stats():
    """Статистика кэша и счётчика просмотров."""
    return {
        **cache_service.stats(),
        "views_counter": vc_instance.stats(),
    }

@api_router.post("/cache/flush", dependencies=[Depends(require_admin)])
async def flush_cache():
    """Полный сброс кэшей во всех воркерах. Использовать после массовых правок БД напрямую."""
    cache_service.flush_all()
    await cache_service.invalidate_everywhere(await get_db())
    return {"success": True, "message": "All caches flushed"}

@api_router.post("/views/flush", dependencies=[Depends(require_admin)])
async def flush_views():
    """Принудительный сброс счётчика просмотров в БД."""
    count = await vc_instance.flush()
    return {"success": True, "flushed_updates": count}


# Statistics endpoint
@api_router.get("/stats")
async def get_stats(request: Request):
    """Get site statistics"""
    db = await get_db()
    
    stats = {
        "people": await db.people.count_documents({"status": {"$ne": "archived"}}),
        "teams": await db.teams.count_documents({"status": {"$ne": "archived"}}),
        "shows": await db.shows.count_documents({"status": {"$ne": "archived"}}),
        "articles": await db.articles.count_documents({"status": {"$ne": "archived"}}),
        "news": await db.news.count_documents({"status": {"$ne": "archived"}}),
        "quizzes": await db.quizzes.count_documents({"status": {"$ne": "archived"}}),
        "wiki": await db.wiki.count_documents({"status": {"$ne": "archived"}}),
        "sections": await db.sections.count_documents({"status": {"$ne": "archived"}}),
        "cities": await db.cities.count_documents({"status": {"$ne": "archived"}}),
        "users": await db.users.count_documents({"active": True}),
        "tags": await db.tags.count_documents({})
    }
    
    return stats


# Random content endpoint
@api_router.get("/random/{content_type}")
async def get_random_content(
    content_type: str, request: Request, exclude_slug: str | None = None, published_only: bool = False,
):
    """Get random content item"""
    db = await get_db()
    
    collection_map = {
        "person": db.people,
        "team": db.teams,
        "show": db.shows,
        "article": db.articles,
        "news": db.news,
        "quiz": db.quizzes,
        "wiki": db.wiki,
        "city": db.cities
    }
    
    if content_type not in collection_map:
        return {"error": "Unknown content type"}
    
    collection = collection_map[content_type]
    
    # Get random document
    match = {"status": "published" if published_only else {"$ne": "archived"}}
    if exclude_slug:
        match["slug"] = {"$ne": exclude_slug}
    if content_type == "article":
        from services.service_pages import SUPPORT_SLUG
        match["slug"] = {"$nin": [SUPPORT_SLUG, *([exclude_slug] if exclude_slug else [])]}
    pipeline = [
        {"$match": match},
        {"$sample": {"size": 1}},
        {"$project": {"_id": 1, "title": 1, "name": 1, "slug": 1, "content_type": 1,
                      "full_path": 1, "show_id": 1, "url": 1}}
    ]
    
    result = await (await collection.aggregate(pipeline)).to_list(1)
    
    if not result:
        return {"error": "No content found"}
    
    return result[0]


# Include router in app
app.include_router(api_router)


# ─── Static files ──────────────────────────────────────────────────────────────

# Загрузки через админку: /uploads/YYYY/MM/...
uploads_dir = Path(os.environ.get("UPLOAD_DIR", "/app/uploads"))
uploads_dir.mkdir(parents=True, exist_ok=True)
from routes.page_packages import media_router as page_package_media_router
app.include_router(page_package_media_router)
app.mount("/uploads", MediaStaticFiles(directory=str(uploads_dir)), name="uploads")

# Импортированные из MODX картинки: /media/imported/images/...
# Основной источник — docker volume imported_images_volume (/app/media/imported/images),
# запасной — старое расположение в исходниках фронтенда.
for media_dir in (Path("/app/media"), Path("/app/frontend/public/media")):
    if media_dir.exists():
        app.mount("/media", MediaStaticFiles(directory=str(media_dir)), name="media")
        break

# The old public gallery namespace is narrower than Vite's /assets namespace.
from routes.legacy_gallery import register_legacy_gallery
register_legacy_gallery(app, media_dir)

# Картинки сайта из docker volume images_volume: /images/kvn-team/maximum.jpg
images_dir = Path("/app/images")
if images_dir.exists():
    app.mount("/images", StaticFiles(directory=str(images_dir)), name="images")


# Optional public HTML: reuse the native lifespan and register after API/media.
from services.public_html_config import load_public_html_settings
from routes.public_html import register_public_html
register_public_html(app, load_public_html_settings(os.environ))


# ─── Middleware ────────────────────────────────────────────────────────────────
# Порядок: последний добавленный — внешний. Итоговая цепочка:
# CORS → SlowAPI → CacheSync → CacheControl → приложение
from starlette.middleware.base import BaseHTTPMiddleware
from services.cache import cache_service as _cache
from services.crud import CATALOG_SHUFFLE_INTERVAL_SECONDS, catalog_shuffle_slot

_POPULAR_CATALOG_PATHS = {"/api/content/teams", "/api/content/people", "/api/content/shows"}


class CacheControlMiddleware(BaseHTTPMiddleware):
    """Публичные GET кэшируются, авторизованные ответы браузер не переиспользует."""
    async def dispatch(self, request, call_next):
        path = request.url.path
        rotation_deadline = None
        if request.method == "GET" and path in _POPULAR_CATALOG_PATHS and request.query_params.get("sort") == "popular":
            slot = catalog_shuffle_slot(datetime.now(timezone.utc))
            rotation_deadline = (slot + 1) * CATALOG_SHUFFLE_INTERVAL_SECONDS
        response = await call_next(request)
        if request.method == "GET" and response.status_code == 200:
            if "cache-control" not in response.headers:
                if request.headers.get("Authorization"):
                    response.headers["Cache-Control"] = "private, no-store"
                elif "/auth/" not in path and "/admin/" not in path and "/cache/" not in path:
                    fresh, stale = 60, 300
                    if rotation_deadline is not None:
                        # Срок ответа ограничен текущим интервалом перемешивания.
                        remaining = max(0, int(rotation_deadline - datetime.now(timezone.utc).timestamp()))
                        fresh = min(fresh, remaining)
                        stale = min(stale, remaining - fresh)
                    revalidate = f"stale-while-revalidate={stale}" if stale else "must-revalidate"
                    response.headers["Cache-Control"] = f"public, max-age={fresh}, {revalidate}"
        return response


# Записи, после которых не нужно сбрасывать кэш контента
_CACHE_NEUTRAL_PREFIXES = (
    "/api/auth/", "/api/views/", "/api/cache/", "/api/polls", "/api/ratings/",
    "/api/correction-suggestions",
)


class CacheSyncMiddleware(BaseHTTPMiddleware):
    """
    Держит in-memory кэш согласованным между воркерами:
    перед чтением сверяет поколение кэша, после успешной записи — сбрасывает кэш везде.
    """
    async def dispatch(self, request, call_next):
        path = request.url.path
        if path in ("/api/health", "/api/ready") or not path.startswith("/api/"):
            return await call_next(request)

        db = await get_db()
        is_write = request.method not in SAFE_METHODS
        if not is_write:
            await _cache.sync_with_peers(db)

        response = await call_next(request)

        if is_write and response.status_code < 400 and not path.startswith(_CACHE_NEUTRAL_PREFIXES):
            await _cache.invalidate_everywhere(db)
        return response


app.add_middleware(CacheControlMiddleware)
app.add_middleware(CacheSyncMiddleware)

# Rate limiting: default_limits применяются ко всем эндпоинтам только через middleware
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)

# CORS. Bearer-авторизация не требует cookies, но публичный рейтинг использует
# HttpOnly cookie анонимного посетителя. Credentials включаем только для явно
# перечисленных origin: сочетание credentials + "*" браузеры запрещают.
cors_origins = os.environ.get('CORS_ORIGINS', '*')
if cors_origins == '*':
    allow_origins = ['*']
else:
    allow_origins = [origin.strip() for origin in cors_origins.split(',') if origin.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_credentials=cors_origins != '*',
    allow_origins=allow_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ─── Error handlers ────────────────────────────────────────────────────────────
from fastapi.exceptions import RequestValidationError
from fastapi.encoders import jsonable_encoder
from fastapi import status


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """422 с деталями валидации. Тело запроса не логируем и не возвращаем (там могут быть пароли)."""
    errors = jsonable_encoder(exc.errors(), custom_encoder={Exception: str})
    for err in errors:
        err.pop("input", None)
    logger.warning(f"Validation error {request.method} {request.url.path}: {errors}")
    return JSONResponse(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, content={"detail": errors})


def _cors_headers_for(request: Request) -> dict:
    """500 обрабатывается снаружи CORSMiddleware — заголовки CORS добавляем вручную."""
    origin = request.headers.get("origin")
    if "*" in allow_origins:
        return {"Access-Control-Allow-Origin": "*"}
    if origin and origin in allow_origins:
        return {"Access-Control-Allow-Origin": origin, "Vary": "Origin"}
    return {}


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error(f"Unhandled exception {request.method} {request.url.path}: {exc}", exc_info=True)
    detail = "Внутренняя ошибка сервера" if IS_PRODUCTION else f"Internal server error: {exc}"
    return JSONResponse(status_code=500, content={"detail": detail}, headers=_cors_headers_for(request))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
