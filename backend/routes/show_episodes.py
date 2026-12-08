"""Public archives and a staff-only whole-episode draft review queue."""
from fastapi import APIRouter, Depends, Query

from models.show_episode import ArchiveKey, EpisodeBatch, EpisodeEdit, PublishEpisode
from services import show_episodes as service
from utils.auth import require_editor
from utils.database import get_db

router = APIRouter(prefix='/show-episodes', tags=['show-episodes'])


@router.get('/archives/{archive_key}')
async def archive(archive_key: ArchiveKey, search: str = Query('', max_length=200),
                  skip: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100)):
    return await service.public_archive(await get_db(), archive_key, search, skip, limit)


@router.get('/episodes/{episode_id}')
async def episode(episode_id: str):
    return await service.get_public_episode(await get_db(), episode_id)


@router.get('/drafts', dependencies=[Depends(require_editor)])
async def drafts(archive_key: ArchiveKey | None = None, skip: int = Query(0, ge=0),
                 limit: int = Query(50, ge=1, le=100)):
    return await service.list_drafts(await get_db(), archive_key, skip, limit)


@router.post('/drafts/import', dependencies=[Depends(require_editor)])
async def import_drafts(data: EpisodeBatch, user: dict = Depends(require_editor)):
    return await service.import_drafts(await get_db(), data, user)


@router.put('/drafts/{episode_id}', dependencies=[Depends(require_editor)])
async def edit_draft(episode_id: str, data: EpisodeEdit, user: dict = Depends(require_editor)):
    return await service.edit_draft(await get_db(), episode_id, data, user)


@router.post('/drafts/{episode_id}/publish', dependencies=[Depends(require_editor)])
async def publish_draft(episode_id: str, data: PublishEpisode, user: dict = Depends(require_editor)):
    return await service.publish_draft(await get_db(), episode_id, data, user)


@router.post('/drafts/{episode_id}/reconstructions/{question_id}/confirm', dependencies=[Depends(require_editor)])
async def confirm_reconstruction(episode_id: str, question_id: str, data: PublishEpisode,
                                 user: dict = Depends(require_editor)):
    return await service.confirm_reconstruction(await get_db(), episode_id, question_id, data, user)
