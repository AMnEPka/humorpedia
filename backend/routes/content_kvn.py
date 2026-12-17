"""KVN routes — CRUD + hierarchy + seasons + jury stats."""
from fastapi import APIRouter, HTTPException, Query, Depends, Request
from utils.auth import get_current_user, require_editor_on_write
from services.content_visibility import editor_can_view_archived, require_visible, visible_query
from typing import Optional
from datetime import datetime, timezone
import re
import uuid
import json
import traceback
import logging

from models.base import ContentStatus
from models.content import KVN, KVNCreate, KVNUpdate
from services.editorial_colors import clean_editorial_fields
from utils.database import get_db
from utils.search import literal_search_pattern
from services.crud import (
    check_slug_unique, create_content, delete_content,
    get_by_id_or_slug, convert_objectids_to_strings,
)
from services.season_editor import apply_editor_update
from services.tags import tag_service
from services.show_teams import KVN_ONLY
from services.kvn_team_data import city_from_facts as _get_city_from_facts, load_season_team_data
from services.link_resolver import LinkResolver
from services.cache import cache_service
from services.kvn_page_format import is_modules_page, validate_modules_page
from services.views_counter import views_counter
from services.competitions import (
    sync_from_kvn_page, delete_season_for_page, version_matches, version_filter, next_version,
    load_public_protocol_ids, save_season, load_team_lookup, legacy_to_season, ensure_kvn_tournament, _league_slug_from_path,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/content", tags=["kvn"], dependencies=[Depends(require_editor_on_write)])


# ---------------------------------------------------------------------------
#  KVN helper functions
# ---------------------------------------------------------------------------

def get_league_slug_from_parent(parent_doc):
    """Определяет league_slug из родительского документа KVN"""
    if not parent_doc:
        return None
    
    parent_slug = parent_doc.get("slug", "")
    parent_full_path = parent_doc.get("full_path", "")
    
    # Список всех телевизионных лиг
    LEAGUE_SLUGS = {"vl-kvn", "premier-liga", "1l-kvn", "ml-kvn", "vul"}
    
    # Проверяем slug родителя
    if parent_slug in LEAGUE_SLUGS:
        return parent_slug

def extract_year_from_slug(slug: str) -> int:
    """Извлекает год из slug сезона."""
    # Ищем 4-значное число
    match = re.search(r'(\d{4})', slug)
    if match:
        return int(match.group(1))
    
    # Ищем 2-значное число (для старых сезонов)
    match = re.search(r'-(\d{2})(?:$|[^0-9])', slug)
    if match:
        year = int(match.group(1))
        return 1900 + year if year > 50 else 2000 + year
    
    return 0


async def find_adjacent_seasons(db, current_season: dict, *, editor: bool = False) -> tuple[str, str]:
    """
    Находит соседние сезоны для текущего сезона.
    
    Returns:
        Tuple (prev_season_slug, next_season_slug)
    """
    season_data = current_season.get("season_data", {})
    year = season_data.get("year", 0)
    league_slug = season_data.get("league_slug", "")
    
    # Если нет года или лиги, пытаемся извлечь из slug или full_path
    if not year:
        slug = current_season.get("slug", "")
        full_path = current_season.get("full_path", "")
        year = extract_year_from_slug(slug) or extract_year_from_slug(full_path)
    
    if not league_slug:
        # Приоритет 1: пытаемся получить из родительского ресурса (самый надежный способ)
        parent_id = current_season.get("parent_id")
        if parent_id:
            parent = await db.kvn.find_one(visible_query({"id": parent_id}, editor))
            if not parent:
                parent = await db.kvn.find_one(visible_query({"_id": parent_id}, editor))
            if parent:
                league_slug = get_league_slug_from_parent(parent)
        
        # Приоритет 2: пытаемся извлечь из full_path (формат: kvn/league-slug/season-slug)
        if not league_slug:
            full_path = current_season.get("full_path", "")
            # Убираем начальный слэш, если есть, и разбиваем путь
            path_parts = full_path.lstrip("/").split("/")
            if len(path_parts) >= 2 and path_parts[0] == "kvn":
                league_slug = path_parts[1]
    
    if not year or not league_slug:
        return "", ""
    
    prev_season_slug = ""
    next_season_slug = ""
    empty_legacy_path_years = set()
    
    # Ищем предыдущий сезон (year - 1)
    prev_year = year - 1
    # Ищем следующий сезон (year + 1)
    next_year = year + 1
    
    # Ищем сезоны в той же лиге
    # Вариант 1 (самый надежный): ищем по season_data.year напрямую
    if not prev_season_slug:
        prev_season = await db.kvn.find_one(visible_query({
            "season_data.year": prev_year,
            "season_data.league_slug": league_slug
        }, editor), {"slug": 1})
        if prev_season:
            prev_season_slug = prev_season.get("slug", "")
    
    if not next_season_slug:
        next_season = await db.kvn.find_one(visible_query({
            "season_data.year": next_year,
            "season_data.league_slug": league_slug
        }, editor), {"slug": 1})
        if next_season:
            next_season_slug = next_season.get("slug", "")
    
    # Вариант 1.5: ищем сезоны без season_data, но с правильным full_path и годом в slug
    # Это помогает найти сезоны, созданные вручную без полного season_data
    if not prev_season_slug or not next_season_slug:
        # Ищем все сезоны с правильным full_path паттерном
        escaped_league = re.escape(league_slug)
        for target_year in [prev_year, next_year]:
            if target_year == prev_year and prev_season_slug:
                continue
            if target_year == next_year and next_season_slug:
                continue
            
            # Ищем сезоны с годом в full_path или slug
            candidates = await db.kvn.find(visible_query({
                "$or": [
                    {"full_path": {"$regex": f"kvn/{escaped_league}/.*{target_year}"}},
                    {"slug": {"$regex": f".*{target_year}"}}
                ]
            }, editor), {"slug": 1, "season_data": 1, "full_path": 1, "parent_id": 1}).to_list(20)
            
            # Every final path pattern is a subset of this legacy query. A complete
            # batch with no league path proves those later probes would be empty.
            # Missing paths and a full batch remain unknown; preserve their fallback.
            league_path = f"kvn/{league_slug}/"
            if len(candidates) < 20 and all(
                isinstance(candidate.get("full_path"), str)
                and league_path not in candidate["full_path"]
                for candidate in candidates
            ):
                empty_legacy_path_years.add(target_year)

            for candidate in candidates:
                # Проверяем, что это действительно сезон нужного года
                c_year = candidate.get("season_data", {}).get("year", 0)
                if not c_year:
                    c_year = extract_year_from_slug(candidate.get("slug", ""))
                if not c_year:
                    c_year = extract_year_from_slug(candidate.get("full_path", ""))
                
                # Проверяем, что это сезон той же лиги (по parent_id или full_path)
                is_same_league = False
                candidate_parent_id = candidate.get("parent_id")
                current_parent_id = current_season.get("parent_id")
                if candidate_parent_id and current_parent_id and candidate_parent_id == current_parent_id:
                    is_same_league = True
                else:
                    # Проверяем по full_path
                    candidate_full_path = candidate.get("full_path", "")
                    if candidate_full_path.startswith(f"kvn/{league_slug}/") or f"/{league_slug}/" in candidate_full_path:
                        is_same_league = True
                
                if c_year == target_year and is_same_league:
                    found_slug = candidate.get("slug", "")
                    if target_year == prev_year and not prev_season_slug:
                        prev_season_slug = found_slug
                    elif target_year == next_year and not next_season_slug:
                        next_season_slug = found_slug
                    break
    
    # Вариант 2: по parent_id (если сезоны - дочерние страницы лиги)
    if not prev_season_slug or not next_season_slug:
        parent_id = current_season.get("parent_id")
        if parent_id:
            # Ищем все сезоны той же лиги
            all_seasons = await db.kvn.find(
                visible_query({"parent_id": parent_id}, editor),
                {"slug": 1, "season_data": 1, "full_path": 1}
            ).to_list(1000)
            
            # Сортируем по году
            seasons_by_year = {}
            for season in all_seasons:
                s_year = season.get("season_data", {}).get("year", 0)
                if not s_year:
                    # Пытаемся извлечь год из slug
                    s_year = extract_year_from_slug(season.get("slug", ""))
                if not s_year:
                    # Если не нашли в slug, пытаемся извлечь из full_path
                    s_year = extract_year_from_slug(season.get("full_path", ""))
                if s_year:
                    seasons_by_year[s_year] = season.get("slug", "")
            
            if not prev_season_slug and prev_year in seasons_by_year:
                prev_season_slug = seasons_by_year[prev_year]
            if not next_season_slug and next_year in seasons_by_year:
                next_season_slug = seasons_by_year[next_year]
    
    # Вариант 3: по full_path с regex (если не нашли предыдущими способами)
    if not prev_season_slug or not next_season_slug:
        # Ищем сезоны по full_path с годом
        for target_year in [prev_year, next_year]:
            if target_year in empty_legacy_path_years:
                continue
            if target_year == prev_year and prev_season_slug:
                continue
            if target_year == next_year and next_season_slug:
                continue
            
            # Ищем сезон с нужным годом в той же лиге
            # Варианты full_path: kvn/vl-kvn/vl-2009, kvn/vl-kvn/2009 и т.д.
            # Ищем по regex, который ищет год как отдельное число (не часть другого числа)
            # Используем границы слова или начало/конец строки для точного совпадения года
            escaped_league = re.escape(league_slug)
            patterns = [
                f"^kvn/{escaped_league}/.*-{target_year}$",  # kvn/vl-kvn/vl-2009
                f"^kvn/{escaped_league}/{target_year}$",      # kvn/vl-kvn/2009
                f"^kvn/{escaped_league}/.*{target_year}$",     # любой вариант с годом в конце
                f"kvn/{escaped_league}/.*-{target_year}$",     # без ^ в начале (на случай если путь без начального слэша)
                f"kvn/{escaped_league}/{target_year}$",
                f"kvn/{escaped_league}/.*{target_year}$",
            ]
            
            for pattern in patterns:
                seasons = await db.kvn.find(visible_query({
                    "full_path": {"$regex": pattern}
                }, editor), {"slug": 1, "season_data": 1, "full_path": 1}).to_list(10)
                
                # Проверяем каждый найденный сезон, чтобы убедиться, что год совпадает
                for season in seasons:
                    # Проверяем год в season_data
                    s_year = season.get("season_data", {}).get("year", 0)
                    if not s_year:
                        # Если нет в season_data, извлекаем из slug
                        s_year = extract_year_from_slug(season.get("slug", ""))
                    if not s_year:
                        # Если не нашли в slug, пытаемся извлечь из full_path
                        s_year = extract_year_from_slug(season.get("full_path", ""))
                    
                    # Если год совпадает - это наш сезон
                    if s_year == target_year:
                        found_slug = season.get("slug", "")
                        if target_year == prev_year:
                            prev_season_slug = found_slug
                        else:
                            next_season_slug = found_slug
                        break
                
                if (target_year == prev_year and prev_season_slug) or (target_year == next_year and next_season_slug):
                    break
    
    return prev_season_slug, next_season_slug


@router.get("/kvn/jury-stats", response_model=dict)
async def get_kvn_jury_stats(
    league_slug: str = "vl-kvn",
    min_year: Optional[int] = None,
    max_year: Optional[int] = None,
    request: Request = None,
):
    """
    Get jury statistics for KVN seasons.
    Returns aggregated data about all jury members with their game counts and details.
    """
    db = await get_db()
    editor = await editor_can_view_archived(request, get_current_user)
    
    # Get all teams from teams collection (without filtering by team_type)
    all_teams_from_db = await db.teams.find(visible_query(KVN_ONLY, editor), {"slug": 1, "name": 1, "title": 1}).to_list(None)
    team_slug_to_name = {}
    all_team_slugs = set()
    for team in all_teams_from_db:
        slug = team.get("slug", "")
        name = team.get("name") or team.get("title", "")
        if slug:
            all_team_slugs.add(slug)
            team_slug_to_name[slug] = name
    
    # Build query for seasons
    query = {
        "season_data.league_slug": league_slug
    }
    
    # Build year filter
    year_filter = {}
    if min_year is not None:
        year_filter["$gte"] = min_year
    if max_year is not None:
        year_filter["$lte"] = max_year
    
    if year_filter:
        query["season_data.year"] = year_filter
    
    # Get all seasons for the league
    seasons = await db.kvn.find(visible_query(query, editor)).to_list(1000)
    
    # Aggregate jury statistics
    jury_stats = {}  # jury_name -> { games_count, games: [...], years: set(), teams: set() }
    all_years = set()
    
    for season in seasons:
        season_data = season.get("season_data", {})
        year = season_data.get("year", 0)
        season_slug = season.get("slug", "")
        season_name = season.get("name") or season.get("title", "")
        all_years.add(year)
        
        stages = season_data.get("stages", [])
        for stage in stages:
            games = stage.get("games", [])
            for game in games:
                jury = game.get("jury", [])
                game_name = game.get("name", "")
                game_date = game.get("date", "")
                stage_name = stage.get("name", "")
                
                # Get teams from this game
                teams = game.get("teams", [])
                team_slugs = []
                for team in teams:
                    team_slug = team.get("team_slug", "")
                    if team_slug and team_slug in all_team_slugs:
                        team_slugs.append(team_slug)
                
                # Process each jury member
                for jury_member in jury:
                    if not jury_member:
                        continue
                    
                    if jury_member not in jury_stats:
                        jury_stats[jury_member] = {
                            "games_count": 0,
                            "games": [],
                            "years": set(),
                            "teams": set()
                        }
                    
                    jury_stats[jury_member]["games_count"] += 1
                    jury_stats[jury_member]["years"].add(year)
                    for team_slug in team_slugs:
                        jury_stats[jury_member]["teams"].add(team_slug)
                    
                    # Add game details
                    jury_stats[jury_member]["games"].append({
                        "year": year,
                        "season_slug": season_slug,
                        "season_name": season_name,
                        "stage_name": stage_name,
                        "game_name": game_name,
                        "game_date": game_date,
                        "teams": team_slugs
                    })
    
    # Function to get last name (last word) for sorting
    def get_last_name_for_sort(name):
        """Get last name (last word) from full name for sorting"""
        if not name:
            return ""
        parts = name.strip().split()
        if len(parts) > 0:
            return parts[-1].lower()  # Return last word in lowercase for sorting
        return name.lower()
    
    # Convert sets to lists for JSON serialization
    result = {
        "jury_members": [],
        "all_years": sorted(list(all_years)),
        "all_teams": sorted(list(all_team_slugs)),
        "team_names": team_slug_to_name,
        "total_games": sum(stats["games_count"] for stats in jury_stats.values())
    }
    
    for jury_name, stats in jury_stats.items():
        result["jury_members"].append({
            "name": jury_name,
            "games_count": stats["games_count"],
            "years": sorted(list(stats["years"])),
            "teams": sorted(list(stats["teams"])),
            "games": stats["games"]
        })
    
    # Sort jury members by last name (alphabetically)
    result["jury_members"].sort(key=lambda x: get_last_name_for_sort(x["name"]))
    
    return result




# ---------------------------------------------------------------------------
#  KVN CRUD routes
# ---------------------------------------------------------------------------

@router.post("/kvn", response_model=dict)
async def create_kvn(data: KVNCreate, request: Request = None):
    """Create a new KVN page"""
    await check_slug_unique("kvn", data.slug)
    
    db = await get_db()
    
    # Calculate level and full_path based on parent
    level = 0
    full_path = data.slug
    parent = None
    if data.parent_id:
        # For KVN, parent_id is a UUID string, not _id
        # Try to find by 'id' field first, then fallback to _id
        parent = await db.kvn.find_one({"id": data.parent_id})
        if not parent:
            parent = await db.kvn.find_one({"_id": data.parent_id})
        if not parent:
            raise HTTPException(status_code=404, detail="Parent KVN page not found")
        
        parent_level = parent.get("level", 0)
        if parent_level >= 4:
            raise HTTPException(status_code=400, detail="Maximum hierarchy level (4) reached")
        
        level = parent_level + 1
        parent_path = parent.get("full_path", parent.get("slug"))
        full_path = f"{parent_path}/{data.slug}"
    
    if data.page_format == "modules" and data.season_data:
        raise HTTPException(409, "Формат modules конфликтует с данными сезона.")

    kvn = KVN(
        page_format=data.page_format,
        title=data.title,
        slug=data.slug,
        name=data.name,
        season_data=data.season_data or {},
        poster=data.poster,
        description=data.description,
        parent_id=data.parent_id,
        level=level,
        full_path=full_path,
        facts=data.facts or {},
        facts_order=data.facts_order or [],
        social_links=data.social_links or {},
        modules=data.modules,
        tags=data.tags,
        seo=data.seo or {},
        status=data.status,
        team_ids=data.team_ids or [],
        person_ids=data.person_ids or []
    )
    
    result = await create_content("kvn", kvn, data.tags)
    
    # Автоматически добавляем league_slug в season_data, если создается дочерняя страница с родителем "Высшая лига КВН"
    if parent and data.page_format != "modules":
        league_slug = get_league_slug_from_parent(parent)
        if league_slug:
            # Проверяем, есть ли уже season_data в документе
            created_doc = await db.kvn.find_one({"id": result["id"]})
            if created_doc:
                season_data = created_doc.get("season_data", {})
                # Если season_data существует, но нет league_slug - добавляем
                if season_data and not season_data.get("league_slug"):
                    season_data["league_slug"] = league_slug
                    await db.kvn.update_one(
                        {"_id": created_doc["_id"]},
                        {"$set": {"season_data": season_data}}
                    )
                    logger.info(f"Автоматически добавлен league_slug '{league_slug}' в season_data для нового документа KVN")
                # Если season_data не существует, но это сезон (определяем по full_path или slug, содержащему год)
                elif not season_data:
                    # Проверяем, является ли это сезоном (slug или full_path содержит год)

                    year_match = re.search(r'\b(19|20)\d{2}\b', full_path)
                    if year_match:
                        # Создаем базовую структуру season_data с league_slug
                        year = int(year_match.group())
                        season_data = {
                            "league_slug": league_slug,
                            "year": year
                        }
                        await db.kvn.update_one(
                            {"_id": created_doc["_id"]},
                            {"$set": {"season_data": season_data}}
                        )
                        logger.info(f"Автоматически создан season_data с league_slug '{league_slug}' для нового сезона {year}")
    
    # Update parent's child_kvn_ids if parent exists
    if data.parent_id:
        # Find parent by 'id' field (UUID) for KVN
        parent_doc = await db.kvn.find_one({"id": data.parent_id})
        if not parent_doc:
            # Fallback to _id if not found by id
            parent_doc = await db.kvn.find_one({"_id": data.parent_id})
        if parent_doc:
            await db.kvn.update_one(
                {"_id": parent_doc["_id"]},
                {"$addToSet": {"child_kvn_ids": result["id"]}}
            )
    
    # Модель соревнований: если для страницы автоматически создан season_data — завести сезон
    created_page = await db.kvn.find_one({"id": result["id"]})
    if created_page and created_page.get("season_data"):
        await sync_from_kvn_page(db, created_page)

    # ─── Инвалидация кэша ─────────────────────────────────────────────
    cache_service.invalidate_kvn()  # Сбрасываем весь KVN-кэш
    cache_service.invalidate_kvn_children()  # Сбрасываем кэш детей
    cache_service.invalidate_team_lists()  # Команды могут ссылаться на KVN

    from services.homepage_updates import record_saved_page
    if request is not None:
        await record_saved_page(db, "kvn", result["id"], source="admin_create")
    return result


@router.get("/kvn", response_model=dict)
async def list_kvn(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    search: Optional[str] = None,
    status: Optional[ContentStatus] = None,
    include_children: bool = False,
    request: Request = None,
):
    """List KVN pages"""
    db = await get_db()
    query = {}
    
    if search:
        search_pattern = literal_search_pattern(search)
        query["$or"] = [
            {"title": {"$regex": search_pattern, "$options": "i"}},
            {"name": {"$regex": search_pattern, "$options": "i"}},
            {"slug": {"$regex": search_pattern, "$options": "i"}}
        ]
    
    if status:
        query["status"] = status.value
    
    if not include_children:
        query["parent_id"] = None  # Only root pages
    
    editor = await editor_can_view_archived(request, get_current_user)
    query = visible_query(query, editor)
    count = await db.kvn.count_documents(query)
    cursor = db.kvn.find(query, {"_id": 0, "_season_write_claim": 0}).sort("title", 1).skip(skip).limit(limit)
    items = await cursor.to_list(limit)
    
    return {"items": items, "total": count, "skip": skip, "limit": limit}

@router.get("/kvn/by-path/{path:path}", response_model=dict)
async def get_kvn_by_path(path: str, request: Request = None):
    """Get KVN page by full path with children and breadcrumbs"""
    path_clean = path.lstrip("/")
    editor = await editor_can_view_archived(request, get_current_user)
    db = await get_db()

    # ─── Кэш: проверяем ───────────────────────────────────────────────
    cached = cache_service.get_kvn(path_clean) if not editor else None
    if cached is not None:
        doc_id, response = cached
        current = await db.kvn.find_one({"_id": doc_id}, {"status": 1, "page_format": 1, "updated_at": 1})
        require_visible(current, editor, "KVN page not found")
        if is_modules_page(current):
            # Canonical season payloads can be large; only marked pages need
            # their stored season_data checked on a cache hit.
            current = await db.kvn.find_one({"_id": doc_id}, {
                "status": 1, "page_format": 1, "season_data": 1, "updated_at": 1,
            })
            require_visible(current, editor, "KVN page not found")
        await validate_modules_page(db, current)
        if current.get("updated_at") == response.get("updated_at") and current.get("page_format") == response.get("page_format"):
            views_counter.increment("kvn", doc_id)
            return response

    # Try both with and without leading slash
    kvn = await db.kvn.find_one({"full_path": path_clean})
    if not kvn:
        kvn = await db.kvn.find_one({"full_path": f"/{path_clean}"})
    if not kvn:
        kvn = await db.kvn.find_one({"slug": path_clean})
    require_visible(kvn, editor, "KVN page not found")
    await validate_modules_page(db, kvn)
    if is_modules_page(kvn):
        kvn.pop("season_data", None)
    
    # Increment views (батч — без записи в DB)
    views_counter.increment("kvn", kvn["_id"])
    
    # Get children
    section_id = kvn.get("id")
    if section_id:
        children = await db.kvn.find(
            visible_query({"parent_id": section_id}, editor),
            {"_id": 0}
        ).sort("title", 1).to_list(100)
        kvn["children"] = children
    else:
        kvn["children"] = []
    
    # Get breadcrumbs (с кэшем)
    kvn_id = kvn.get("id", "")
    cached_bc = cache_service.get_breadcrumbs(kvn_id) if kvn_id and not editor else None
    if cached_bc is not None:
        breadcrumbs = cached_bc
    else:
        breadcrumbs = []
        if kvn.get("parent_id"):
            current_parent_id = kvn["parent_id"]
            while current_parent_id:
                parent = await db.kvn.find_one(visible_query({"id": current_parent_id}, editor))
                if parent:
                    breadcrumbs.insert(0, {
                        "id": parent.get("id"),
                        "title": parent.get("name") or parent.get("title"),
                        "full_path": parent.get("full_path") or parent.get("slug")
                    })
                    current_parent_id = parent.get("parent_id")
                else:
                    break
        if kvn_id and not editor:
            cache_service.set_breadcrumbs(kvn_id, breadcrumbs)
    
    kvn.pop("_season_write_claim", None)
    kvn["breadcrumbs"] = breadcrumbs
    
    # Автоматически определяем соседние сезоны
    # Пытаемся найти соседние сезоны, даже если season_data отсутствует
    # (можем извлечь год и лигу из slug или full_path)
    prev_season_slug, next_season_slug = ("", "") if is_modules_page(kvn) else await find_adjacent_seasons(db, kvn, editor=editor)
    
    # Обновляем season_data с найденными соседними сезонами
    if kvn.get("season_data"):
        # Всегда обновляем, чтобы исправить неправильные значения и добавить отсутствующие
        if prev_season_slug:
            kvn["season_data"]["prev_season"] = prev_season_slug
        elif not kvn["season_data"].get("prev_season"):
            kvn["season_data"]["prev_season"] = ""
        
        if next_season_slug:
            kvn["season_data"]["next_season"] = next_season_slug
        elif not kvn["season_data"].get("next_season"):
            kvn["season_data"]["next_season"] = ""
    elif prev_season_slug or next_season_slug:
        # Если season_data отсутствует, но мы нашли соседние сезоны, создаем season_data
        kvn["season_data"] = {
            "prev_season": prev_season_slug or "",
            "next_season": next_season_slug or ""
        }

    # Сохранённые вручную ссылки тоже подчиняются публичной видимости.
    # Меняем только ответ, а не данные сезона в БД.
    if not editor and kvn.get("season_data"):
        adjacent_slugs = [kvn["season_data"].get(key) for key in ("prev_season", "next_season")]
        adjacent_slugs = [slug for slug in adjacent_slugs if slug]
        if adjacent_slugs:
            archived = await db.kvn.find({
                "slug": {"$in": adjacent_slugs},
                "status": ContentStatus.ARCHIVED.value,
            }, {"slug": 1}).to_list(None)
            archived_slugs = {season["slug"] for season in archived}
            for key in ("prev_season", "next_season"):
                if kvn["season_data"].get(key) in archived_slugs:
                    kvn["season_data"][key] = ""
    
    # Shared read-only DTO; HTML reuses it without the route view counter.
    team_data = await load_season_team_data(db, kvn.get("season_data") or {}, editor=editor)

    # Добавляем данные команд в ответ
    kvn["team_data"] = team_data
    protocol_ids = await load_public_protocol_ids(db, kvn)
    if protocol_ids:
        kvn["protocol_game_ids"] = protocol_ids
    kvn["team_data_version"] = datetime.now(timezone.utc).isoformat()
    
    # Ссылки в тексте: актуальные адреса, на отсутствующие страницы — текстом
    await LinkResolver.resolve_document(kvn, ("modules", "facts", "season_data", "jury_cards"))

    # Remove MongoDB _id from response (в кэше храним отдельно — для счётчика просмотров)
    doc_id = kvn.pop("_id", None)

    # ─── Кэш: сохраняем ──────────────────────────────────────────────
    if not editor:
        cache_service.set_kvn(path_clean, (doc_id, kvn))

    return kvn


@router.get("/kvn/{parent_slug}/seasons-nav", response_model=dict)
async def get_kvn_seasons_nav(parent_slug: str, request: Request = None):
    """Годы и ссылки для навигации без текстов и протоколов всех сезонов."""
    db = await get_db()
    parent = await db.kvn.find_one(
        {"slug": parent_slug}, {"_id": 0, "id": 1, "title": 1, "status": 1},
    )
    editor = await editor_can_view_archived(request, get_current_user)
    require_visible(parent, editor, "Parent KVN page not found")

    cache_key = ("seasons-nav", parent_slug)
    cached = cache_service.get_kvn_children(cache_key) if not editor else None
    if cached is not None:
        return cached

    parent_id = parent.get("id")
    children = await db.kvn.find(
        visible_query({"parent_id": parent_id, "season_data": {"$type": "object"}}, editor),
        {"_id": 0, "id": 1, "slug": 1, "full_path": 1, "season_data.year": 1},
    ).to_list(None) if parent_id else []
    items = []
    for child in children:
        slug = child.get("slug") or ""
        try:
            year = int((child.get("season_data") or {}).get("year") or 0)
        except (TypeError, ValueError):
            year = 0
        if not year:
            match = re.search(r"\d{4}", slug)
            year = int(match.group()) if match else 0
        if year:
            items.append({
                "id": child.get("id") or slug, "slug": slug,
                "full_path": child.get("full_path"), "year": year,
            })
    items.sort(key=lambda season: season["year"])
    result = {"items": items, "total": len(items), "parent": parent.get("title")}
    if not editor:
        cache_service.set_kvn_children(cache_key, result)
    return result


@router.get("/kvn/{parent_slug}/children", response_model=dict)
async def get_kvn_children(parent_slug: str, request: Request = None):
    """Get children of a KVN page"""
    db = await get_db()
    parent = await db.kvn.find_one({"slug": parent_slug})
    editor = await editor_can_view_archived(request, get_current_user)
    require_visible(parent, editor, "Parent KVN page not found")

    # Only public responses belong in the shared cache.
    cached = cache_service.get_kvn_children(parent_slug) if not editor else None
    if cached is not None:
        return cached
    
    parent_id = parent.get("id")
    children = await db.kvn.find(
        visible_query({"parent_id": parent_id}, editor),
        {"_id": 0}
    ).sort("title", 1).to_list(100)
    
    result = {"items": children, "total": len(children), "parent": parent.get("title")}
    if not editor:
        cache_service.set_kvn_children(parent_slug, result)
    return result


@router.get("/kvn/{id_or_slug}", response_model=dict)
async def get_kvn(id_or_slug: str, raw: bool = Query(False, description="без обработки ссылок (для админки)"), request: Request = None):
    """Get KVN page by ID or slug"""
    editor = await editor_can_view_archived(request, get_current_user)
    kvn = await get_by_id_or_slug("kvn", id_or_slug, "KVN page not found", editor=editor)
    await validate_modules_page(await get_db(), kvn)
    if is_modules_page(kvn):
        kvn.pop("season_data", None)
    if not raw:
        await LinkResolver.resolve_document(kvn, ("modules", "facts", "season_data", "jury_cards"))
    kvn.pop("_season_write_claim", None)
    return kvn


@router.get("/kvn-hierarchy", response_model=dict)
async def get_kvn_hierarchy(
    status: Optional[ContentStatus] = None,
    request: Request = None,
):
    """Get all KVN pages with hierarchy for admin panel"""
    db = await get_db()
    
    query = {}
    if status:
        query["status"] = status.value
    
    editor = await editor_can_view_archived(request, get_current_user)
    query = visible_query(query, editor)
    # We need _id to update records without 'id' field, so don't exclude it
    all_kvn = await db.kvn.find(query).sort([("level", 1), ("title", 1)]).to_list(1000)
    
    # Generate 'id' field for records that don't have it (for backward compatibility)

    records_to_update = []
    for k in all_kvn:
        if not k.get('id'):
            # Generate UUID and save it to database
            new_id = str(uuid.uuid4())
            k["id"] = new_id
            records_to_update.append((k["_id"], new_id))
    
    # Batch update records without 'id' field
    if records_to_update:
        from pymongo import UpdateMany
        bulk_ops = [UpdateMany({"_id": doc_id}, {"$set": {"id": new_id}}) for doc_id, new_id in records_to_update]
        if bulk_ops:
            await db.kvn.bulk_write(bulk_ops)
    
    # Remove _id from response (keep only 'id' field)
    for k in all_kvn:
        if "_id" in k:
            del k["_id"]
    
    kvn_by_id = {}
    for k in all_kvn:
        kvn_id = k.get('id')
        if kvn_id:  # Only add to dict if id exists
            kvn_by_id[kvn_id] = k
    
    root_kvn = []
    
    for kvn in all_kvn:
        kvn['children'] = []
        parent_id = kvn.get('parent_id')
        
        if not parent_id:
            root_kvn.append(kvn)
        else:
            parent = kvn_by_id.get(parent_id)
            if parent:
                if 'children' not in parent:
                    parent['children'] = []
                parent['children'].append(kvn)
    
    return {"items": root_kvn, "total": len(all_kvn)}


@router.put("/kvn/{id}", response_model=dict)
async def update_kvn(id: str, data: KVNUpdate, request: Request = None):
    """Update KVN page"""
    try:
        db = await get_db()
    except Exception as e:
        logger.error(f"Error getting database connection: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Database connection error: {str(e)}")
    
    # For KVN, try to find by 'id' field (UUID) first, then by _id
    kvn = await db.kvn.find_one({"id": id})
    if not kvn:
        kvn = await db.kvn.find_one({"_id": id})
    
    if not kvn:
        raise HTTPException(status_code=404, detail="KVN page not found")

    if kvn.get('_season_write_claim'):
        raise HTTPException(409, 'Проекции сезона ещё обновляются. Повторите их восстановление.')
    season = await db.seasons.find_one({'page_collection': 'kvn', 'page_id': str(kvn['_id'])})
    if is_modules_page(kvn) and 'page_format' in data.model_fields_set and data.page_format is None:
        raise HTTPException(409, 'Смена формата modules требует отдельного преобразования.')
    marked = is_modules_page(kvn) or data.page_format == 'modules'
    if marked:
        if season is not None or kvn.get('season_data') or data.season_data:
            raise HTTPException(409, 'Формат modules конфликтует с каноническим сезоном.')
    versioned_season_write = data.season_data is not None and not marked
    if versioned_season_write:
        if not {'expected_updated_at', 'expected_season_updated_at'} <= data.model_fields_set:
            raise HTTPException(409, 'Нужны версии страницы и канонического сезона. Обновите страницу.')
        if (not version_matches(kvn, data.expected_updated_at)
                or (season is not None and not version_matches(season, data.expected_season_updated_at))
                or (season is None and data.expected_season_updated_at is not None)):
            raise HTTPException(409, 'Страница или сезон уже изменены. Обновите страницу.')
    elif 'expected_updated_at' in data.model_fields_set and not version_matches(kvn, data.expected_updated_at):
        raise HTTPException(409, 'Страница уже изменена. Обновите страницу.')

    # Get the actual _id for update operations
    kvn_id = kvn["_id"]
    
    update_data = {}
    if data.page_format is not None:
        update_data["page_format"] = data.page_format
    
    if data.title is not None:
        update_data["title"] = data.title
    if data.slug is not None:
        await check_slug_unique("kvn", data.slug, exclude_id=id)
        update_data["slug"] = data.slug
        if data.parent_id is None:
            old_path = (kvn.get('full_path') or '').rstrip('/')
            prefix = old_path.rsplit('/', 1)[0] if '/' in old_path else ''
            update_data['full_path'] = f'{prefix}/{data.slug}' if prefix else data.slug
    if data.name is not None:
        update_data["name"] = data.name
    if data.poster is not None:
        if isinstance(data.poster, dict) and not data.poster.get('url'):
            update_data["poster"] = None
        else:
            update_data["poster"] = data.poster.model_dump() if hasattr(data.poster, 'model_dump') else data.poster
    if data.description is not None:
        update_data["description"] = data.description
    if data.parent_id is not None:
        update_data["parent_id"] = data.parent_id
        if data.parent_id:
            # Find parent by 'id' field (UUID) first, then by _id
            parent = await db.kvn.find_one({"id": data.parent_id})
            if not parent:
                parent = await db.kvn.find_one({"_id": data.parent_id})
            if parent:
                parent_level = parent.get("level", 0)
                if parent_level >= 4:
                    raise HTTPException(status_code=400, detail="Maximum hierarchy level (4) reached")
                update_data["level"] = parent_level + 1
                parent_path = parent.get("full_path", parent.get("slug"))
                current_slug = data.slug or kvn.get("slug")
                update_data["full_path"] = f"{parent_path}/{current_slug}"
        else:
            current_slug = data.slug or kvn.get("slug")
            update_data["level"] = 0
            update_data["full_path"] = current_slug
    if data.facts is not None:
        update_data["facts"] = data.facts
    if getattr(data, "facts_order", None) is not None:
        update_data["facts_order"] = data.facts_order
    if data.social_links is not None:
        update_data["social_links"] = data.social_links.model_dump() if hasattr(data.social_links, 'model_dump') else data.social_links
    if data.modules is not None:
        update_data["modules"] = [
            m.model_dump() if hasattr(m, 'model_dump') else (m if isinstance(m, dict) else {})
            for m in data.modules
        ]
    if data.tags is not None:
        update_data["tags"] = data.tags
    if data.seo is not None:
        update_data["seo"] = data.seo.model_dump() if hasattr(data.seo, 'model_dump') else data.seo
    if data.status is not None:
        update_data["status"] = data.status.value if hasattr(data.status, 'value') else data.status
    if data.team_ids is not None:
        update_data["team_ids"] = data.team_ids
    if data.person_ids is not None:
        update_data["person_ids"] = data.person_ids
    if data.related_kvn_ids is not None:
        update_data["related_kvn_ids"] = data.related_kvn_ids
    if data.jury_cards is not None:
        update_data["jury_cards"] = data.jury_cards
    if data.old_urls is not None:
        update_data['old_urls'] = data.old_urls

    update_data = clean_editorial_fields(update_data)
    home_projection_ready = True
    if season is not None or versioned_season_write:
        if season is None:
            league = _league_slug_from_path(update_data.get('full_path', kvn.get('full_path', '')))
            tournament = await ensure_kvn_tournament(db, league) if league else None
            if not tournament:
                raise HTTPException(422, 'Для сезона нужна страница лиги КВН')
            season = legacy_to_season({**kvn, **update_data, 'season_data': data.season_data}, tournament, await load_team_lookup(db))
            expected_season = None
        else:
            expected_season = data.expected_season_updated_at if versioned_season_write else season.get('updated_at')
            if versioned_season_write:
                season = apply_editor_update(season, data.season_data, await load_team_lookup(db))
        # Page metadata never reconstructs the competition body from a legacy snapshot.
        for page_key, season_key in (('title', 'title'), ('slug', 'slug'), ('status', 'status'), ('full_path', 'page_path')):
            if page_key in update_data:
                season[season_key] = update_data[page_key]
        if 'full_path' in update_data:
            league = _league_slug_from_path(update_data['full_path'])
            tournament = await ensure_kvn_tournament(db, league) if league else None
            if not tournament:
                raise HTTPException(422, 'Сезон должен оставаться внутри лиги КВН')
            season.update(tournament_id=tournament['_id'], tournament_slug=tournament['slug'])
        home_saved_season = await save_season(db, season, write_page=True, expected_updated_at=expected_season,
                          expected_page_updated_at=data.expected_updated_at if 'expected_updated_at' in data.model_fields_set else kvn.get('updated_at'),
                          page_patch=update_data)
        home_projection_ready = home_saved_season.get("projection_status") in (None, "ready")
    else:
        update_data['updated_at'] = next_version(kvn.get('updated_at'))
        result = await db.kvn.update_one(
            {'_id': kvn_id, '_season_write_claim': {'$exists': False}, **version_filter(kvn)},
            {'$set': update_data, **({'$unset': {'season_data': ''}} if marked else {})})
        if not result.matched_count:
            raise HTTPException(409, 'Страница изменилась во время сохранения. Обновите страницу.')
    if request is not None and home_projection_ready:
        from services.homepage_updates import record_saved_page
        await record_saved_page(db, "kvn", str(kvn["_id"]), kvn, source="admin_kvn")
    if data.tags is not None:
        await tag_service.sync_tags(data.tags)

    # Return updated document, converting ObjectIds to strings
    try:
        updated = await db.kvn.find_one({"_id": kvn_id}, {"_id": 0})
        if updated:
            updated.pop("_season_write_claim", None)
            updated = convert_objectids_to_strings(updated)

        # ─── Инвалидация кэша ─────────────────────────────────────────
        cache_service.invalidate_kvn()
        cache_service.invalidate_kvn_children()
        cache_service.breadcrumbs.clear()

        return updated
    except Exception as e:
        logger.error(f"Error returning updated document for KVN {id}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error retrieving updated document: {str(e)}")


@router.delete("/kvn/{id}")
async def delete_kvn(id: str):
    """Delete KVN page"""
    db = await get_db()

    # For KVN, try to find by 'id' field (UUID) first, then by _id
    kvn = await db.kvn.find_one({"id": id})
    if not kvn:
        kvn = await db.kvn.find_one({"_id": id})
    
    if not kvn:
        raise HTTPException(status_code=404, detail="KVN page not found")

    if kvn.get('_season_write_claim'):
        raise HTTPException(409, 'Сначала восстановите проекции сезона')
    await delete_season_for_page(db, str(kvn['_id']))

    # Get the actual _id for deletion
    kvn_id = kvn["_id"]
    kvn_uuid = kvn.get("id")  # UUID field

    if kvn.get("child_kvn_ids"):
        raise HTTPException(status_code=400, detail="Cannot delete KVN page with children. Delete children first.")

    # Update parent's child_kvn_ids if parent exists
    if kvn.get("parent_id"):
        parent_id = kvn["parent_id"]
        # Find parent by 'id' field (UUID) first, then by _id
        parent = await db.kvn.find_one({"id": parent_id})
        if not parent:
            parent = await db.kvn.find_one({"_id": parent_id})
        
        if parent:
            # Use the UUID for removing from child_kvn_ids
            child_id_to_remove = kvn_uuid if kvn_uuid else str(kvn_id)
            await db.kvn.update_one(
                {"_id": parent["_id"]},
                {"$pull": {"child_kvn_ids": child_id_to_remove}}
            )
    
    # Delete using the actual _id from the found document
    # Note: person_ids and team_ids are stored in the document itself,
    # so they will be deleted automatically when the document is deleted
    result = await db.kvn.delete_one({"_id": kvn_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="KVN page not found")


    # ─── Инвалидация кэша ─────────────────────────────────────────────
    cache_service.invalidate_kvn()
    cache_service.invalidate_kvn_children()
    cache_service.breadcrumbs.clear()

    return {"success": True}
