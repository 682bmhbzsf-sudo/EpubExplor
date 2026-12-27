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
import sqlite3, sys
src_path, dst_path = sys.argv[1], sys.argv[2]
with sqlite3.connect(src_path) as src, sqlite3.connect(dst_path) as dst:
    src.backup(dst)
    ok = dst.execute("PRAGMA integrity_check;").fetchone()[0]
    if str(ok).lower() != "ok":
        raise SystemExit(f"Échec intégrité sauvegarde : {ok}")
print(f"Sauvegarde vérifiée créée : {dst_path}")
PY
