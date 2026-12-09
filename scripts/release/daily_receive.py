"""Receive a checked release from the workstation and commit its queue entry."""

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

from daily_release import private_directory, private_json, valid_digest, validate_backup_attestation


def publish(work_dir, stream):
    private_directory(work_dir)
    size = int.from_bytes(stream.read(4), "big")
    if not 1 <= size <= 16 * 1024 * 1024:
        raise ValueError("Invalid release envelope length")
    message = json.loads(stream.read(size))
    queue, metadata = message["queue"], message["metadata"]
    validate_backup_attestation(queue["backup"], datetime.now(timezone.utc))
    date = queue["backup"]["date_msk"]
    git, package_sha, count = metadata["git"], metadata["package_sha"], metadata["package_bytes"]
    if (queue["schema"] != 1 or queue["git"] != git or queue["package_sha"] != package_sha
            or queue["run"] != metadata["ci"]["run"] or not valid_digest(git, 40)
            or not valid_digest(package_sha, 64) or type(count) is not int or not 0 < count <= 512 * 1024**2):
        raise ValueError("Invalid queue identity")
    queue_dir, incoming = work_dir / "queue", work_dir / "incoming"
    for directory in (queue_dir, incoming):
        private_directory(directory)
    day = incoming / date
    day.mkdir(mode=0o700, exist_ok=True)
    private_directory(day)

    with tempfile.TemporaryDirectory(dir=day, prefix=".transfer-") as transfer:
        transfer = Path(transfer)
        digest = hashlib.sha256()
        total = 0
        with (transfer / "release.tar.gz").open("xb") as file:
            while chunk := stream.read(1024 * 1024):
                total += len(chunk)
                if total > count:
                    raise ValueError("Release exceeds its declared size")
                file.write(chunk)
                digest.update(chunk)
            file.flush()
            os.fsync(file.fileno())
        if total != count or digest.hexdigest() != package_sha:
            raise ValueError("Transfer checksum or size mismatch")
        final = day / git
        if final.exists():
            private_directory(final)
            if private_json(final / "delivery.json") != metadata:
                raise ValueError("A different candidate already occupies this date and commit")
            with (final / "release.tar.gz").open("rb") as existing:
                if hashlib.file_digest(existing, "sha256").hexdigest() != package_sha:
                    raise ValueError("Existing queued archive is damaged")
        else:
            (transfer / "delivery.json").write_text(json.dumps(metadata), encoding="utf-8")
            transfer.rename(final)
    fd, temporary = tempfile.mkstemp(dir=queue_dir, prefix=".pending-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(queue, file)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, queue_dir / (date + ".json"))
    finally:
        Path(temporary).unlink(missing_ok=True)
    print(json.dumps({"status": "queued", "date_msk": date, "git": git, "ci_run": queue["run"]}), flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    publish(Path(sys.argv[1]), sys.stdin.buffer)
