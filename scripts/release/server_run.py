"""Server-owned release coordinator. All state lives outside the application tree."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
import io
import json
import os
import subprocess
import sys
import tempfile

import daily_publish as pack
import daily_receive
import daily_release as gate
from daily_switch import Switch
import server_backup as backups
import server_content as content
import server_source as source
from server_content import PRODUCTION, canonical, require, sha, write_new

WORK = Path(pack.WORK_DIR)
HERE = Path(__file__).resolve().parent
REPORTS = WORK/"reports"
URL = "https://humorpedia.ru"


def now():
    return datetime.now(timezone.utc)


def day():
    return now().astimezone(gate.MSK).date().isoformat()


def directory(path):
    path.mkdir(mode=0o700, exist_ok=True)
    gate.private_directory(path)
    return path


def atomic(path, obj):
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(canonical(obj))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def attest_programs():
    files = {p.name:sha(p.read_bytes()) for p in HERE.iterdir() if p.suffix in (".py",".timer",".service",".conf")}
    proof = gate.private_json(HERE/"rehearsal.json")
    require(proof["status"]=="tested-and-restored" and files == proof["files"]
            and proof["before"]==proof["after"] and proof["before"]!=proof["candidate"],
            "Installed programs do not match test rehearsal")
    required = gate.private_json(WORK/"rehearsal.json")["scripts"]
    require(all(files[n]==required[n] for n in ("daily_switch.py","daily_release.py","daily_receive.py")),
            "Unverified switching engine")


def active():
    return json.loads((PRODUCTION/"ops/release.json").read_bytes())


def live_check(head):
    marker = active()
    require(marker["git"]==head,"Active commit differs")
    meta = gate.private_json(WORK/head/"metadata.json")
    receipt = gate.private_json(WORK/head/"receipt.json")
    require(receipt["git"]==head==meta["git"] and
            marker["frontend_release"]==receipt["release"]==meta["release"] and
            receipt["package_sha"]==meta["package_sha"], "Wrong activation receipt")
    app = Switch(meta,PRODUCTION,WORK,URL)
    info = app.inventory()
    require(info["release"]==meta["release"] and info["ready"],"Wrong live release")
    app.verify_backend(meta["backend_files"])
    app.verify_public(info["release"])
    return info["release"]


def validate_admission(ticket):
    for key, size in (("git",40),("tree",40),("release",64),("ci_release",64)):
        require(gate.valid_digest(ticket[key],size),"Invalid tested artifact identity")
    require(all(type(ticket[k]) is int and ticket[k]>0 for k in ("run","pr")), "No test run")
    require(set(ticket)=={"git","tree","release","ci_release","run","pr"}, "Unexpected fields")


def admit(request):
    require(set(request)=={"ticket","editorial"},"Invalid admission")
    ticket = request["ticket"]
    package = request["editorial"]
    if ticket is not None:
        validate_admission(ticket)
        pr = gate.github("/pulls/"+str(ticket["pr"]))
        require(pr["state"]=="open" and not pr["draft"] and pr["base"]["ref"]=="main"
                and pr["head"]["repo"]["full_name"]==pack.REPO
                and pr["head"]["sha"]==ticket["git"],"PR changed")
        run = gate.github("/actions/runs/"+str(ticket["run"]))
        require(run["head_sha"]==ticket["git"] and run["head_repository"]["full_name"]==pack.REPO
                and run["path"]==gate.WORKFLOW and run["event"]=="pull_request"
                and run["status"]=="completed" and run["conclusion"]=="success"
                and any(p["number"]==ticket["pr"] for p in run["pull_requests"]),
                "Missing successful PR checks")
        require(gate.github("/git/commits/"+ticket["git"])["tree"]["sha"] == ticket["tree"],
                "Incorrect test tree")
        pending = directory(WORK/"admitted")/(ticket["git"]+".json")
        if pending.exists():
            require(gate.private_json(pending)==ticket,"Different test certificate exists")
    require(ticket is not None or package is not None, "Empty request")
    result = {}
    if package is not None:
        expected = ticket["git"] if ticket else active()["git"]
        require(package["commit"]==expected, "Wrong data release")
        result["data"] = content.receive(WORK,package)
    if ticket:
        write_new(pending,canonical(ticket))
        result["accepted"] = ticket["git"]
    return result


def admissions(repo, base, head):
    """Require a tested head and its exact tree for each new merge, even with multiple PRs."""
    pack.check_scope(repo,base,head)
    result = []
    for commit in source.git(repo,"rev-list","--reverse","--first-parent",base+".."+head).splitlines():
        row = source.git(repo,"show","-s","--format=%P %T",commit.decode()).decode().split()
        require(len(row)==3,"Expected a reviewed merge commit")
        first, second, tree = row
        require(first == base, "Unexpected merge path")
        ticket = gate.private_json(WORK/"admitted"/(second+".json"))
        validate_admission(ticket)
        require(ticket["git"]==second and ticket["tree"]==tree and
                source.git(repo,"rev-parse",second+"^{tree}").decode().strip()==tree,
                "Merged tree differs from test")
        result.append(ticket)
        base = commit.decode()
    require(base==head,"Incomplete merge path")
    return result


def contains(repo, head, version):
    if head==version:
        return True
    if not gate.valid_digest(version,40):
        return False
    return subprocess.run(["git","merge-base","--is-ancestor",version,head],cwd=repo,
                          capture_output=True,timeout=20).returncode==0


def deliver(meta, payload, attestation):
    q = {"schema":1,"git":meta["git"],"run":meta["ci"]["run"],
         "backup":attestation,"package_sha":meta["package_sha"]}
    envelope = canonical({"queue":q,"metadata":meta})
    daily_receive.publish(WORK,io.BytesIO(len(envelope).to_bytes(4,"big")+envelope+payload))


def inspect():
    head = gate.github("/git/ref/heads/main")["object"]["sha"]
    require(gate.valid_digest(head,40),"Wrong main")
    repo = WORK / "source.git"
    base = active()["git"]
    require(gate.valid_digest(base,40),"Wrong baseline")
    if head!=base or not repo.exists() or list((WORK/"pending").glob("*.json")) or (WORK/"admitted").exists():
        source.mirror(repo,head)
    tickets = admissions(repo,base,head) if base!=head else []
    batch = content.check_batch(WORK,lambda commit:contains(repo,head,commit))
    return repo,base,head,tickets,batch


def stamp(base, head, tickets, batch):
    return {"date":day(),"base":base,"git":head,"tickets":[t["git"] for t in tickets],
            "editorial":{p.stem:sha(canonical(row)) for p,row in batch}}


def audit():
    repo,base,head,tickets,batch = inspect()
    waiting = []
    for p in (WORK/"admitted").glob("*.json"):
        if not contains(repo,head,p.stem):
            waiting.append(gate.private_json(p)["pr"])
    require(not waiting, "Accepted PRs are not in main: "+str(waiting))
    if tickets:
        files,_ = source.public_build(head)
        require(pack.verified_build(files)["release_id"]==tickets[-1]["ci_release"],"Wrong build")
    return {**stamp(base,head,tickets,batch),"status":"ready" if tickets or batch else "unchanged"}


def rehearse_or_activate(args, head):
    gate.activate_queued(args,now())
    marker = json.loads((args.site/"ops/release.json").read_bytes())
    receipt = gate.private_json(args.work_dir/head/"receipt.json")
    require(marker["git"]==head==receipt["git"] and marker["frontend_release"]==receipt["release"],
            "Activation was skipped or unconfirmed")
    return receipt


def morning(phase):
    require(not (WORK/"editorial-writer.json").exists(), "Unconfirmed database writer; inspect journal")
    repo,base,head,tickets,batch = inspect()
    info = stamp(base,head,tickets,batch)
    today = directory(WORK/"plans")/(day()+".json")
    if phase=="prepare":
        backup = backups.capture(PRODUCTION,WORK)
        if tickets:
            meta,payload = source.build(PRODUCTION,WORK,URL,head,repo,tickets[-1]["ci_release"])
            deliver(meta,payload,backup)
        if batch:
            content.preflight(PRODUCTION,batch)
        require(backup["git"]==base and backup["date_msk"]==info["date"],"Backup does not cover baseline")
        atomic(today,{**info,"backup":backup})
        return {**info,"status":"queued" if tickets or batch else "unchanged"}
    if not tickets and not batch:
        revision = live_check(head)
        if phase=="verify":
            record = gate.private_json(REPORTS/(day()+"-activate.json"))
            require(record.get("git")==head and record["status"] in ("deployed","unchanged"),
                    "Missing or unsuccessful scheduled activation")
            require(gate.private_json(today)["git"]==head,"Wrong morning plan")
        return {**info,"status":"verified" if phase=="verify" else "unchanged","release":revision}
    require(phase=="activate","Undelivered code or data remains")
    plan = gate.private_json(today)
    resume = (base==head==plan["git"] and plan["date"]==day() and bool(batch)
              and info["editorial"].items() <= plan["editorial"].items())
    previous = None
    if resume:
        for key in plan["editorial"].keys()-info["editorial"].keys():
            done = gate.private_json(WORK/"completed"/(key+".json"))
            require(done["status"]=="verified" and done["sha256"]==plan["editorial"][key],
                    "Missing editorial completion")
        if base!=plan["base"]:
            receipt = gate.private_json(WORK/head/"receipt.json")
            require(receipt["previous_git"]==plan["base"] and live_check(head)==receipt["release"],
                    "Not resuming this activation")
            previous=plan["base"]
    else:
        require(plan=={**info,"backup":plan["backup"]}, "Queue changed, preparation required")
    backup = backups.verify(WORK/backups.ROOT_NAME/day(),PRODUCTION,now(),previous=previous)
    require(backup["git"]==plan["base"] and plan["backup"]=={**backup,"verified_utc":plan["backup"]["verified_utc"]},
            "Unverified backup")
    if batch:
        content.preflight(PRODUCTION,batch)
    if tickets:
        q = gate.private_json(WORK/"queue"/(day()+".json"))
        require(q["git"]==head and q["backup"]==plan["backup"],"Wrong daily package")
        args = SimpleNamespace(work_dir=WORK,site=PRODUCTION,public_url=URL,base_git=None,phase="run")
        rehearse_or_activate(args,head)
    revision = live_check(head)
    if batch:
        content.apply_batch(PRODUCTION,WORK,batch)
        live_check(head)
    return {**info,"status":"deployed","release":revision}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("audit","prepare","activate","verify","admit","status"))
    phase=parser.parse_args().phase
    os.umask(0o077)
    gate.private_directory(WORK)
    directory(REPORTS)
    if phase=="status":
        print(json.dumps({"live":active()["git"],"reports":[gate.private_json(p)
            for p in sorted(REPORTS.glob("*.json"))[-8:]]}))
        return
    report=REPORTS/(day()+"-"+phase+".json")
    try:
        with gate.release_lock(WORK):
            attest_programs()
            if phase=="admit":
                payload=sys.stdin.buffer.read(content.LIMIT+8192)
                require(len(payload)<content.LIMIT+8192,"Oversize admission")
                print(json.dumps(admit(json.loads(payload))))
                return
            if phase=="audit":
                result=audit()
            else:
                result=morning(phase)
            atomic(report,{**result,"phase":phase,"utc":now().isoformat()})
            print(json.dumps(result),flush=True)
    except Exception as e:
        if phase!="admit":
            message=str(e)[:220] if isinstance(e,(ValueError,FileNotFoundError,RuntimeError)) else type(e).__name__
            atomic(report,{"phase":phase,"status":"blocked","utc":now().isoformat(),"reason":message})
            print("BLOCKED:",message, file=sys.stderr)
        raise


if __name__=="__main__":
    main()
