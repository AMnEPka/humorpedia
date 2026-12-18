"""One-time binding from a trusted private terminal on the operator's computer."""
import argparse
import getpass
import json
from pathlib import Path
import re
import secrets
import sys
import warnings

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "scripts/release"))
from daily_publish import Server

UNITS = ("humorpedia-news.service", "humorpedia-news.timer")
PAIR = r'''
from pathlib import Path
import json,os,re,secrets,subprocess as sp,sys,time,urllib.request
os.umask(0o077)
req=json.load(sys.stdin)
site=Path('/opt/humorpedia')
conf=Path('/etc/humorpedia-news/connection.json')
def check(ok,code):
    if not ok:
        print(json.dumps({'status':code}),flush=True)
        raise SystemExit(0)
def call(method,**params):
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kw):return None
    http=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    url="https://api.telegram.org/bot"+req['token']+'/'+method
    try:
        r=urllib.request.Request(url,json.dumps(params).encode(),{'Content-Type':'application/json'})
        with http.open(r,timeout=26) as response:data=json.load(response)
    except Exception:
        check(False,'telegram')
    check(data.get('ok'),'telegram')
    return data['result']
check(os.getuid()==0 and (site/'ops/release.json').is_file(),'host')
check(conf.parent.resolve()==conf.parent and not conf.is_symlink() and not conf.exists(),'already')
check(sp.run(['systemctl','is-enabled','--quiet','humorpedia-news.timer']).returncode==0,'service')
check(re.fullmatch(r'[0-9]{4,18}:[A-Za-z0-9_-]{24,128}',req['token']),'telegram')
verify="""import asyncio,sys,json
from utils.database import get_db
from utils.auth import EDITOR_ROLES,is_active_staff
email=json.load(sys.stdin)
async def lookup():
    db=await get_db()
    if db.name!='humorpedia':
        return
    staff=await db.users.find_one({'email':email},{'role':1,'banned':1,'active':1})
    if is_active_staff(staff) and staff['role'] in EDITOR_ROLES:
        print('ACTOR:'+str(staff['_id']))
asyncio.run(lookup())
"""
resp=sp.run(['docker','compose','exec','-T','-w','/release/backend','backend','python','-B','-c',verify],
            input=json.dumps(req['email']).encode(),cwd=site,capture_output=True,timeout=30)
actors=[x[6:] for x in resp.stdout.decode().splitlines() if x.startswith('ACTOR:')]
check(resp.returncode==0 and len(actors)==1 and actors[0],'editor')
bot=call('getMe')
check(not call('getWebhookInfo').get('url'),'webhook')
if req['action']=='validate':
    print(json.dumps({'status':'ready','username':bot['username'],'bot':bot['id']}))
    raise SystemExit(0)
check(req['action']=='pair' and req['bot']==bot['id'],'telegram')
until=time.monotonic()+240
offset=0
while time.monotonic()<until:
    updates=call('getUpdates',offset=offset,allowed_updates=['message','callback_query'],timeout=15)
    for row in updates:
        offset=row['update_id']+1
        m=row.get('message',{})
        sender=m.get('from',{})
        chat=m.get('chat',{})
        if (chat.get('type')!='private' or sender.get('is_bot') or not sender.get('id')
                or sender['id']!=chat.get('id') or m.get('forward_origin') or m.get('via_bot')):
            continue
        text=m.get('text','').strip()
        if not secrets.compare_digest(text.encode(),('/start '+req['code']).encode()):
            continue
        record={'owner':sender['id'],'bot':bot['id'],'token':req['token'],'actor':actors[0],'offset':offset}
        conf.parent.mkdir(mode=0o700,exist_ok=True)
        check(conf.parent.stat().st_uid==0 and not conf.parent.stat().st_mode&0o077,'permissions')
        raw=(json.dumps(record)+'\n').encode()
        temp=conf.parent/('.pending-'+secrets.token_hex(12))
        try:
            with temp.open('xb') as f:
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            os.link(temp,conf)
        finally:
            temp.unlink(missing_ok=True)
        print(json.dumps({'status':'paired','online':(site/'code/backend/services/telegram_news.py').is_file()}))
        raise SystemExit(0)
check(False,'timeout')
'''

INSTALL = r'''
import subprocess as sp,json,sys,os,tempfile
from pathlib import Path
assert __debug__ and os.getuid()==0 and Path('/opt/humorpedia/ops/release.json').is_file()
base=Path('/etc/systemd/system')
files=json.load(sys.stdin)
assert set(files)=={'humorpedia-news.service','humorpedia-news.timer'}
for name,txt in files.items():
    p=base/name
    if p.is_symlink() or (p.exists() and p.read_text()!=txt):
        raise ValueError('Another unit already exists')
for name,txt in files.items():
    p=base/name
    if not p.exists():
        with p.open('x') as f:f.write(txt)
        os.chmod(p,0o644)
sp.run(['systemd-analyze','verify',*(str(base/k) for k in files)],check=True)
sp.run(['systemctl','daemon-reload'],check=True)
sp.run(['systemctl','enable','--now','humorpedia-news.timer'],check=True)
sp.run(['systemctl','is-active','--quiet','humorpedia-news.timer'],check=True)
print(json.dumps({'status':'installed','paired':Path('/etc/humorpedia-news/connection.json').exists()}))
'''

ERRORS = {
    "already": "На сервере уже настроена привязка. Замена отключена.",
    "service": "Сначала установите серверную службу.",
    "telegram": "Проверьте токен и доступ сервера к Telegram.",
    "webhook": "Этот бот уже использует webhook. Нужен отдельный новый бот.",
    "editor": "Проверьте адрес действующей учётной записи администратора или редактора.",
    "timeout": "Время привязки истекло. Запустите подключение ещё раз.",
}


def remote(code, data):
    # SSH command line contains constant source only. No token in argv, env, disk or log on the PC.
    server = Server(ROOT, False)
    raw = server.run(["python3","-IB","-c",code], json.dumps(data).encode())
    result = json.loads(raw)
    if result.get("status") not in {"ready","paired","installed"}:
        raise ValueError(ERRORS.get(result.get("status"),"Привязка остановлена, проверьте сервер."))
    return result


def connect():
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise ValueError("Откройте подключение в личном окне консоли.")
    print("Для отдельного бота, созданного через @BotFather. Пароль сайта не нужен.")
    email = input("Email редактора на humorpedia: ").strip().lower()
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        token = getpass.getpass("Токен нового бота (ввод скрыт): ").strip()
    if not re.fullmatch(r"[0-9]{4,18}:[A-Za-z0-9_-]{24,128}",token) or "@" not in email:
        raise ValueError("Проверьте формат почты и токена.")
    private = {"email":email, "token":token}
    identity = remote(PAIR,dict(private,action="validate"))
    username = identity["username"]
    if not re.fullmatch(r"[a-zA-Z0-9_]{5,40}",username):
        raise ValueError("Не удалось проверить имя бота.")
    code=secrets.token_urlsafe(12)
    print("В течение 4 минут откройте ссылку в своём Telegram и нажмите «Запустить».")
    print(f"https://t.me/{username}?start={code}")
    print(f"Или отправьте боту @{username} личное сообщение /start {code}")
    print("Не пересылайте ссылку. Она даёт право подтверждать публикации.")
    response=remote(PAIR,dict(private,action="pair",bot=identity["bot"],code=code))
    print("Привязка сохранена. " + ("Бот поздоровается в течение минуты." if response["online"]
          else "Бот включится после утреннего обновления сайта."))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install-units",action="store_true")
    options=parser.parse_args()
    try:
        if options.install_units:
            print(remote(INSTALL,{n:(HERE/n).read_text(encoding="utf8") for n in UNITS}))
        else:
            connect()
    except (KeyboardInterrupt, EOFError):
        print("Ввод прерван.")
        sys.exit(1)
    except ValueError as exc:
        print(str(exc) if str(exc) in ERRORS.values() or str(exc).startswith(("Откройте","Проверьте формат"))
              else "Проверьте параметры подключения.")
        sys.exit(1)
    except Exception:
        print("Подключение прервано. Проверьте доступ к серверу и состояние службы.")
        sys.exit(1)
