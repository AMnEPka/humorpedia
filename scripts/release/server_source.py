"""Read-only GitHub client for the VPS. No token, checkout or application build."""
import io
import os
from pathlib import Path
import subprocess
import re
import urllib.parse
import urllib.request
import zipfile

import daily_publish as pack
import daily_release as release
import daily_switch as switch

TAG = "daily-browser-build"
ZIP_LIMIT = 32 * 1024 * 1024
MAX_FILES = 12000
MAIN = "refs/remotes/origin/main"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def git(repo, *args, data=None):
    return subprocess.run(["git", "-c", "core.hooksPath=/dev/null", *args],
                          input=data, cwd=repo, check=True, timeout=240,
                          env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout


def mirror(repo, head):
    """Only fetch commits, trees, and backend blobs. Do not run GitHub code as root."""
    require(release.valid_digest(head, 40), "Invalid Git ref")
    if not repo.exists():
        repo.mkdir(mode=0o700)
        git(repo, "init", "--bare", "--quiet")
        git(repo, "remote", "add", "origin", pack.REMOTE)
        git(repo, "config", "remote.origin.promisor", "true")
        git(repo, "config", "remote.origin.partialclonefilter", "blob:none")
    release.private_directory(repo)
    require(git(repo, "remote", "get-url", "origin").decode().strip() == pack.REMOTE, "Wrong remote")
    git(repo, "fetch", "--quiet", "--no-tags", "--filter=blob:none",
        "origin", "+refs/heads/main:" + MAIN)
    require(git(repo, "rev-parse", MAIN).decode().strip() == head, "main advanced during fetch")


def prefetch(repo, commits):
    blobs = set()
    for commit in commits:
        require(release.valid_digest(commit, 40), "Invalid commit")
        for row in git(repo, "ls-tree", "-rz", commit, "--", "backend").split(b"\0"):
            if row and row.split()[1] == b"blob":
                blobs.add(row.split()[2])
    require(0 < len(blobs) < 10000, "Unexpected backend inventory")
    ids = b"".join(x + b"\n" for x in sorted(blobs))
    result = git(repo, "--no-lazy-fetch", "cat-file", "--batch-check", data=ids)
    missing = [line.split()[0] for line in result.splitlines() if line.endswith(b" missing")]
    if missing:
        git(repo, "fetch", "--quiet", "--no-write-fetch-head", "--no-tags", "--filter=blob:none",
            "--stdin", "origin", data=b"".join(x + b"\n" for x in missing))


def unzip(raw, digest):
    require(len(raw) <= ZIP_LIMIT and digest == "sha256:" + pack.sha256(raw), "Bad GitHub artifact digest")
    files = {}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        require(len(z.infolist()) < MAX_FILES and sum(x.file_size for x in z.infolist()) < 96*1024**2,
                "Build too large")
        for entry in z.infolist():
            if entry.is_dir():
                continue
            path = pack.safe_path(entry.filename)
            require(str(path) not in files and (entry.external_attr >> 16) & 0o170000 != 0o120000,
                    "Duplicate or linked ZIP entry")
            require(not any(p.startswith(".") for p in path.parts)
                    and (str(path) in ("config.js", "index.html", "favicon.ico", pack.MANIFEST)
                         or (path.parts[0] in ("assets", "share", "design-p4")
                             and path.suffix.lower() in (".css",".js",".webp",".svg",".png",".jpg",
                                                         ".jpeg",".avif",".woff2",".woff",".txt"))),
                    "Unexpected nonpublic file: " + str(path))
            files[str(path)] = z.read(entry)
    pack.verified_build(files)
    return files


def public_build(head):
    query = urllib.parse.urlencode({"branch":"main","event":"push","head_sha":head})
    run = release.select_run(release.github("/actions/workflows/tests.yml/runs?" + query)["workflow_runs"], head)
    artifacts = release.github("/actions/runs/%d/artifacts?per_page=100" % run["id"])["artifacts"]
    [item] = [a for a in artifacts if a["name"] == "frontend-browser-build" and not a["expired"]]
    require(item["workflow_run"]["head_sha"] == head and item["size_in_bytes"] <= ZIP_LIMIT, "CI mismatch")
    name = "frontend-" + head + "-" + str(int(item["id"])) + ".zip"
    url = pack.REMOTE.removesuffix(".git") + "/releases/download/" + TAG + "/" + name
    with urllib.request.urlopen(url, timeout=70) as response:
        require(response.geturl().startswith("https://"), "Insecure download")
        raw = response.read(ZIP_LIMIT+1)
    files = unzip(raw, item["digest"])
    return files, {"repository":pack.REPO, "run":run["id"], "head_sha":head, "conclusion":"success",
                   "artifact_id":item["id"], "artifact_zip_sha256":pack.sha256(raw)}


def prepare_bytes(active, before, contents, frontend, previous, ci):
    expected = {k: pack.sha256(v) for k,v in before.items()}
    raw, lf = active["backend_files"], active["backend_lf_files"]
    require(set(expected) == set(raw) and all(v in (raw[k],lf[k]) for k,v in expected.items()),
            "Untracked backend changes on target")
    after = {k:pack.sha256(v) for k,v in contents.items()}
    changes = {k: {"before": expected.get(k), "after": after.get(k)} for k in sorted(set(expected)|set(after))
               if expected.get(k) != after.get(k)}
    original, revision, old = pack.merged_build(frontend, previous)
    require(old == active["release"], "Build changed during inventory")
    payload = pack.pack_bytes({**contents, **{"build/"+k:v for k,v in frontend.items()}})
    meta = {"schema":2, "git":ci["head_sha"], "base":active["git"], "ci":ci,
            "release":revision,"ci_release":original,"previous_release":old,
            "previous_gateway":active["previous_gateway"],"previous_analytics":active["previous_analytics"],
            "baseline_backend_files":expected,"backend_files":after,"backend_changes":changes,
            "package_sha":pack.sha256(payload),"package_bytes":len(payload)}
    switch.validate_metadata(meta)
    return meta, payload


def build(site, work, url, head, repo, expected_build):
    live = switch.Switch(None,site,work,url).inventory()
    pack.check_scope(repo,live["git"],head)
    prefetch(repo, (live["git"],head))
    files,ci = public_build(head)
    require(pack.verified_build(files)["release_id"] == expected_build, "Build differs from tested version")
    previous = {name: (site/"build"/name).read_bytes()
                for name in [*live["frontend_manifest"]["files"],pack.MANIFEST]}
    return prepare_bytes(live, pack.backend_source(repo, live["git"]),
                         pack.backend_source(repo,head), files, previous, ci)


def publish_asset():
    """GitHub Actions only. Mirror the exact bytes of this run's public frontend ZIP."""
    head, run = os.environ["GITHUB_SHA"], int(os.environ["GITHUB_RUN_ID"])
    require(os.environ["GITHUB_REPOSITORY"] == pack.REPO and os.environ["GITHUB_REF"] == "refs/heads/main"
            and os.environ["GITHUB_EVENT_NAME"] == "push" and release.valid_digest(head,40),
            "Only production main builds may publish")
    item_id = int(os.environ["BUILD_ARTIFACT_ID"])
    item = pack.gh("/actions/artifacts/" + str(item_id))
    require(item["workflow_run"]["id"] == run and item["workflow_run"]["head_sha"] == head
            and item["name"] == "frontend-browser-build" and not item["expired"],"Artifact mismatch")
    raw = pack.command("gh","api",pack.GH_PATH+"/actions/artifacts/%d/zip" % item_id)
    unzip(raw,item["digest"])
    if pack.gh("/git/ref/heads/main")["object"]["sha"] != head:
        print("Superseded push, no asset publication")
        return
    cmd = ["gh","release"]
    info = pack.gh("/releases/tags/"+TAG)
    require(info["prerelease"] and not info["draft"] and info["name"]=="Daily browser build", "Unexpected release")
    name = "frontend-%s-%d.zip" % (head,item_id)
    path = Path(os.environ["RUNNER_TEMP"])/name
    path.write_bytes(raw)
    if name not in {x["name"] for x in info["assets"]}:
        pack.command(*cmd,"upload",TAG,str(path),"--repo",pack.REPO)
    assets = pack.gh("/releases/tags/"+TAG)["assets"]
    [sent] = [a for a in assets if a["name"]==name]
    require(sent["digest"]==item["digest"], "Release asset checksum mismatch")
    # Keep just the two latest immutable service assets, never touch other releases.
    managed = sorted((a for a in assets if re.fullmatch(r"frontend-[0-9a-f]{40}-[0-9]+\.zip", a["name"])),
                     key=lambda a:a["id"], reverse=True)
    for old in managed[2:]:
        if old["name"] != name:
            pack.command(*cmd,"delete-asset",TAG,old["name"],"--yes","--repo",pack.REPO)


if __name__ == "__main__":
    publish_asset()
