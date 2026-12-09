"""Activate today's verified and queued Humorpedia main release."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import stat
import subprocess
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


try:
    MSK = ZoneInfo("Europe/Moscow")
except ZoneInfoNotFoundError:  # Windows Python does not ship the IANA timezone database.
    MSK = timezone(timedelta(hours=3), "MSK")
GITHUB_API = "https://api.github.com/repos/AMnEPka/humorpedia"
WORKFLOW = ".github/workflows/tests.yml"
BACKUP_KEYS = {
    "schema", "date_msk", "status", "finished_utc", "verified_utc", "git",
    "receipt_sha256", "manifest_sha256",
}


def valid_digest(value, length):
    return isinstance(value, str) and re.fullmatch(rf"[0-9a-f]{{{length}}}", value) is not None


def aware_timestamp(value):
    if not isinstance(value, str):
        raise ValueError("Missing backup timestamp")
    time = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if time.utcoffset() is None:
        raise ValueError("Backup timestamp must identify a timezone")
    return time


def validate_backup_attestation(value, now):
    if (not isinstance(value, dict) or set(value) != BACKUP_KEYS
            or type(value["schema"]) is not int or value["schema"] != 1 or value["status"] != "verified"):
        raise ValueError("Expected today's verified backup receipt")
    today = now.astimezone(MSK).date()
    finished = aware_timestamp(value["finished_utc"])
    verified = aware_timestamp(value["verified_utc"])
    if (value["date_msk"] != today.isoformat() or finished.astimezone(MSK).date() != today
            or verified.astimezone(MSK).date() != today
            or not finished <= verified <= now + timedelta(seconds=60)):
        raise ValueError("The backup was not verified for the current Moscow day")
    for key in ("git", "receipt_sha256", "manifest_sha256"):
        if not valid_digest(value[key], 40 if key == "git" else 64):
            raise ValueError("Invalid backup receipt hash: " + key)
    return value


def select_run(runs, sha):
    exact = [run for run in runs
             if run.get("path") == WORKFLOW and run.get("head_branch") == "main"
             and run.get("event") == "push" and run.get("head_sha") == sha]
    if not exact or any(type(run.get("run_number")) is not int for run in exact):
        raise ValueError("No exact tests workflow for the main commit")
    latest = max(exact, key=lambda run: (run["run_number"], run.get("run_attempt", 1)))
    if (latest.get("status") != "completed" or latest.get("conclusion") != "success"
            or type(latest.get("id")) is not int or latest["id"] <= 0):
        raise ValueError("The latest tests workflow for this commit is not successful")
    return latest


def github(path):
    request = urllib.request.Request(GITHUB_API + path, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "Humorpedia-daily-release",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.load(response)


def verify_current_ci(sha, run_id):
    if github("/git/ref/heads/main")["object"]["sha"] != sha:
        raise ValueError("Queued commit is no longer the tip of main")
    query = urllib.parse.urlencode({"event": "push", "branch": "main", "head_sha": sha})
    runs = github("/actions/workflows/tests.yml/runs?" + query)["workflow_runs"]
    if select_run(runs, sha)["id"] != run_id:
        raise ValueError("Queued artifact did not come from the latest successful workflow")


def private_directory(path):
    mode = path.lstat()
    if not stat.S_ISDIR(mode.st_mode) or mode.st_uid != 0 or mode.st_mode & 0o022:
        raise ValueError("Insecure release directory: " + str(path))


def private_json(path):
    mode = path.lstat()
    if not stat.S_ISREG(mode.st_mode) or mode.st_uid != 0 or mode.st_mode & 0o022:
        raise ValueError("Insecure release metadata: " + str(path))
    with path.open(encoding="utf-8") as file:
        return json.load(file)


@contextmanager
def release_lock(work_dir):
    import fcntl

    with (work_dir / "daily.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def switch(args, metadata, phase):
    command = [
        "python3", str(Path(__file__).with_name("daily_switch.py")),
        "--site", str(args.site), "--work-dir", str(args.work_dir),
        "--public-url", args.public_url, "--metadata", str(metadata),
    ]
    if args.base_git:
        command.extend(["--base-git", args.base_git])
    result = subprocess.run([*command, phase], capture_output=True, text=True)
    if result.stdout:
        print(result.stdout, end="", flush=True)
    if result.returncode:
        diagnostic = result.stderr.strip().splitlines()
        raise RuntimeError(f"{phase}: {diagnostic[-1] if diagnostic else 'switch command failed'}")


def activate_queued(args, now):
    date_msk = now.astimezone(MSK).date().isoformat()
    queue_dir = args.work_dir / "queue"
    private_directory(queue_dir)
    try:
        queued = private_json(queue_dir / (date_msk + ".json"))
    except FileNotFoundError:
        print("SKIP: no verified backup and candidate for " + date_msk, flush=True)
        return

    if queued.get("schema") != 1:
        raise ValueError("Unknown release queue format")
    validate_backup_attestation(queued["backup"], now)
    sha = queued["git"]
    if not valid_digest(sha, 40):
        raise ValueError("Invalid queued commit")
    active_marker = args.site / "ops/release.json"
    if active_marker.exists() and json.loads(active_marker.read_text())["git"] == sha:
        print("SKIP: main is already active at " + sha, flush=True)
        return
    private_directory(args.work_dir / "incoming")
    day_dir = args.work_dir / "incoming" / date_msk
    private_directory(day_dir)
    candidate = day_dir / sha
    private_directory(candidate)
    metadata_file = candidate / "delivery.json"
    metadata = private_json(metadata_file)
    ci = metadata["ci"]
    if (metadata["git"] != sha or metadata["package_sha"] != queued["package_sha"]
            or ci["head_sha"] != sha or ci["conclusion"] != "success"
            or ci["repository"] != "AMnEPka/humorpedia" or ci["run"] != queued["run"]):
        raise ValueError("Queued metadata does not match the attested GitHub build")
    verify_current_ci(sha, queued["run"])
    if args.phase == "check":
        print("READY: verified backup and exact CI for " + sha, flush=True)
        return
    switch(args, metadata_file, "prepare")
    verify_current_ci(sha, queued["run"])
    switch(args, metadata_file, "activate")
    print("DEPLOYED: " + sha, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", required=True, type=Path)
    parser.add_argument("--work-dir", required=True, type=Path)
    parser.add_argument("--public-url", required=True)
    parser.add_argument("--base-git")
    parser.add_argument("phase", choices=("run", "check"))
    args = parser.parse_args()
    private_directory(args.work_dir)
    if args.site == Path("/opt/humorpedia"):
        rehearsal = private_json(args.work_dir / "rehearsal.json")
        sources = [Path(__file__).with_name(name) for name in (
            "daily_release.py", "daily_switch.py", "daily_receive.py")]
        installed = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in sources}
        if (rehearsal.get("result") != "release-and-rollback-verified"
                or rehearsal.get("scripts") != installed):
            raise ValueError("The installed updater has no matching successful test-VPS rehearsal")
    try:
        with release_lock(args.work_dir):
            activate_queued(args, datetime.now(timezone.utc))
    except BlockingIOError:
        print("SKIP: a release is already in progress", flush=True)


if __name__ == "__main__":
    main()
