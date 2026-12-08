"""Sections/Projects API routes - hierarchical content structure"""
from fastapi import APIRouter, HTTPException, Query, Request, Response, Depends
from utils.auth import get_current_user, require_editor_on_write
from services.content_visibility import editor_can_view_archived, require_visible, visible_query
from typing import Optional, List
from datetime import datetime, timezone

from models.section import Section, SectionCreate, SectionUpdate, SectionTree
from models.base import ContentStatus
from services.editorial_colors import clean_editorial_fields
from utils.database import get_db
from utils.search import literal_search_pattern
from services.tags import tag_service
from services.public_design_shell import load_section_navigation

router = APIRouter(prefix="/sections", tags=["sections"], dependencies=[Depends(require_editor_on_write)])


async def build_full_path(parent_id: Optional[str], slug: str, db) -> tuple[str, int]:
    """
    Build full path and calculate level for a section based on parent.
    Returns: (full_path, level)
    """
    if not parent_id:
        return f"/{slug}", 0
    
    parent = await db.sections.find_one({"_id": parent_id})
    if not parent:
        raise HTTPException(status_code=404, detail="Parent section not found")
    
    parent_path = parent.get("full_path", "")
    parent_level = parent.get("level", 0)
    
    return f"{parent_path}/{slug}", parent_level + 1


async def update_children_paths(section_id: str, new_path: str, db):
    """
    Recursively update full_path for all children when parent path changes.
    """
    children = await db.sections.find({"parent_id": section_id}).to_list(1000)
    
    for child in children:
        child_slug = child["slug"]
        child_full_path = f"{new_path}/{child_slug}"
        
        await db.sections.update_one(
            {"_id": child["_id"]},
            {"$set": {"full_path": child_full_path, "parent_path": new_path}}
        )
        
        # Recursively update grandchildren
        await update_children_paths(child["_id"], child_full_path, db)


async def check_circular_reference(section_id: str, new_parent_id: Optional[str], db) -> bool:
    """
    Check if setting new_parent_id would create a circular reference.
    Returns True if circular, False if safe.
    """
    if not new_parent_id:
        return False
    
    if section_id == new_parent_id:
        return True
    
    # Traverse up the parent chain
    current_id = new_parent_id
    visited = set()
    
    while current_id:
        if current_id in visited:
            return True  # Circular reference detected
        
        if current_id == section_id:
            return True  # Would create a loop
        
        visited.add(current_id)
        parent = await db.sections.find_one({"_id": current_id})
        
        if not parent:
            break
        
        current_id = parent.get("parent_id")
    
    return False


@router.post("", response_model=dict, include_in_schema=False)
@router.post("/", response_model=dict)
async def create_section(data: SectionCreate, request: Request):
    """Create a new section"""
    db = await get_db()
    
    # Check slug uniqueness at the same level
    if data.parent_id:
        existing = await db.sections.find_one({
            "slug": data.slug,
            "parent_id": data.parent_id
        })
    else:
        existing = await db.sections.find_one({
            "slug": data.slug,
            "parent_id": None
        })
    
    if existing:
        raise HTTPException(
            status_code=400,
            detail="Section with this slug already exists at this level"
        )
    
    # Build full path
    full_path, level = await build_full_path(data.parent_id, data.slug, db)
    
    # Get parent path for breadcrumbs
    parent_path = None
    if data.parent_id:
        parent = await db.sections.find_one({"_id": data.parent_id})
        parent_path = parent.get("full_path") if parent else None
    
    # Create section
    section = Section(
        title=data.title,
        slug=data.slug,
        full_path=full_path,
        description=data.description,
        cover_image=data.cover_image,
        parent_id=data.parent_id,
        parent_path=parent_path,
        level=level,
        order=data.order,
        in_main_menu=data.in_main_menu,
        menu_title=data.menu_title,
        modules=data.modules,
        child_types=data.child_types,
        show_children_list=data.show_children_list,
        seo=data.seo or {},
        tags=data.tags,
        status=data.status
    )
    
    doc = clean_editorial_fields(section.model_dump(by_alias=True))
    doc["created_at"] = doc["created_at"].isoformat()
    doc["updated_at"] = doc["updated_at"].isoformat()
    
    # Sync tags
    if data.tags:
        await tag_service.sync_tags(data.tags)
    
    await db.sections.insert_one(doc)
    
    return {"id": doc["_id"], "slug": doc["slug"], "full_path": full_path}


@router.get("", response_model=dict, include_in_schema=False)
@router.get("/", response_model=dict)
async def list_sections(
    request: Request,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    parent_id: Optional[str] = None,
    level: Optional[int] = None,
    status: Optional[ContentStatus] = None,
    in_main_menu: Optional[bool] = None,
    search: Optional[str] = None
):
    """List sections with pagination and filters"""
    db = await get_db()
    
    query = {}
    
    if parent_id is not None:
        if parent_id == "null" or parent_id == "":
            query["parent_id"] = None
        else:
            query["parent_id"] = parent_id
    
    if level is not None:
        query["level"] = level
    
    if status:
        query["status"] = status.value
    
    if in_main_menu is not None:
        query["in_main_menu"] = in_main_menu
    
    if search:
        search_pattern = literal_search_pattern(search)
        query["$or"] = [
            {"title": {"$regex": search_pattern, "$options": "i"}},
            {"description": {"$regex": search_pattern, "$options": "i"}}
        ]
    
    editor = await editor_can_view_archived(request, get_current_user)
    query = visible_query(query, editor)
    total = await db.sections.count_documents(query)
    cursor = db.sections.find(query, {"modules": 0}).skip(skip).limit(limit).sort("order", 1)
    items = await cursor.to_list(limit)
    
    return {
        "items": items,
        "total": total,
        "skip": skip,
        "limit": limit
    }


@router.get("/tree", response_model=List[SectionTree])
async def get_sections_tree(request: Request, status: Optional[ContentStatus] = None):
    """Get hierarchical tree of all sections"""
    db = await get_db()
    
    query = {}
    if status:
        query["status"] = status.value
    
    editor = await editor_can_view_archived(request, get_current_user)
    query = visible_query(query, editor)
    # Get all sections
    all_sections = await db.sections.find(query).sort("order", 1).to_list(1000)
    
    # Build tree structure
    sections_map = {}
    root_sections = []
    
    # First pass: create map
    for section in all_sections:
        section_tree = SectionTree(
            id=section["_id"],
            title=section["title"],
            slug=section["slug"],
            full_path=section["full_path"],
            level=section["level"],
            order=section.get("order", 0),
            status=section["status"],
            in_main_menu=section.get("in_main_menu", False),
            children=[]
        )
        sections_map[section["_id"]] = section_tree
        
        if not section.get("parent_id"):
            root_sections.append(section_tree)
    
    # Second pass: build hierarchy
    for section in all_sections:
        parent_id = section.get("parent_id")
        if parent_id and parent_id in sections_map:
            sections_map[parent_id].children.append(sections_map[section["_id"]])
    
    return root_sections


@router.get("/navigation/main")
async def get_main_menu_sections(response: Response):
    response.headers["Cache-Control"] = "no-store"
    links = await load_section_navigation(await get_db())
    return {"items": [{"name": label, "href": path} for label, path in links]}


@router.get("/{id_or_slug}", response_model=dict)
async def get_section(id_or_slug: str, request: Request, increment_views: bool = True):
    """Get section by ID, slug, or full path"""
    db = await get_db()
    
    # Try to find by ID, slug, or full_path
    section = await db.sections.find_one({"_id": id_or_slug})
    if not section:
        section = await db.sections.find_one({"slug": id_or_slug})
    if not section:
        section = await db.sections.find_one({"full_path": f"/{id_or_slug}"})
    if not section:
        section = await db.sections.find_one({"full_path": id_or_slug})
    
    editor = await editor_can_view_archived(request, get_current_user)
    require_visible(section, editor, "Section not found")

    # Increment views (батч)
    if increment_views:
        from services.views_counter import views_counter
        views_counter.increment("sections", section["_id"])
    
    # Get children count
    children_count = await db.sections.count_documents(visible_query({"parent_id": section["_id"]}, editor))
    section["children_count"] = children_count
    
    # Get breadcrumbs
    breadcrumbs = []
    if section.get("parent_id"):
        current_parent_id = section["parent_id"]
        while current_parent_id:
            parent = await db.sections.find_one(visible_query({"_id": current_parent_id}, editor))
            if parent:
                breadcrumbs.insert(0, {
                    "id": parent["_id"],
                    "title": parent["title"],
                    "full_path": parent["full_path"]
                })
                current_parent_id = parent.get("parent_id")
            else:
                break
    
    section["breadcrumbs"] = breadcrumbs
    
    return section


@router.get("/{section_id}/children", response_model=dict)
async def get_section_children(
    section_id: str,
    request: Request,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    status: Optional[ContentStatus] = None
):
    """Get all direct children of a section"""
    db = await get_db()
    
    # Verify parent exists
    parent = await db.sections.find_one({"_id": section_id})
    editor = await editor_can_view_archived(request, get_current_user)
    require_visible(parent, editor, "Section not found")
    
    query = {"parent_id": section_id}
    if status:
        query["status"] = status.value
    query = visible_query(query, editor)
    
    total = await db.sections.count_documents(query)
    cursor = db.sections.find(query, {"modules": 0}).skip(skip).limit(limit).sort("order", 1)
    items = await cursor.to_list(limit)
    
    return {
        "items": items,
        "total": total,
        "skip": skip,
        "limit": limit,
        "parent": {
            "id": parent["_id"],
            "title": parent["title"],
            "full_path": parent["full_path"]
        }
    }


@router.put("/{id}", response_model=dict)
async def update_section(id: str, data: SectionUpdate, request: Request):
    """Update section"""
    db = await get_db()
    
    # Check if section exists
    section = await db.sections.find_one({"_id": id})
    if not section:
        raise HTTPException(status_code=404, detail="Section not found")
    
    update_data = {k: v for k, v in data.model_dump().items() if v is not None}
    update_data["updated_at"] = datetime.now(timezone.utc).isoformat()
    
    # Check for circular reference if parent_id is being changed
    if "parent_id" in update_data:
        is_circular = await check_circular_reference(id, update_data["parent_id"], db)
        if is_circular:
            raise HTTPException(
                status_code=400,
                detail="Cannot set parent: would create circular reference"
            )
        
        # Rebuild full path if parent or slug changed
        new_slug = update_data.get("slug", section["slug"])
        new_parent_id = update_data.get("parent_id")
        
        new_full_path, new_level = await build_full_path(new_parent_id, new_slug, db)
        update_data["full_path"] = new_full_path
        update_data["level"] = new_level
        
        # Update parent_path
        if new_parent_id:
            parent = await db.sections.find_one({"_id": new_parent_id})
            update_data["parent_path"] = parent.get("full_path") if parent else None
        else:
            update_data["parent_path"] = None
        
        # Update all children paths
        await update_children_paths(id, new_full_path, db)
    
    elif "slug" in update_data:
        # Just slug changed, rebuild path
        new_slug = update_data["slug"]
        parent_id = section.get("parent_id")
        
        new_full_path, new_level = await build_full_path(parent_id, new_slug, db)
        update_data["full_path"] = new_full_path
        update_data["level"] = new_level
        
        # Update children paths
        await update_children_paths(id, new_full_path, db)
    
    # Sync tags
    if data.tags:
        await tag_service.sync_tags(data.tags)
    
    result = await db.sections.update_one({"_id": id}, {"$set": clean_editorial_fields(update_data)})
    
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Section not found")
    
    return {"id": id, "updated": True}


@router.delete("/{id}")
async def delete_section(id: str, request: Request, cascade: bool = Query(False)):
    """
    Delete section. 
    If cascade=True, deletes all children recursively.
    If cascade=False and section has children, returns error.
    """
    db = await get_db()
    
    # Check if section exists
    section = await db.sections.find_one({"_id": id})
    if not section:
        raise HTTPException(status_code=404, detail="Section not found")
    
    # Check for children
    children_count = await db.sections.count_documents({"parent_id": id})
    
    if children_count > 0 and not cascade:
        raise HTTPException(
            status_code=400,
            detail=f"Section has {children_count} children. Use cascade=true to delete all."
        )
    
    if cascade and children_count > 0:
        # Recursively delete all children
        children = await db.sections.find({"parent_id": id}).to_list(1000)
        for child in children:
            await delete_section(child["_id"], request, cascade=True)
    
    # Delete the section
    result = await db.sections.delete_one({"_id": id})
    
    return {"id": id, "deleted": True, "cascaded": cascade}


@router.get("/path/{path:path}", response_model=dict)
async def get_section_by_path(path: str, request: Request):
    """Get section or KVN page by full path (e.g., /kvn/vysshaya-liga/2005)"""
    db = await get_db()
    
    # Normalize path - try both with and without leading slash
    path_with_slash = f"/{path}" if not path.startswith("/") else path
    path_without_slash = path.lstrip("/")
    
    # First try sections (both path formats)
    section = await db.sections.find_one({"full_path": path_with_slash})
    if not section:
        section = await db.sections.find_one({"full_path": path_without_slash})
    collection_name = "sections"
    
    # If not found, try KVN pages (both path formats and slug)
    if not section:
        section = await db.kvn.find_one({"full_path": path_with_slash})
        collection_name = "kvn"
    if not section:
        section = await db.kvn.find_one({"full_path": path_without_slash})
        collection_name = "kvn"
    # Also try by slug for root KVN pages
    if not section:
        section = await db.kvn.find_one({"slug": path_without_slash})
        collection_name = "kvn"
    
    editor = await editor_can_view_archived(request, get_current_user)
    require_visible(section, editor, "Section or KVN page not found")
    
    # Increment views (батч)
    from services.views_counter import views_counter
    views_counter.increment(collection_name, section["_id"])
    
    # Get children count
    # For KVN, parent_id references the 'id' field, not '_id'
    if collection_name == "kvn":
        section_id = section.get("id")
        children_count = await db.kvn.count_documents(visible_query({"parent_id": section_id}, editor)) if section_id else 0
    else:
        children_count = await db[collection_name].count_documents(visible_query({"parent_id": section["_id"]}, editor))
    section["children_count"] = children_count
    
    # Get breadcrumbs
    breadcrumbs = []
    if section.get("parent_id"):
        current_parent_id = section["parent_id"]
        while current_parent_id:
            parent = await db[collection_name].find_one(visible_query({"id": current_parent_id}, editor))
            if not parent:
                # Try by _id if id didn't work
                parent = await db[collection_name].find_one(visible_query({"_id": current_parent_id}, editor))
            if parent:
                breadcrumbs.insert(0, {
                    "id": parent.get("id") or str(parent["_id"]),
                    "title": parent.get("name") or parent.get("title"),
                    "full_path": parent.get("full_path") or parent.get("slug")
                })
                current_parent_id = parent.get("parent_id")
            else:
                break
    
    section["breadcrumbs"] = breadcrumbs
    
    # For KVN pages, get children by parent_id
    if collection_name == "kvn":
        section_id = section.get("id")
        if section_id:
            children = await db.kvn.find(
                visible_query({"parent_id": section_id}, editor),
                {"_id": 0}
            ).sort("title", 1).to_list(100)
            section["children"] = children
    
    return section
