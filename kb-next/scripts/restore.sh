#!/usr/bin/env bash
# 知识中枢 kb-next 产品数据恢复演练：先校验归档 sha256，再解到空目标并逐文件校验清单。
set -euo pipefail

PYTHON="${PYTHON:-python3}"
usage() {
  cat <<'EOF'
用法: scripts/restore.sh <快照目录> <空目标目录>
  只解包到不存在或为空的目录；不会覆盖已有数据。
EOF
}

if [ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ]; then usage; exit 0; fi
SNAP="${1:-}"; TARGET="${2:-}"
if [ -z "$SNAP" ] || [ -z "$TARGET" ]; then usage >&2; exit 2; fi
[ -f "$SNAP/payload.tar.gz" ] || { echo "缺少 $SNAP/payload.tar.gz" >&2; exit 2; }
[ -f "$SNAP/manifest.json" ] || { echo "缺少 $SNAP/manifest.json" >&2; exit 2; }
if [ -e "$TARGET" ] && [ -n "$(ls -A "$TARGET" 2>/dev/null || true)" ]; then
  echo "目标目录非空，拒绝覆盖: $TARGET" >&2; exit 2
fi
mkdir -p "$TARGET"

EXPECTED="$(awk '{print $1}' "$SNAP/payload.tar.gz.sha256" 2>/dev/null || true)"
ACTUAL="$(sha256sum "$SNAP/payload.tar.gz" | awk '{print $1}')"
if [ -n "$EXPECTED" ] && [ "$EXPECTED" != "$ACTUAL" ]; then
  echo "归档 sha256 不一致: expected=$EXPECTED actual=$ACTUAL" >&2; exit 1
fi
"$PYTHON" - "$SNAP/manifest.json" "$ACTUAL" <<'PY'
import json, sys
manifest = json.load(open(sys.argv[1], encoding='utf-8'))
if manifest.get('archive_sha256') != sys.argv[2]:
    raise SystemExit('manifest 与归档 sha256 不一致')
print('archive sha256 ok')
PY
tar -xzf "$SNAP/payload.tar.gz" -C "$TARGET"
"$PYTHON" - "$SNAP/manifest.json" "$TARGET" <<'PY'
import hashlib, json, sys
from pathlib import Path

manifest = json.load(open(sys.argv[1], encoding='utf-8'))
target = Path(sys.argv[2])
bad = []
for item in manifest.get('files', []):
    path = target / item['path']
    if not path.is_file():
        bad.append(f"缺失 {item['path']}")
        continue
    digest = hashlib.sha256()
    size = 0
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
            size += len(chunk)
    if size != item['size'] or digest.hexdigest() != item['sha256']:
        bad.append(f"不一致 {item['path']}")
if bad:
    print('\n'.join(bad[:20]), file=sys.stderr)
    raise SystemExit(f'清单校验失败：{len(bad)} 个文件')
print(f"restored files ok: {len(manifest.get('files', []))}")
PY
if [ -f "$TARGET/langbot.db" ]; then
  TMP_DB="$(mktemp -d /tmp/kb-restore-check.XXXXXX)"
  cp -a "$TARGET/langbot.db" "$TMP_DB/"
  [ -f "$TARGET/langbot.db-wal" ] && cp -a "$TARGET/langbot.db-wal" "$TMP_DB/"
  [ -f "$TARGET/langbot.db-shm" ] && cp -a "$TARGET/langbot.db-shm" "$TMP_DB/"
  "$PYTHON" - "$TMP_DB/langbot.db" <<'PY'
import sqlite3, sys
con = sqlite3.connect(sys.argv[1])
try:
    result = con.execute('PRAGMA integrity_check').fetchone()[0]
finally:
    con.close()
if result != 'ok':
    raise SystemExit(f'sqlite integrity_check failed: {result}')
print('sqlite integrity ok')
PY
  rm -rf "$TMP_DB"
fi
echo "RESTORE_OK $TARGET"
