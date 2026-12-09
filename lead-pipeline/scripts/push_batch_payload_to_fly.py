"""Python twin of push_batch_payload_to_fly.sh with per-call timeout + retry (flyctl ssh hangs intermittently, 24.09).

Usage: python scripts/push_batch_payload_to_fly.py <payload.json> <backup-tag>
Ships ingest_batch_payload.py + payload as base64 chunks, backs up prod DB, dry-run -> apply -> verify.
"""

import base64
import datetime as dt
import subprocess
import sys
from pathlib import Path

APP = "repuro-suite"
HERE = Path(__file__).resolve().parent
PAYLOAD, TAG = Path(sys.argv[1]), sys.argv[2]
STAMP = f"{dt.date.today():%Y-%m-%d}-{TAG}"


def fssh(cmd, tries=4, timeout=75):
    for i in range(tries):
        try:
            r = subprocess.run(
                ["flyctl", "ssh", "console", "-a", APP, "-C", cmd],
                capture_output=True,
                text=True,
                timeout=timeout,
                encoding="utf-8",
                errors="replace",
            )
            out = "\n".join(
                l
                for l in (r.stdout + r.stderr).splitlines()
                if "handle is invalid" not in l and not l.startswith("Connecting")
            )
            if (
                "Error" not in out
            ):  # flyctl exits 1 on Windows ("handle is invalid") even on success
                return out
            print(f"  retry {i + 1}: {out[-200:]}")
        except subprocess.TimeoutExpired:
            print(f"  retry {i + 1}: timeout")
    sys.exit(f"FAILED: {cmd[:80]}")


def ship(src, dst):
    b64 = base64.b64encode(Path(src).read_bytes()).decode()
    fssh(f"sh -c 'rm -f {dst}.b64'")
    for i in range(0, len(b64), 1000):
        fssh(f"sh -c 'printf %s {b64[i : i + 1000]} >> {dst}.b64'")
    print(fssh(f"sh -c 'base64 -d {dst}.b64 > {dst} && rm {dst}.b64 && wc -c {dst}'"))


print("== ship")
ship(HERE / "ingest_batch_payload.py", "/tmp/ingest_batch_payload.py")
ship(PAYLOAD, "/tmp/batch_payload.json")
print("== backup")
print(
    fssh(
        f"sh -c 'cp /data/pipeline.db /data/pipeline-backup-{STAMP}.db && ls -la /data/pipeline-backup-{STAMP}.db'"
    )
)
print("== dry-run")
print(
    fssh(
        "python3 /tmp/ingest_batch_payload.py /data/pipeline.db /tmp/batch_payload.json"
    )
)
print("== apply")
print(
    fssh(
        "python3 /tmp/ingest_batch_payload.py /data/pipeline.db /tmp/batch_payload.json --apply",
        tries=1,
        timeout=120,
    )
)
print("== verify")
print(
    fssh(
        "python3 /tmp/ingest_batch_payload.py /data/pipeline.db /tmp/batch_payload.json"
    )
)
print(
    fssh(
        "python3 -c \"import sqlite3;c=sqlite3.connect('/data/pipeline.db');print('rows',c.execute('select count(*) from company_records').fetchone(),'integrity',c.execute('pragma integrity_check').fetchone())\""
    )
)
