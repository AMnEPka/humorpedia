"""Submit a locally reviewed test-VPS release, then enable exact-head auto-merge."""
import argparse
import base64
import json
from pathlib import Path

import daily_publish as pack
from server_content import canonical, media_map, require, sha
from server_run import validate_admission

ROOT = Path(__file__).resolve().parents[2]
SERVER = "/usr/local/lib/humorpedia-morning/current/server_run.py"
CHECK = "test-vps/accepted"


def git(*args):
    return pack.command("git",*args,cwd=ROOT).decode().strip()


def clean():
    require(Path.cwd()==ROOT and not git("status","--porcelain"),"Expected clean checkout root")
    require(git("remote","get-url","origin")==pack.REMOTE and
            git("remote","get-url","--push","origin")==pack.REMOTE,"Unexpected remote")
    return git("rev-parse","HEAD")


def pr_head(number, head):
    pr=pack.gh("/pulls/"+str(number))
    require(pr["head"]["repo"]["full_name"]==pack.REPO and pr["base"]["ref"]=="main" and
            pr["base"]["sha"]==pack.gh("/git/ref/heads/main")["object"]["sha"] and
            pr["head"]["sha"]==head and pr["state"]=="open","Unexpected PR or head")
    git("merge-base","--is-ancestor",pr["base"]["sha"],head)
    return pr


def submit(title,body):
    head=clean()
    branch=git("branch","--show-current")
    require(branch.startswith("codex/") and title.strip() and body.strip(),"Expected a task branch and description")
    upstream=git("for-each-ref","--format=%(upstream:short)","refs/heads/"+branch)
    require(upstream in ("","origin/"+branch),"Unexpected upstream")
    base=pack.refresh_main(ROOT)
    require(head!=base,"No commits")
    pack.check_scope(ROOT,base,head)
    git("push","--set-upstream","origin","refs/heads/"+branch+":refs/heads/"+branch)
    prs=json.loads(pack.command("gh","pr","list","--repo",pack.REPO,"--head",branch,"--base","main",
                                "--state","open","--json","url,number"))
    if not prs:
        pack.command("gh","pr","create","--draft","--repo",pack.REPO,"--base","main","--head",branch,
                     "--title",title,"--body",body)
        prs=json.loads(pack.command("gh","pr","list","--repo",pack.REPO,"--head",branch,"--base","main",
                                    "--state","open","--json","url,number"))
    [pr]=prs
    pr_head(pr["number"],head)
    print(pr["url"],flush=True)
    return pr["number"]


def stage_receipt(stage,head,number):
    ticket=json.loads(stage.run(["cat",pack.WORK_DIR+"/tested/"+head+".json"]))
    validate_admission(ticket)
    require(ticket["git"]==head and ticket["pr"]==number and ticket["tree"]==git("rev-parse","HEAD^{tree}"),
            "Tested commit, tree or PR mismatch")
    info=stage.inventory()
    require(info["git"]==head and info["release"]==ticket["release"] and info["ready"],"Test no longer active")
    runtime=pack.backend_source(ROOT,head)
    require(set(info["backend_files"])==set(runtime) and all(pack.sha256(v) in
            (info["backend_files"][k],info["backend_lf_files"][k]) for k,v in runtime.items()), "Test runtime drift")
    return ticket


def editorial(path,stage,head):
    pkg=json.loads(path.read_bytes())
    require(pkg["target_db"]=="humorpedia" and not path.resolve().is_relative_to(ROOT),"Store the package outside Git")
    files={}
    for name,meta in media_map(pkg).items():
        source=path.parent/name
        require(source.is_file() and not source.is_symlink(),"Missing attachment")
        raw=source.read_bytes()
        require(sha(raw)==meta["sha256"] and len(raw)==meta["size"],"Attachment differs")
        files[name]=base64.b64encode(raw).decode()
    # Verify the exact fields and file digests already on stage. No writes here.
    code=Path(__file__).with_name("editorial_queue.py").read_text(encoding="utf8")
    program=code+"\nTEST="+repr({**pkg,"target_db":"hp_release_test_20261207_r2"})+"""
import asyncio
from utils.database import get_db
async def verify_test():
    db=await get_db()
    if db.name != TEST["target_db"]:
        raise ValueError("Not the test database")
    result=await run(db,TEST,"verify")
    print(result["status"])
asyncio.run(verify_test())
"""
    verdict=stage.run(["docker","compose","--project-directory",stage.site,"exec","-T",
                        "-w","/release/backend","backend","python","-B","-"],program.encode())
    require(verdict.strip().endswith(b"verified"),"Test data mismatch")
    return {"commit":head,"package":pkg,"files":files}


def accept(number,path):
    head=clean()
    stage=pack.Server(ROOT,True)
    prod=pack.Server(ROOT,False)
    ticket=None
    if number:
        pr=pr_head(number,head)
        ticket=stage_receipt(stage,head,number)
        if pr["draft"]:
            pack.command("gh","pr","ready",str(number),"--repo",pack.REPO)
    else:
        require(path is not None and head==pack.gh("/git/ref/heads/main")["object"]["sha"],
                "A data-only delivery requires main")
        live=json.loads(prod.run(["cat",prod.site+"/ops/release.json"]))["git"]
        tested=stage.inventory()
        require(live==head and tested["ready"] and
                git("rev-parse",tested["git"]+"^{tree}")==git("rev-parse",head+"^{tree}"),
                "Data-only release needs matching active main and tested tree; otherwise bundle with the PR")
        runtime=pack.backend_source(ROOT,head)
        require(set(tested["backend_files"])==set(runtime) and all(pack.sha256(v) in
                (tested["backend_files"][k],tested["backend_lf_files"][k]) for k,v in runtime.items()),
                "Test runtime drift")
    request={"ticket":ticket,"editorial":editorial(path,stage,head) if path else None}
    result=json.loads(prod.run(["python3","-B",SERVER,"admit"],canonical(request)))
    print(json.dumps(result),flush=True)
    if number:
        require(result["accepted"]==head and clean()==head,"Admission not confirmed")
        pr_head(number,head)
        pack.command("gh","api","--method","POST",pack.GH_PATH+"/statuses/"+head,
                     "-f","state=success","-f","context="+CHECK,
                     "-f","description=Verified test VPS and registered release tree "+ticket["tree"][:12])
        pack.command("gh","pr","merge",str(number),"--repo",pack.REPO,"--auto","--merge","--match-head-commit",head)
        print("Auto-merge submitted for",number,head)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="mode",required=True)
    create=sub.add_parser("submit")
    create.add_argument("--title",required=True)
    create.add_argument("--body",required=True)
    delivery=sub.add_parser("deliver")
    delivery.add_argument("--title",required=True)
    delivery.add_argument("--body",required=True)
    delivery.add_argument("--package",type=Path)
    delivery.add_argument("--test-only",action="store_true")
    publish=sub.add_parser("accept")
    publish.add_argument("--pr",type=int)
    publish.add_argument("--package",type=Path)
    options=parser.parse_args()
    if options.mode=="submit":
        submit(options.title,options.body)
    elif options.mode=="deliver":
        import subprocess
        import time
        from stage_candidate import stage
        number=submit(options.title,options.body)
        head=clean()
        deadline=time.monotonic()+1800
        while True:
            runs=pack.gh("/actions/workflows/tests.yml/runs?event=pull_request&head_sha="+head)["workflow_runs"]
            runs=[item for item in runs if any(q["number"]==number for q in item["pull_requests"])]
            latest=max(runs,key=lambda row:(row["run_number"],row["run_attempt"]),default={})
            if latest.get("status")=="completed":
                require(latest["conclusion"]=="success","PR checks failed")
                break
            require(time.monotonic()<deadline,"PR checks timed out")
            time.sleep(20)
        print(json.dumps(stage(number)),flush=True)
        if not options.test_only:
            accept(number,options.package)
            while time.monotonic()<deadline:
                pr=pack.gh("/pulls/"+str(number))
                require(pr["head"]["sha"]==head,"PR changed after test")
                if pr["merged"]:
                    subprocess.run(["powershell","-ExecutionPolicy","Bypass","-File",
                                    str(ROOT/"scripts/dev-finish.ps1"),"-PullRequest",str(number)],check=True)
                    print("MERGED",pr["merge_commit_sha"])
                    return
                require(pr["state"]=="open","Unmerged PR was closed")
                time.sleep(15)
            raise RuntimeError("Check pending auto-merge on GitHub")
    else:
        accept(options.pr,options.package)


if __name__=="__main__":
    main()
