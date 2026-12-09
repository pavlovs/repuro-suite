#!/usr/bin/env bash
# Push a new-batch ingest payload (scripts/build_ba10_payload.py output) to the Fly prod pipeline.db.
#   bash scripts/push_batch_payload_to_fly.sh data/exports/260923_ba10_payload.json pre-ba10
# Same mechanism as push_excel_state_to_fly.sh: base64 chunks over `flyctl ssh console -C`,
# prod DB backup on the volume, dry-run -> apply -> verify (expect 0 changes).
set -euo pipefail
APP=repuro-suite
PAYLOAD="${1:?payload json path}"
TAG="${2:-pre-batch}"
HERE="$(cd "$(dirname "$0")" && pwd)"
STAMP="$(date +%Y-%m-%d)-$TAG"

fssh() { flyctl ssh console -a "$APP" -C "$1" 2>&1 | grep -v "handle is invalid" || true; }

ship() {  # ship <local file> <remote path>
  local src="$1" dst="$2" b64
  b64=$(base64 -w0 "$src")
  fssh "sh -c 'rm -f $dst.b64'"
  local i=0 len=${#b64} chunk=1000  # >~1 KB per flyctl -C call hangs since 24.09
  while [ $i -lt $len ]; do
    fssh "sh -c 'printf %s ${b64:$i:$chunk} >> $dst.b64'" >/dev/null
    i=$((i + chunk))
  done
  fssh "sh -c 'base64 -d $dst.b64 > $dst && rm $dst.b64 && wc -c $dst'"
}

echo "== ship script + payload"
ship "$HERE/ingest_batch_payload.py" /tmp/ingest_batch_payload.py
ship "$PAYLOAD" /tmp/batch_payload.json
echo "== backup prod db"
fssh "sh -c 'cp /data/pipeline.db /data/pipeline-backup-$STAMP.db && ls -la /data/pipeline-backup-$STAMP.db'"
echo "== dry-run"
fssh "python3 /tmp/ingest_batch_payload.py /data/pipeline.db /tmp/batch_payload.json"
echo "== apply"
fssh "python3 /tmp/ingest_batch_payload.py /data/pipeline.db /tmp/batch_payload.json --apply"
echo "== verify (expect unchanged = all)"
fssh "python3 /tmp/ingest_batch_payload.py /data/pipeline.db /tmp/batch_payload.json"
fssh "python3 -c \"import sqlite3;c=sqlite3.connect('/data/pipeline.db');print('rows',c.execute('select count(*) from company_records').fetchone(),'integrity',c.execute('pragma integrity_check').fetchone())\""
