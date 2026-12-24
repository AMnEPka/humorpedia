"""The authenticated administrator may only pair their own pre-authorized account."""
from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import JSONResponse

from services import telegram_pairing
from services.telegram_jobs import SETTINGS
from utils.auth import require_admin, require_editor
from utils.database import get_db

router = APIRouter(prefix='/telegram')


@router.get('/status')
async def pairing_status(response: Response, user: dict = Depends(require_editor)):
    response.headers['Cache-Control'] = 'private, no-store'
    db = await get_db()
    state = await db.telegram_news_state.find_one({'_id': SETTINGS, 'peer.actor': str(user['_id'])})
    if not await telegram_pairing.eligible(db, state):
        return {'available': False}
    return {'available': True, 'connected': bool(state['peer'].get('chat'))}


@router.post('/pairing')
async def new_link(user: dict = Depends(require_admin)):
    link = await telegram_pairing.issue(await get_db(), str(user['_id']))
    if not link:
        raise HTTPException(409, 'Подключение недоступно или Telegram уже привязан.')
    return JSONResponse(link, headers={'Cache-Control': 'private, no-store'})
