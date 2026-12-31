#!/usr/bin/env bash
set -euo pipefail

DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/epub-explorer"
DB_PATH="${1:-${DATA_DIR}/library.db}"
BACKUP_DIR="${2:-${DATA_DIR}/backups}"
TIMESTAMP="$(date +%Y%m%d-%H%M%S)"
DEST="${BACKUP_DIR}/library-${TIMESTAMP}.db"

if [ ! -f "${DB_PATH}" ]; then
  echo "Base introuvable : ${DB_PATH}"
  exit 1
fi

mkdir -p "${BACKUP_DIR}"
python3 - "${DB_PATH}" "${DEST}" <<'PY'
import os, sqlite3, sys
from pathlib import Path

src_path, dst_path = sys.argv[1], sys.argv[2]
tmp_path = f"{dst_path}.tmp"
src = sqlite3.connect(src_path, timeout=30.0)
dst = sqlite3.connect(tmp_path)
try:
    src.backup(dst)
    ok = dst.execute("PRAGMA integrity_check;").fetchone()[0]
    if str(ok).lower() != "ok":
        raise SystemExit(f"Échec intégrité sauvegarde : {ok}")
    dst.close()
    dst = None
    os.replace(tmp_path, dst_path)
except Exception:
    if dst is not None:
        dst.close()
    for suffix in ("", "-wal", "-shm"):
        Path(f"{tmp_path}{suffix}").unlink(missing_ok=True)
    raise
finally:
    if dst is not None:
        dst.close()
    src.close()
    for suffix in ("-wal", "-shm"):
        Path(f"{tmp_path}{suffix}").unlink(missing_ok=True)
print(f"Sauvegarde vérifiée créée : {dst_path}")
PY
