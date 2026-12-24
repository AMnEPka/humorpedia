"""Desktop writer. The SSH protocol has no command that can publish a story."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0,str(ROOT/"scripts/release"))
from daily_publish import Server
import writer

REPORT = ROOT/".cache"/"reports"/"telegram-news"/"last-run.json"


def call(command):
    server=Server(ROOT,False)
    data=server.run(["docker","compose","--project-directory",server.site,"exec","-T",
                     "-w","/release/backend","backend","python","-B","-m","services.telegram_jobs"],
                    json.dumps(command,ensure_ascii=False).encode())
    rows=[json.loads(line[len(b"NEWS_JOB:"):]) for line in data.splitlines() if line.startswith(b"NEWS_JOB:")]
    if len(rows)!=1:
        raise RuntimeError("No response from the news desk")
    return rows[0]


def submission(note):
    # Only the payload approved by the transport contract can leave the PC.
    decision = note["decision"]
    if decision == "draft":
        return {"action": "draft", "title": note["title"], "body": note["body"]}
    if decision == "digest":
        return {"action": "digest", "items": note["items"]}
    if decision == "skip":
        return {"action": "skip", **({"category": note["category"]} if "category" in note else {})}
    raise ValueError("Unknown AI result")


def process():
    report={"drafts":0,"skipped":0,"errors":0}
    end=time.monotonic()+15*60
    for _ in range(20):
        if time.monotonic()>=end:
            break
        response=call({"action":"claim"})
        if response.get("status") in ("empty","unavailable"):
            report["queue"]=response["status"]
            break
        if response.get("status")!="claimed":
            raise RuntimeError("Unknown claim")
        job=response["job"]
        # The model sees only these public fields, not even a job ID.
        payload={"id":job["id"],"lease":job["lease"]}
        try:
            note=writer.compose(job["source"])
            result=call({**payload, **submission(note)})
            if result["status"]=="ready":
                report["drafts"]+=result.get("count", 1)
            elif result["status"]=="skipped":
                report["skipped"]+=1
            elif result["status"] not in ("expired","superseded"):
                raise ValueError("Unknown job state")
        except Exception:
            report["errors"]+=1
            call({**payload,"action":"error"})
            if report["errors"]>=2:
                break
    return report


def main():
    REPORT.parent.mkdir(parents=True,exist_ok=True)
    try:
        report=process()
    except Exception as exc:
        report={"errors":1,"failure":type(exc).__name__}
    report["utc"]=datetime.now(timezone.utc).isoformat()
    fd,name=tempfile.mkstemp(dir=REPORT.parent)
    with os.fdopen(fd,"w",encoding="utf-8") as f:
        json.dump(report,f)
    os.replace(name,REPORT)
    return int(bool(report["errors"]))


if __name__=="__main__":
    raise SystemExit(main())
