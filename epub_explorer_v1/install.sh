#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="${PROJECT_DIR}/.venv"

echo "=== Installation d'EPUB Explorer V1 (environnement virtuel isolé) ==="

if ! command -v python3 >/dev/null 2>&1; then
  echo "Erreur : python3 n'est pas installé. Installez python3 et python3-venv sur Debian 13."
  exit 1
fi

if ! python3 -m venv --help >/dev/null 2>&1; then
  echo "Erreur : le module venv est absent. Exécutez : sudo apt install python3-venv"
  exit 1
fi

python3 - <<'PY'
import sqlite3, sys
conn = sqlite3.connect(":memory:")
try:
    conn.execute("CREATE VIRTUAL TABLE t USING fts5(x, tokenize='unicode61 remove_diacritics 2')")
    print(f"SQLite {sqlite3.sqlite_version} avec FTS5 et remove_diacritics=2 : OK")
except Exception as exc:
    print(f"Erreur SQLite FTS5 : {exc}")
    sys.exit(1)
PY

if [ ! -d "${VENV_DIR}" ]; then
  echo "Création de l'environnement virtuel dans ${VENV_DIR}..."
  python3 -m venv "${VENV_DIR}"
fi

"${VENV_DIR}/bin/python" -m pip install --upgrade pip
"${VENV_DIR}/bin/pip" install -r "${PROJECT_DIR}/requirements.txt"

chmod +x "${PROJECT_DIR}/run.sh" "${PROJECT_DIR}/backup.sh"

# Installer un lanceur de bureau optionnel pour l'utilisateur courant
DESKTOP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "${DESKTOP_DIR}"
sed "s|__APP_DIR__|${PROJECT_DIR}|g" "${PROJECT_DIR}/epub-explorer.desktop" > "${DESKTOP_DIR}/epub-explorer.desktop"

echo ""
echo "Installation terminée sans modifier les paquets système Debian 13."
echo "Lancement : ${PROJECT_DIR}/run.sh"
echo "Tests     : ${VENV_DIR}/bin/python -m unittest discover -s tests -v"
