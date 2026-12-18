"""Stage an exact successful, non-fork PR build. Usage: py -3 -B scripts/release/stage_candidate.py <PR>.

Only GET GitHub APIs and read-only local Git commands are used. SSH is always
Server(Path.cwd(), True); no production target, publication or merge operation.
Interrupted activation is deliberately not retried blindly: inspect its state.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlencode

import daily_publish as pack
import server_source as source


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def git(repo, *args):
    return pack.command("git", *args, cwd=repo)


def oid(value):
    require(isinstance(value, str) and re.fullmatch(r"[a-f0-9]{40}", value), "Invalid Git identity")
    return value


def positive(value):
    require(type(value) is int and value > 0, "Invalid numeric identity")
    return value


def scope(repo, before, after):
    """Same conservative scope policy without assuming the old PR is an ancestor."""
    paths = git(repo, "diff", "--name-only", "--no-renames", "-z", oid(before), oid(after))
    for path in paths.decode().rstrip("\0").split("\0"):
        if not path:
            continue
        parts = pack.safe_path(path).parts
        require(not (path in pack.STARTUP_FILES or path.startswith(("scripts/vps-test/", "migration/"))
                     or any(piece in {"migrations", "migration", "docker"} for piece in parts)
                     or re.fullmatch(r"Dockerfile.*|(?:docker-)?compose[^/]*\.ya?ml|requirements[^/]*\.txt|\.env(?:\..*)?|pyproject\.toml|poetry\.lock|Pipfile(?:\.lock)?", parts[-1])
                     or path.startswith(("frontend/runtime/", "frontend/scripts/runtime-config", "frontend/tooling/runtime-config", "frontend/public/config.js"))),
                "Manual runtime release required: " + path)


def identities(repo, number):
    require(Path(git(repo, "rev-parse", "--show-toplevel").decode().strip()).resolve() == repo, "Run from the repository root")
    require(not git(repo, "status", "--porcelain=v1", "--untracked-files=all").strip(), "Local checkout is not clean")
    branch = git(repo, "symbolic-ref", "--quiet", "--short", "HEAD").decode().strip()
    require(branch and branch != "main", "An attached PR branch is required")
    require(git(repo, "remote", "get-url", "origin").decode().strip() == pack.REMOTE, "Wrong Git remote")
    pr = pack.gh("/pulls/" + str(positive(number)))
    require(pr.get("number") == number and pr.get("state") == "open" and not pr.get("merged"), "Expected an open PR")
    require(pr["base"]["repo"]["full_name"] == pack.REPO and pr["base"]["ref"] == "main"
            and pr["head"]["repo"]["full_name"] == pack.REPO and not pr["head"]["repo"].get("fork"), "Fork or wrong-base PR")
    head, base = oid(pr["head"]["sha"]), oid(pr["base"]["sha"])
    main = oid(pack.gh("/git/ref/heads/main")["object"]["sha"])
    require(base == main and git(repo, "rev-parse", "refs/remotes/origin/main").decode().strip() == main,
            "main changed or local origin/main is stale; update it separately")
    require(git(repo, "rev-parse", "HEAD").decode().strip() == head, "Local branch differs from PR head")
    git(repo, "merge-base", "--is-ancestor", main, head)
    tree = oid(git(repo, "rev-parse", head + "^{tree}").decode().strip())
    merge = pack.gh("/git/commits/" + oid(pr["merge_commit_sha"]))
    require(merge["tree"]["sha"] == tree and {p["sha"] for p in merge["parents"]} == {main, head},
            "PR merge tree differs from the validated head/main")
    scope(repo, main, head)
    return head, main, tree


def artifact(number, head):
    query = urlencode({"event": "pull_request", "head_sha": head, "per_page": 100})
    runs = pack.gh("/actions/workflows/tests.yml/runs?" + query)["workflow_runs"]
    exact = [r for r in runs if r.get("path") == ".github/workflows/tests.yml" and r.get("event") == "pull_request"
             and r.get("head_sha") == head and any(p.get("number") == number for p in r.get("pull_requests", []))]
    require(bool(exact), "No exact PR tests workflow")
    for run in exact:
        positive(run["run_number"])
        positive(run.get("run_attempt", 1))
    run = max(exact, key=lambda r: (r["run_number"], r.get("run_attempt", 1)))
    require(run.get("status") == "completed" and run.get("conclusion") == "success"
            and run.get("head_repository", {}).get("full_name") == pack.REPO, "Latest exact PR CI is not successful/trusted")
    positive(run["id"])
    items = pack.gh(f'/actions/runs/{run["id"]}/artifacts?per_page=100')["artifacts"]
    matches = [a for a in items if a.get("name") == "frontend-browser-build" and not a.get("expired")]
    require(len(matches) == 1, "Expected one nonexpired PR frontend artifact")
    item = matches[0]
    positive(item["id"])
    require(item.get("workflow_run", {}).get("id") == run["id"] and item["workflow_run"].get("head_sha") == head
            and type(item.get("size_in_bytes")) is int and 0 < item["size_in_bytes"] <= source.ZIP_LIMIT, "Artifact belongs to another run/head")
    raw = pack.command("gh", "api", pack.GH_PATH + f'/actions/artifacts/{item["id"]}/zip')
    files = source.unzip(raw, item["digest"])
    ci = {"repository": pack.REPO, "run": run["id"], "head_sha": head, "conclusion": "success",
          "artifact_id": item["id"], "artifact_zip_sha256": pack.sha256(raw)}
    return files, ci


# Trusted constant program: input contains data only. No shell and no source
# code from a PR/package is executed in this root process.
REMOTE = r'''
import hashlib,json,os,shutil,subprocess,sys
from pathlib import Path
sys.path.insert(0, "/usr/local/lib/humorpedia-daily-release")
from daily_release import release_lock,private_directory,private_json
from daily_switch import validate_metadata
WORK=Path("/var/lib/humorpedia-daily-release")
SITE="/opt/humorpedia-test-20261207"
URL="https://77.105.139.231"
SWITCH="/usr/local/lib/humorpedia-daily-release/daily_switch.py"
def need(ok,reason):
 if not ok:raise ValueError(reason)
def put(path,data):
 with path.open("xb") as f:f.write(data)
 os.chmod(path,0o600)
def private(path):
 if not path.exists():path.mkdir(mode=0o700)
 private_directory(path)
def call(meta,work,phase):
 out=subprocess.run(["python3",SWITCH,"--site",SITE,"--work-dir",str(work),"--public-url",URL,"--base-git",request["checkpoint"],"--metadata",str(meta),phase],stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=False)
 need(out.returncode==0,"Stage switch failed at "+phase+"; inspect stage state manually")
 return json.loads(out.stdout)
request=json.loads(sys.stdin.buffer.readline())
need(request["site"]==SITE and request["work"]==str(WORK) and request["url"]==URL,"Stage target mismatch")
att=request["attestation"];head=att["git"]
need(__import__("re").fullmatch("[a-f0-9]{40}",head) and type(att["pr"])is int and att["pr"]>0,"Invalid stage identity")
with release_lock(WORK):
 need(all(shutil.disk_usage(p).free>512*1024*1024 for p in (WORK,Path(SITE))),"Insufficient stage disk space")
 root=WORK/"pr-candidates";private(root)
 work=root/("pr-"+str(att["pr"]));private(work)
 incoming=work/"packages";private(incoming)
 folder=incoming/head
 tested=WORK/"tested";private(tested)
 receipt=tested/(head+".json")
 if request["mode"]=="verify":
  need(folder.is_dir() and not folder.is_symlink() and receipt.is_file() and not receipt.is_symlink(),"Missing prior PR package/test receipt")
  private_directory(folder)
  metadata=folder/"metadata.json"
  meta=private_json(metadata)
  need(meta["git"]==head and meta["ci"]["head_sha"]==head and meta["ci"]["run"]==att["run"] and meta["ci_release"]==att["ci_release"],"Prior CI identity differs")
  expected={**att,"release":meta["release"]}
  need(private_json(receipt)==expected,"Test receipt identity changed")
  state=call(metadata,work,"state")
 else:
  need(request["mode"]=="apply" and not folder.exists(),"Existing PR delivery requires inspection")
  meta=request["metadata"];validate_metadata(meta)
  need(meta["git"]==head and meta["ci"]["head_sha"]==head and meta["ci"]["run"]==att["run"] and meta["ci_release"]==att["ci_release"],"Package attestation mismatch")
  payload=sys.stdin.buffer.read(meta["package_bytes"]+1)
  need(len(payload)==meta["package_bytes"] and hashlib.sha256(payload).hexdigest()==meta["package_sha"],"Package transport mismatch")
  need(shutil.disk_usage(WORK).free>max(512*1024*1024,len(payload)*8),"Insufficient delivery/rollback space")
  private(folder);put(folder/"release.tar.gz",payload)
  metadata=folder/"metadata.json";put(metadata,json.dumps(meta,sort_keys=True).encode())
  call(metadata,work,"prepare")
  call(metadata,work,"activate")
  state=call(metadata,work,"state")
  expected={**att,"release":meta["release"]}
 need(state.get("git")==head and state.get("release")==expected["release"] and state.get("database_media_commands")is False,"Stage state mismatch")
 if receipt.exists():need(private_json(receipt)==expected,"Immutable test receipt differs")
 else:put(receipt,json.dumps(expected,sort_keys=True).encode())
 print(json.dumps({"status":"verified","tested":expected}))
'''


def stage(number, repo=None):
    repo = (repo or Path.cwd()).resolve()
    head, main, tree = identities(repo, positive(number))
    frontend, ci = artifact(number, head)
    ci_release = pack.verified_build(frontend)["release_id"]
    server = pack.Server(repo, True)
    require(server.stage is True and server.site == pack.STAGE_SITE and server.url == "https://77.105.139.231", "Only pinned stage is supported")
    active = server.inventory()
    oid(active["git"])
    attestation = {"git": head, "tree": tree, "ci_release": ci_release, "pr": number, "run": ci["run"]}
    request = {"site": pack.STAGE_SITE, "work": pack.WORK_DIR, "url": server.url, "checkpoint": pack.STAGE_REF,
               "attestation": attestation, "mode": "verify" if active["git"] == head else "apply"}
    payload = b""
    if request["mode"] == "apply":
        scope(repo, active["git"], head)
        before = pack.backend_source(repo, active["git"])
        contents = pack.backend_source(repo, head)
        request["metadata"], payload = source.prepare_bytes(active, before, contents, deepcopy(frontend), pack.previous_build(server), ci)
    require(identities(repo, number) == (head, main, tree), "PR/main/local identity changed during preparation")
    raw = server.run(["python3", "-c", REMOTE], json.dumps(request, separators=(",", ":")).encode() + b"\n" + payload)
    result = json.loads(raw)
    tested = result.get("tested", {})
    require(result.get("status") == "verified" and all(tested.get(k) == v for k, v in attestation.items())
            and isinstance(tested.get("release"), str) and bool(re.fullmatch(r"[a-f0-9]{64}", tested["release"])), "Invalid stage test receipt")
    if request["mode"] == "apply":
        require(tested["release"] == request["metadata"]["release"], "Actual release differs from prepared package")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pr", type=int)
    args = parser.parse_args()
    print(json.dumps(stage(args.pr), sort_keys=True))


if __name__ == "__main__":
    main()
