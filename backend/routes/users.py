"""User management routes"""
from fastapi import APIRouter, HTTPException, Query, Request, Depends
from typing import Optional
from datetime import datetime, timezone

from models.user import UserAdminUpdate
from utils.database import get_db
from utils.auth import require_admin
from utils.search import literal_search_pattern

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=dict, dependencies=[Depends(require_admin)])
async def list_users(
    request: Request,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    role: Optional[str] = None,
    search: Optional[str] = None,
    banned: Optional[bool] = None
):
    """List users (admin only)"""
    
    db = await get_db()
    
    query = {}
    if role:
        query["role"] = role
    if search:
        search_pattern = literal_search_pattern(search)
        query["$or"] = [
            {"username": {"$regex": search_pattern, "$options": "i"}},
            {"email": {"$regex": search_pattern, "$options": "i"}}
        ]
    if banned is not None:
        query["banned"] = banned
    
    total = await db.users.count_documents(query)
    cursor = db.users.find(
        query,
        {"password_hash": 0}  # Exclude password
    ).skip(skip).limit(limit).sort("created_at", -1)
    items = await cursor.to_list(limit)
    
    return {
        "items": items,
        "total": total,
        "skip": skip,
        "limit": limit
    }


@router.get("/{user_id}", response_model=dict, dependencies=[Depends(require_admin)])
async def get_user(user_id: str, request: Request):
    """Get user by ID (admin only)"""
    
    db = await get_db()
    user = await db.users.find_one({"_id": user_id}, {"password_hash": 0})
    
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    
    return user


@router.put("/{user_id}", response_model=dict, dependencies=[Depends(require_admin)])
async def admin_update_user(user_id: str, data: UserAdminUpdate, request: Request):
    """Update user (admin only)"""
    
    db = await get_db()
    
    user = await db.users.find_one({"_id": user_id})
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    
    update_data = {k: v for k, v in data.model_dump().items() if v is not None}
    update_data["updated_at"] = datetime.now(timezone.utc).isoformat()
    
    await db.users.update_one({"_id": user_id}, {"$set": update_data})
    
    return {"id": user_id, "updated": True}


@router.post("/{user_id}/ban", response_model=dict, dependencies=[Depends(require_admin)])
async def ban_user(user_id: str, request: Request):
    """Ban user (admin only)"""
    
    db = await get_db()
    
    result = await db.users.update_one(
        {"_id": user_id},
        {"$set": {"banned": True, "updated_at": datetime.now(timezone.utc).isoformat()}}
    )
    
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    
    return {"id": user_id, "banned": True}


@router.post("/{user_id}/unban", response_model=dict, dependencies=[Depends(require_admin)])
async def unban_user(user_id: str, request: Request):
    """Unban user (admin only)"""
    
    db = await get_db()
    
    result = await db.users.update_one(
        {"_id": user_id},
        {"$set": {"banned": False, "updated_at": datetime.now(timezone.utc).isoformat()}}
    )
    
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    
    return {"id": user_id, "banned": False}


@router.delete("/{user_id}", response_model=dict, dependencies=[Depends(require_admin)])
async def delete_user(user_id: str, request: Request):
    """Delete user (admin only)"""
    
    db = await get_db()
    
    result = await db.users.delete_one({"_id": user_id})
    
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    
    return {"id": user_id, "deleted": True}
