"""Install immutable server tools. Run stage rehearsal before installing the identical bundle."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

import daily_publish as pack

ROOT = Path(__file__).resolve().parents[2]
FILES = ("daily_release.py", "daily_switch.py", "daily_receive.py", "daily_publish.py",
         "backup_consistency.py","server_backup.py","server_source.py","server_run.py","server_content.py","editorial_queue.py")
UNITS = ("humorpedia-morning@.service","humorpedia-morning-prepare.timer",
         "humorpedia-morning-audit.timer","humorpedia-morning-verify.timer","10-morning.conf")

BOOT = r"""
from pathlib import Path
from types import SimpleNamespace
from datetime import datetime, timezone
import hashlib,json,os,sys,subprocess as sp,tempfile,shutil
os.umask(0o077)
require = lambda ok,why: None if ok else (_ for _ in ()).throw(RuntimeError(why))
sha=lambda b:hashlib.sha256(b).hexdigest()
files={n:sha(t.encode()) for n,t in programs.items()}
ident=sha(json.dumps(files,sort_keys=True).encode())
root=Path('/usr/local/lib/humorpedia-morning')
base=Path('/var/lib/humorpedia-daily-release')
require(Path(server_site).is_dir() and base.resolve()==base and os.getuid()==0,'Unexpected host')
root.mkdir(exist_ok=True,mode=0o700)
require(root.resolve()==root and root.stat().st_uid==0 and not root.stat().st_mode&0o022,'Unsafe installation')
dest=root/ident
if not dest.exists():
 with tempfile.TemporaryDirectory(dir=root) as td:
  folder=Path(td)
  for name,body in programs.items():
   require(Path(name).name==name,'Unexpected filename')
   if name.endswith('.py'):compile(body,name,'exec')
   (folder/name).write_text(body,encoding='utf8')
  folder.rename(dest)
require(dest.resolve()==dest and all(sha((dest/n).read_bytes())==d for n,d in files.items()),'Bundle differs')
sys.path.insert(0,str(dest))
import daily_release as gate,daily_publish as pack,daily_switch as switch,server_run as r,server_source as src
from server_content import write_new,canonical
gate.private_directory(dest)
site=Path(server_site)
def cmd(*args,**options):
 return sp.run(list(map(str,args)),check=True,capture_output=True,timeout=300,**options).stdout
def point(target):
 temp=root/('pending-'+str(os.getpid()))
 os.symlink(target,temp)
 os.replace(temp,root/'current')
def proof_ok(proof):
 require(proof['files']==files and proof['status']=='tested-and-restored' and proof['before']==proof['after']
         and proof['candidate']!=proof['before'] and proof['data_verified'],'Wrong proof')
def inventory(work):
 live=switch.Switch(None,site,work,url).inventory()
 return {k:live[k] for k in ('git','release','backend_files','frontend_manifest','gateway_sha256','analytics_sha256','health','ready')}
def state(work,head,phase):
 metadata=work/head/'metadata.json'
 return json.loads(cmd('python3','-B',dest/'daily_switch.py','--site',site,'--work-dir',work,
                         '--public-url',url,'--metadata',metadata,phase))
def integrity():
 program='''import asyncio,json
from utils.database import get_db
async def check():
 db=await get_db()
 assert db.name=='hp_release_test_20261207_r2'
 h=await db.command({"dbHash":1,"collections":["people","teams","kvn","seasons","games","memberships","participations","articles","shows","news","quizzes"]})
 print(json.dumps(h['collections'],sort_keys=True))
asyncio.run(check())'''
 raw=cmd('docker','compose','exec','-T','-w','/release/backend','backend','python','-B','-',cwd=site,input=program.encode())
 require('news' in json.loads(raw.splitlines()[-1]),'Missing news coverage')
 return sha(raw.splitlines()[-1]+cmd('curl','-fsS','--max-time','15',url+'/media/imported/images/kvn-team/soyuz.png'))

def rehearse():
 require(site==Path(pack.STAGE_SITE) and url=='https://77.105.139.231','Not the test VPS')
 work=base/('check-'+ident[:14])
 require(not work.exists(),'Rehearsal already attempted, inspect before retrying')
 work.mkdir(mode=0o700)
 for n in ['queue','incoming']:(work/n).mkdir(mode=0o700)
 r.WORK=work
 original=inventory(work)
 data=integrity()
 head=gate.github('/git/ref/heads/main')['object']['sha']
 require(head==expected and original['git']==backup['git'],'Live version changed')
 frontend,ci=src.public_build(head)
 live=switch.Switch(None,site,work,url).inventory()
 previous={k:(site/'build'/k).read_bytes() for k in [*live['frontend_manifest']['files'],pack.MANIFEST]}
 backend={n:(site/'code'/n).read_bytes().replace(b'\r\n',b'\n') for n in live['backend_files']}
 require({k:sha(v) for k,v in backend.items()}==backend_sha,'Rehearsal requires identical verified backend')
 meta,package=src.prepare_bytes(live,backend,backend,frontend,previous,ci)
 # On a tools-only update the site already serves these exact bytes. Exercise
 # a real manifest change and rollback on the pinned test site only.
 probe=None
 if original['release']==meta['release']:
  require(head!=original['git'] and site==Path(pack.STAGE_SITE),'Need a distinct test baseline')
  probe='assets/rehearsal-'+ident[:16]+'.txt'
  require(probe not in previous and probe not in frontend,'Existing test asset')
  frontend[probe]=b'rehearsal\n'
  hashes={k:sha(v) for k,v in frontend.items() if k!=pack.MANIFEST}
  frontend[pack.MANIFEST]=canonical({'schema_version':1,'files':hashes,'release_id':pack.canonical(hashes)})
  meta['release']=pack.verified_build(frontend)['release_id']
  package=pack.pack_bytes({**backend,**{'build/'+k:v for k,v in frontend.items()}})
  meta.update(package_sha=sha(package),package_bytes=len(package))
  switch.validate_metadata(meta)
 require(original['release']!=meta['release'],'No real release change for test')
 r.deliver(meta,package,backup)
 args=SimpleNamespace(site=site,work_dir=work,public_url=url,base_git=None,phase='run')
 switched=False
 try:
  r.rehearse_or_activate(args,head)
  switched=True
  require(state(work,head,'state')['release']==meta['release'],'Candidate did not activate')
  if probe:
   require(all((site/d/probe).read_bytes()==frontend[probe] for d in ('build','web-build')),
           'Test asset was not installed')
  require(integrity()==data,'Test data changed')
 finally:
  if switched or json.loads((site/'ops/release.json').read_bytes())['git']==head:
   restored=state(work,head,'rollback')
   require(restored['restored_git']==original['git'],'Wrong rollback target')
 after=inventory(work)
 require(after==original and integrity()==data,'Rollback or data integrity mismatch')
 if probe:
  require(all(not (site/d/probe).exists() for d in ('build','web-build')),'Test asset remains')
 proof={'files':files,'status':'tested-and-restored','before':original['release'],'after':after['release'],
        'candidate':meta['release'],'git':head,'source':original['git'],'data_verified':True,'probe':probe,
        'utc':datetime.now(timezone.utc).isoformat()}
 proof_ok(proof)
 write_new(dest/'rehearsal.json',canonical(proof))
 print('PROOF '+json.dumps(proof),flush=True)

def install():
 require(site==r.PRODUCTION and url==r.URL,'Not production')
 proof_ok(proof)
 write_new(dest/'rehearsal.json',canonical(proof))
 r.attest_programs()
 current=inventory(base)
 r.live_check(current['git'])
 require(current['git']==proof['git'],'Main changed after rehearsal')
 r.audit()
 checked=r.morning('prepare')
 require(checked['status']=='unchanged','Expected service-only installation')
 path=Path('/etc/systemd/system')
 timers=sorted(n for n in files if n.endswith('.timer'))
 destinations={n:(path/'humorpedia-daily-release.service.d'/n if n.endswith('.conf') else path/n)
               for n in files if n.endswith(('.service','.conf','.timer'))}
 current_link=root/'current'
 previous=os.readlink(current_link) if current_link.is_symlink() else None
 if previous:
  require((root/previous).resolve().parent==root,'Unsafe previous bundle')
 for n,fn in destinations.items():
  if fn.exists():
   require(not fn.is_symlink() and previous and fn.read_bytes()==(root/previous/n).read_bytes(),'Unmanaged service file')
 old_timers=[t for t in timers if sp.run(['systemctl','is-enabled','--quiet',t]).returncode==0]
 journal={'previous':previous,'bundle':ident,'original_timers':old_timers,'files':list(destinations)}
 write_new(dest/'previous.json',canonical(journal))
 try:
  point(ident)
  for n,fn in destinations.items():
   fn.parent.mkdir(mode=0o755,exist_ok=True)
   switch.put(fn,(dest/n).read_bytes(),0o644)
  cmd('systemctl','daemon-reload')
  cmd('systemd-analyze','verify','humorpedia-daily-release.service',
      'humorpedia-morning@prepare.service',*timers)
  cmd('systemctl','enable','--now',*timers)
  cmd('systemctl','is-active','humorpedia-daily-release.timer')
  for t in timers:cmd('systemctl','is-active',t)
  require(b'server_run.py activate' in cmd('systemctl','show','humorpedia-daily-release.service','-p','ExecStart'),
          'Missing release override')
  require(inventory(base)==current,'Application changed while installing services')
 except BaseException:
  for t in set(timers)-set(old_timers):sp.run(['systemctl','disable','--now',t],capture_output=True)
  if previous:point(previous)
  elif current_link.is_symlink():current_link.unlink()
  for n,fn in destinations.items():
   if previous:switch.put(fn,(root/previous/n).read_bytes(),0o644)
   elif fn.is_file() and sha(fn.read_bytes())==files[n]:fn.unlink()
  cmd('systemctl','daemon-reload')
  raise
 print('INSTALLED',ident,current['git'])
 print(cmd('systemctl','list-timers','--all','--no-pager','humorpedia-*').decode()[:1600])

try:
 with gate.release_lock(base):
  if mode=='rehearse':rehearse()
  elif mode=='install':install()
  else:raise ValueError('Unknown command')
except Exception as e:
 import traceback
 print('FAIL',type(e).__name__,str(e)[:330],[(Path(x.filename).name,x.lineno) for x in traceback.extract_tb(e.__traceback__)[-7:]])
 if isinstance(e,sp.CalledProcessError):print((e.stderr or b'').decode(errors='replace')[-360:])
"""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def program_files():
    directory=ROOT/"scripts/release"
    return {name:(directory/("systemd" if name in UNITS else "")/name).read_text(encoding="utf8")
            for name in (*FILES,*UNITS)}


def send(mode, stage_backup=None):
    stage=mode=="rehearse"
    server=pack.Server(ROOT,stage)
    programs=program_files()
    key=digest(json.dumps({n:digest(t.encode()) for n,t in programs.items()},sort_keys=True).encode())
    history=ROOT/".cache/reports/server-morning"
    history.mkdir(parents=True,exist_ok=True)
    evidence=history/(key+".json")
    context=dict(programs=programs,mode=mode,server_site=server.site,url=server.url)
    if stage:
        head=pack.refresh_main(ROOT)
        live=server.inventory()
        if stage_backup is None or not stage_backup.is_file():
            raise ValueError("Pass the independently verified stage runtime backup")
        import tarfile
        with tarfile.open(stage_backup) as tar:
            marker=json.load(tar.extractfile("ops/release.json"))
            if marker["git"]!=live["git"] or marker["frontend_release"]!=live["release"]:
                raise ValueError("Stale test backup")
            manifest={e.name:digest(tar.extractfile(e).read()) for e in tar if e.isfile() or e.islnk()}
        for k,v in live["backend_files"].items():
            if manifest.get("code/"+k)!=v:
                raise ValueError("Stage backup does not cover live code")
        for k,v in live["frontend_manifest"]["files"].items():
            if manifest.get("build/"+k)!=v or manifest.get("web-build/"+k)!=v:
                raise ValueError("Incomplete stage frontend backup")
        finished=datetime.fromtimestamp(stage_backup.stat().st_mtime,timezone.utc)
        attestation={"schema":1,"git":live["git"],"date_msk":finished.astimezone(pack.MSK).date().isoformat(),
            "status":"verified","finished_utc":finished.isoformat(),"verified_utc":datetime.now(timezone.utc).isoformat(),
            "manifest_sha256":digest(json.dumps(manifest,sort_keys=True).encode()),
            "receipt_sha256":digest(stage_backup.read_bytes())}
        pack.validate_backup_attestation(attestation,datetime.now(timezone.utc))
        context.update(expected=head,backup=attestation,
            backend_sha={k:digest(v) for k,v in pack.backend_source(ROOT,head).items()})
    else:
        proof=json.loads(evidence.read_text())
        remote=json.loads(pack.Server(ROOT,True).run(["cat","/usr/local/lib/humorpedia-morning/"+key+"/rehearsal.json"]))
        if remote!=proof:
            raise ValueError("No matching server rehearsal")
        context.update(proof=proof)
    body="\n".join(k+"="+repr(v) for k,v in context.items())+"\n"+BOOT
    compile(body,"<installer>","exec")
    output=server.run(["python3","-B","-"],body.encode()).decode()
    for line in output.splitlines():
        if line.startswith("PROOF ") and stage:
            evidence.write_text(line[6:]+"\n",encoding="utf8")
            print("Verified activation and rollback",key)
            return
        if not line.startswith("PROOF "):
            print(line)
    if stage or "INSTALLED "+key not in output:
        raise RuntimeError("No installation receipt")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=["rehearse","install"])
    parser.add_argument("--stage-backup",type=Path)
    args=parser.parse_args()
    send(args.mode,args.stage_backup)
