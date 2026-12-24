"""Private Telegram chats with one shared editorial queue. The CMS owns revisions and publication."""
import asyncio
import json
import re
import secrets
import sys
import time

import httpx
from fastapi import HTTPException

from services import review_claims, telegram_pairing
from services import telegram_editorial as editor
from services.editorial_imports import now_iso
from services.source_registry import source_for_url, canonical_url
from services.telegram_jobs import SETTINGS, SOURCES, authorized, candidates, later
from utils.database import get_db, close_db


class TransportError(Exception):
    def __init__(self, delay=5):
        super().__init__("Telegram is temporarily unavailable")
        self.delay = delay


class BlockedChat(Exception):
    """The recipient does not currently permit messages from this bot."""


class MissingCard(Exception):
    """Telegram can lose the original message if the owner deletes it."""


class Telegram:
    def __init__(self, client, token):
        self.client, self.token = client, token

    async def __call__(self, method, **payload):
        try:
            response = await self.client.post("https://api.telegram.org/bot" + self.token + "/" + method,
                                              json=payload, timeout=35)
            data = response.json()
            if response.status_code == 200 and data.get("ok"):
                return data["result"]
            if method == "editMessageText" and "message is not modified" in data.get("description", ""):
                return None
            if method == "editMessageText" and response.status_code == 400 and any(
                    problem in data.get("description","") for problem in ("message to edit not found", "message can't be edited")):
                raise MissingCard()
            if method == "answerCallbackQuery" and response.status_code == 400:
                return None
            if response.status_code == 403 and method in ("sendMessage", "editMessageText"):
                raise BlockedChat()
            delay = int(data.get("parameters", {}).get("retry_after", 5))
        except (httpx.HTTPError, ValueError, TypeError, AttributeError, KeyError):
            delay = 5
        # Never include a request URL, token or response contents in logs.
        raise TransportError(min(3600, max(2, delay)))


def button(text, nonce, action):
    return {"text": text, "callback_data": "n." + nonce + "." + action}


def render(item, mode, nonce, actor):
    source = canonical_url(item["source"]["url"])
    origin = source_for_url(source)
    if origin.id != item["source_id"]:
        raise ValueError("Mismatched source")
    title = item["payload"]["title"]
    body = editor.body_text(item)
    if not (1 <= len(title) <= 180 and 1 <= len(body) <= 1450):
        raise ValueError("Edited outside the bot. Review in the CMS.")
    label = {"main": "На проверке", "preview": "Так будет на сайте",
             "reject": "Отклонить эту новость?", "editing": "Жду правку"}[mode]
    text = f"{label} · {origin.name}\n\n{title}\n\n{body}"
    if mode == "preview":
        text += "\n\nПосле подтверждения новость сразу появится на humorpedia."
    claim = review_claims.active(item)
    if not claim:
        keys = [[button("Взять в работу", nonce, "claim")]]
    elif claim["actor"] != actor:
        text += "\n\nВ работе у " + claim["name"][:80]
        keys = []
    elif mode == "main":
        text += "\n\nВы взяли заметку в работу. Через час бездействия она вернётся в очередь."
        keys = [[button("Опубликовать", nonce, "preview")],
                [button("Заголовок", nonce, "title"), button("Изменить текст", nonce, "body")],
                [button("Отклонить", nonce, "reject"), button("Освободить", nonce, "release")]]
    elif mode == "preview":
        keys = [[button("Подтвердить публикацию", nonce, "publish")],
                [button("Вернуться к правке", nonce, "back")]]
    elif mode == "editing":
        keys = [[button("Отменить правку", nonce, "back")]]
    else:
        keys = [[button("Да, отклонить", nonce, "discard"), button("Назад", nonce, "back")]]
    keys.append([{"text": "Открыть источник", "url": source}])
    return text, keys


def final_message(item):
    if item["status"] == "accepted":
        slug = item["published"]["slug"]
        if not re.fullmatch(r"[a-z0-9]+(?:[-_][a-z0-9]+)*", slug):
            raise ValueError("Bad URL")
        url = "https://humorpedia.ru/news/" + slug
        return "Опубликовано\n\n" + item["payload"]["title"] + "\n" + url, [[{"text":"Открыть на сайте","url":url}]]
    if item["status"] == "rejected":
        return "Отклонено\n\n" + item["payload"]["title"], []
    return "Материал изменился. Проверьте его в редакционной очереди на сайте.", []


class Desk:
    def __init__(self, db, config, send, *, secondary=False):
        self.db, self.send = db, send
        self.chat, self.actor = config["owner"], config["actor"]
        self.bot = config["bot"]
        self.initial_offset = config.get("offset", 0)
        # Existing message IDs stay valid for the owner. The other private chat has
        # its own Telegram message numbers, callback nonces and reply prompts.
        self.secondary = secondary
        self.cards = db.telegram_news_peer_cards if secondary else db.telegram_news_cards
        self.state = db.telegram_news_state

    async def peer_desk(self):
        state = await self.state.find_one({"_id": SETTINGS, "bot": self.bot, "owner": self.chat})
        peer = (state or {}).get("peer") or {}
        chat = peer.get("chat")
        if not isinstance(chat, int) or isinstance(chat, bool) or chat <= 0 or not await telegram_pairing.eligible(self.db, state):
            return None
        peer_desk = Desk(self.db, {"owner": chat, "actor": peer["actor"], "bot": self.bot},
                         self.send, secondary=True)
        peer_desk.since = ""  # Include still-open drafts created before enrollment.
        return peer_desk

    async def permitted(self):
        if not self.secondary:
            return await authorized(self.db, self.actor)
        state = await self.state.find_one({"_id": SETTINGS, "bot": self.bot,
                                           "peer.chat": self.chat, "peer.actor": self.actor})
        return await telegram_pairing.eligible(self.db, state)

    async def setup(self):
        if not await self.permitted() and not await self.peer_desk():
            raise ValueError("Inactive editor")
        await self.state.update_one({"_id": SETTINGS}, {"$setOnInsert":{
            "actor": self.actor, "owner": self.chat, "bot": self.bot, "since": now_iso(), "offset": self.initial_offset}},
            upsert=True)
        row = await self.state.find_one({"_id": SETTINGS})
        if (row["actor"], row["owner"], row["bot"]) != (self.actor, self.chat, self.bot):
            raise ValueError("Binding mismatch")
        self.since = row["since"]
        return row

    async def tell(self, text, **extra):
        return await self.send("sendMessage", chat_id=self.chat, text=text,
                               link_preview_options={"is_disabled":True}, **extra)

    async def card(self, item, mode="main", *, new=False):
        key = item["_id"]
        current = await self.cards.find_one({"_id":key})
        nonce = secrets.token_urlsafe(15)
        if item["status"] != "pending":
            text, keys = final_message(item)
            mode = "closed"
        else:
            text, keys = render(item, mode, nonce, self.actor)
        args = dict(text=text, reply_markup={"inline_keyboard": keys})
        if new or not current or not current.get("message"):
            result = await self.tell(**args)
            mid = result["message_id"]
        else:
            mid = current["message"]
            try:
                await self.send("editMessageText", chat_id=self.chat, message_id=mid,
                                link_preview_options={"is_disabled":True}, **args)
            except MissingCard:
                mid = (await self.tell(**args))["message_id"]
        # Every rendered button is bound to the private message and one visible revision.
        await self.cards.replace_one({"_id":key},{"_id":key,"nonce":nonce,"message":mid,
            "revision":item["revision"], "claim_id": (review_claims.active(item) or {}).get("id"),
            "mode":mode,"updated_at":now_iso()},upsert=True)

    async def deliver(self):
        if not await self.permitted():
            return
        if not self.secondary:
            stalled = await self.db.telegram_news_jobs.find_one({"state":"paused","notified":{"$ne":True}})
            if stalled:
                await self.tell("Не удалось подготовить одну из заметок. Проверьте Codex на ПК и отправьте /retry для повторной попытки.")
                await self.db.telegram_news_jobs.update_one({"_id":stalled["_id"],"state":"paused"},{"$set":{"notified":True}})
        # Reflect decisions and actual ownership changes before sending the backlog.
        rows = await self.cards.find({"mode":{"$in":["main","preview","reject","editing"]}}).to_list(None)
        if rows:
            by_id = {row["_id"]: row for row in rows}
            async for item in self.db.editorial_imports.find({"_id": {"$in": list(by_id)}}):
                row = by_id[item["_id"]]
                if item["status"] == "publishing":
                    continue
                if (item["revision"] != row["revision"] or item["status"] != "pending"
                        or "claim_id" not in row
                        or row["claim_id"] != (review_claims.active(item) or {}).get("id")):
                    await self.refresh(item)
                    break
        query = {**candidates(self.since), "telegram_draft": True}
        async for item in self.db.editorial_imports.find(query).sort("created_at", 1):
            if not await self.cards.find_one({"_id": item["_id"]}):
                try:
                    await self.card(item)
                except ValueError:
                    await self.cards.insert_one({"_id":item["_id"],"mode":"external"})
                    await self.tell("Одну заметку нужно проверить в админке сайта.")
                return

    async def refresh(self,item):
        try:
            await self.card(item)
        except ValueError:
            await self.cards.update_one({"_id":item["_id"]},{"$set":{"mode":"external"},"$unset":{"nonce":""}})
            await self.tell("Обновлённую заметку нужно проверить в админке сайта.")

    async def current(self, row, *, taking=False):
        item = await self.db.editorial_imports.find_one({"_id":row["_id"],"kind":"news",
            "telegram_draft":True,"source_id":{"$in":list(SOURCES)}})
        if not item or item["status"]!="pending" or item["revision"]!=row["revision"]:
            if item:
                await self.refresh(item)
            await self.tell("Карточка устарела. Решение не применено.")
            return None
        claim = review_claims.active(item)
        if taking and not claim:
            return item
        if not claim or claim['actor'] != self.actor or row.get('claim_id') != claim['id']:
            await self.refresh(item)
            await self.tell("Заметка в работе у " + claim["name"][:80] if claim else "Сначала возьмите заметку в работу.")
            return None
        return item

    async def click(self, callback, message):
        match = re.fullmatch(r"n\.([A-Za-z0-9_-]{20})\.([a-z]+)",callback.get("data",""))
        if not match:
            return
        nonce, op = match.groups()
        row = await self.cards.find_one({"nonce":nonce,"message":message["message_id"]})
        allowed = {"main":{"claim","release","preview","title","body","reject"}, "preview":{"publish","back"},
                   "reject":{"discard","back"}, "editing":{"back"}}
        if not row or op not in allowed.get(row["mode"], set()):
            await self.tell("Используйте кнопки последней версии карточки.")
            return
        if op=="publish":
            interrupted = await self.db.editorial_imports.find_one({"_id":row["_id"],"status":"publishing",
                "kind":"news","telegram_draft":True,"revision":row["revision"],"source_id":{"$in":list(SOURCES)}})
            if interrupted:
                if (interrupted.get("lease_until") or "") >= now_iso():
                    await self.tell("Публикация уже началась. Если ответ не придёт, повторите подтверждение через пять минут.")
                    return
                if not row.get("claim_id"):
                    await self.tell("Завершите публикацию в редакционной очереди на сайте.")
                    return
                result = await editor.publish(self.db,row["_id"],row["revision"],self.actor, claim_id=row["claim_id"])
                await self.card(result)
                return
        item = await self.current(row, taking=op == "claim")
        if not item:
            return
        args = self.db, item["_id"], row["revision"], self.actor
        if op == "claim":
            await self.card(await review_claims.claim(*args))
            return
        if op == "release":
            await self.card(await review_claims.release(*args, claim_id=row["claim_id"]))
            return
        if op not in ("publish","discard"):
            item = await review_claims.touch(*args, claim_id=row["claim_id"])
        if op in ("title","body"):
            question = "Введите новый заголовок до 180 знаков." if op=="title" else "Пришлите новый текст целиком, до 1450 знаков."
            await self.card(item,"editing")
            prompt = await self.tell(question+"\n\n"+item["payload"]["title"]+"\nОтветьте именно на это сообщение. Для отмены нажмите «Отменить правку».",
                                     reply_markup={"force_reply":True,"selective":True})
            await self.cards.update_one({"_id":item["_id"],"mode":"editing"},
                {"$set":{"prompt":prompt["message_id"],"field":op,"until":later(3600)}})
        elif op in ("publish","discard"):
            operation = editor.publish if op=="publish" else editor.reject
            result = await operation(*args,claim_id=row["claim_id"])
            await self.card(result)
        else:
            await self.card(item, "main" if op=="back" else op)

    async def incoming(self, update):
        callback = update.get("callback_query")
        message = (callback.get("message") if callback else update.get("message")) or {}
        sender = (callback or message).get("from",{})
        chat = message.get("chat",{})
        private = (chat.get("type") == "private" and chat.get("id") == sender.get("id")
                   and not sender.get("is_bot") and not message.get("forward_origin")
                   and not message.get("via_bot"))
        if not self.secondary and private and chat.get("id") != self.chat:
            join = re.fullmatch(r"/start join_([A-Za-z0-9_-]{43})", (message.get("text") or "").strip())
            if join and not callback:
                ok = await telegram_pairing.redeem(self.db, self.bot, chat["id"], join[1])
                text = ("Telegram подключён. Пришлю все заметки, которые ещё ждут решения. Нажмите «Взять в работу», чтобы начать."
                        if ok else "Ссылка недействительна. Проверьте подключение в своей учётной записи на сайте.")
                await self.send("sendMessage", chat_id=chat["id"], text=text)
                return
            peer = await self.peer_desk()
            if peer and peer.chat == chat.get("id"):
                return await peer.incoming(update)
        permitted = private and chat.get("id") == self.chat and await self.permitted()
        if callback:
            await self.send("answerCallbackQuery",callback_query_id=callback["id"],
                            **({} if permitted else {"text":"Нет доступа"}))
        if not permitted:
            return
        try:
            if callback:
                await self.click(callback,message)
                return
            text = (message.get("text") or "").strip()
            if text in ("/start","/help"):
                await self.tell("Нажмите «Взять в работу». Другой редактор увидит, что вы заняты этой заметкой. «Освободить» или час бездействия вернут её в очередь. Перед публикацией я покажу финальный текст.\n/queue — открыть следующую заметку.")
            elif text=="/retry" and not self.secondary:
                result = await self.db.telegram_news_jobs.update_many({"state":"paused"},
                    {"$set":{"state":"waiting","attempts":0,"recovery_attempts":0,"next":now_iso()},"$unset":{"notified":""}})
                await self.tell(f"Возвращено на подготовку при следующем запуске ПК — {result.modified_count}.")
            elif text=="/queue":
                item = await self.db.editorial_imports.find_one({**candidates(self.since),
                        "telegram_draft":True, "$or":[{"review_claim":{"$exists":False}},
                        {"review_claim.until":{"$lte":now_iso()}}, {"review_claim.actor":self.actor}]},
                        sort=[("created_at",1)])
                if item:
                    await self.card(item,new=True)
                else:
                    await self.tell("Нет новых заметок на проверку.")
            elif text.startswith("/"):
                await self.tell("Для работы с новостью используйте кнопки под карточкой или команду /queue.")
            elif text:
                reply = (message.get("reply_to_message") or {}).get("message_id")
                row = await self.cards.find_one({"mode":"editing","prompt":reply,"until":{"$gt":now_iso()}}) if reply else None
                if not row:
                    await self.tell("Откройте карточку и выберите правку. Изменения принимаются только ответом на запрос.")
                    return
                item = await self.current(row)
                if item:
                    saved = await editor.revise(self.db,row["_id"],row["revision"],row["field"],text,self.actor,claim_id=row["claim_id"])
                    await self.card(saved)
        except HTTPException as exc:
            if exc.status_code==409:
                await self.tell("Материал изменился или уже обработан. Откройте /queue для сверки.")
            elif exc.status_code==422:
                await self.tell("Проверьте длину и содержание правки. Заметка должна быть самостоятельным текстом без HTML и внешних ссылок.")
            else:
                await self.tell("Действие не выполнено. Проверьте состояние материала в админке.")
        except ValueError:
            await self.tell("Не удалось обработать правку. Проверьте текст или откройте /queue.")


async def run_loop(db, config, api):
    desk=Desk(db,config,api)
    me=await api("getMe")
    if me["id"]!=desk.bot or (await api("getWebhookInfo")).get("url"):
        raise ValueError("Unexpected bot or webhook")
    state=await desk.setup()
    if me.get("username") and state.get("bot_username") != me["username"]:
        await desk.state.update_one({"_id": SETTINGS, "bot": desk.bot}, {"$set": {"bot_username": me["username"]}})
    if not state.get("welcomed") and await desk.permitted():
        await desk.tell("Чат редактора подключён. Буду присылать новые заметки после ежедневного сбора. Публикация только после вашего подтверждения.")
        await desk.state.update_one({"_id":SETTINGS},{"$set":{"welcomed":True}})
    offset=state["offset"]
    next_delivery=0
    until=time.monotonic()+1800
    while time.monotonic()<until:
        try:
            if time.monotonic()>=next_delivery:
                for recipient in (desk, await desk.peer_desk()):
                    if recipient is None:
                        continue
                    try:
                        await recipient.deliver()
                    except BlockedChat:
                        continue
                next_delivery=time.monotonic()+10
            updates=await api("getUpdates",offset=offset,timeout=10,allowed_updates=["message","callback_query"])
            for update in updates:
                try:
                    await desk.incoming(update)
                except BlockedChat:
                    pass
                offset=update["update_id"]+1
                await desk.state.update_one({"_id":SETTINGS},{"$set":{"offset":offset}})
        except TransportError as exc:
            await asyncio.sleep(exc.delay)


async def main():
    # Hold this lock in the actual reader inside the one application container.
    # Restarting a Docker CLI must never launch a second long-poller.
    import fcntl
    import logging
    import os
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).disabled = True
    fd = os.open("/tmp/hp-private-news-reader.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        return
    config=json.loads(sys.stdin.buffer.readline(8192))
    db=await get_db()
    if db.name!="humorpedia" or not all(type(config[k]) is int and config[k]>0 for k in ("bot","owner")):
        raise ValueError("Unexpected deployment or identity")
    try:
        async with httpx.AsyncClient(trust_env=False,follow_redirects=False) as client:
            await run_loop(db,config,Telegram(client,config["token"]))
    finally:
        await close_db()
        os.close(fd)


if __name__=="__main__":
    try:
        asyncio.run(main())
    except Exception as error:
        print("Telegram desk stopped:",type(error).__name__,file=sys.stderr)
        sys.exit(1)
