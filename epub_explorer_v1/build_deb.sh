#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PKG_NAME="epub-explorer"
VERSION="$(python3 -c "import sys; sys.path.insert(0, '${PROJECT_DIR}'); from epub_explorer import __version__; print(__version__)")"
ARCH="all"
OUT_DIR="${1:-${PROJECT_DIR}/dist}"
WORK_DIR="$(mktemp -d -t epub-explorer-deb-XXXXXX)"
PKG_DIR="${WORK_DIR}/${PKG_NAME}_${VERSION}_${ARCH}"
DEB_FILE="${OUT_DIR}/${PKG_NAME}_${VERSION}_${ARCH}.deb"

trap 'rm -rf "${WORK_DIR}"' EXIT

mkdir -p "${OUT_DIR}"
mkdir -p "${PKG_DIR}/DEBIAN"
mkdir -p "${PKG_DIR}/usr/lib/epub-explorer"
mkdir -p "${PKG_DIR}/usr/bin"
mkdir -p "${PKG_DIR}/usr/share/applications"
mkdir -p "${PKG_DIR}/usr/share/icons/hicolor/scalable/apps"
mkdir -p "${PKG_DIR}/usr/share/doc/epub-explorer"
mkdir -p "${PKG_DIR}/usr/share/man/man1"

# Copier le code source applicatif (sans caches ni environnements locaux)
cp -r "${PROJECT_DIR}/epub_explorer" "${PKG_DIR}/usr/lib/epub-explorer/"
cp -r "${PROJECT_DIR}/tests" "${PKG_DIR}/usr/lib/epub-explorer/"
cp "${PROJECT_DIR}/requirements.txt" "${PKG_DIR}/usr/lib/epub-explorer/"
if [ -f "${PROJECT_DIR}/requirements-semantic.txt" ]; then
  cp "${PROJECT_DIR}/requirements-semantic.txt" "${PKG_DIR}/usr/lib/epub-explorer/"
fi
cp "${PROJECT_DIR}/backup.sh" "${PKG_DIR}/usr/lib/epub-explorer/"
cp "${PROJECT_DIR}/sample_epubs_generator.py" "${PKG_DIR}/usr/lib/epub-explorer/"
if [ -f "${PROJECT_DIR}/benchmark_load.py" ]; then
  cp "${PROJECT_DIR}/benchmark_load.py" "${PKG_DIR}/usr/lib/epub-explorer/"
  chmod 0755 "${PKG_DIR}/usr/lib/epub-explorer/benchmark_load.py"
fi
find "${PKG_DIR}/usr/lib/epub-explorer" -type d -name "__pycache__" -exec rm -rf {} +
find "${PKG_DIR}/usr/lib/epub-explorer" -type f -name "*.pyc" -delete
chmod 0755 "${PKG_DIR}/usr/lib/epub-explorer/backup.sh"

# Lanceur principal (utilise le venv utilisateur isolé)
cat > "${PKG_DIR}/usr/bin/epub-explorer" <<'EOF'
#!/bin/bash
set -euo pipefail

APP_DIR="/usr/lib/epub-explorer"
DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/epub-explorer"
VENV_PY="${DATA_DIR}/venv/bin/python"

if [ ! -x "${VENV_PY}" ]; then
  echo "Environnement virtuel EPUB Explorer introuvable (${VENV_PY})."
  echo "Exécutez d'abord : epub-explorer-setup"
  if command -v notify-send >/dev/null 2>&1; then
    notify-send "EPUB Explorer" "Lancez 'epub-explorer-setup' dans un terminal pour finaliser l'environnement Python." || true
  fi
  exit 1
fi

export PYTHONPATH="${APP_DIR}${PYTHONPATH:+:$PYTHONPATH}"
exec "${VENV_PY}" -m epub_explorer.main "$@"
EOF
chmod 0755 "${PKG_DIR}/usr/bin/epub-explorer"

# Assistant de configuration du venv utilisateur (sans modifier les paquets système)
cat > "${PKG_DIR}/usr/bin/epub-explorer-setup" <<'EOF'
#!/bin/bash
set -euo pipefail

APP_DIR="/usr/lib/epub-explorer"
DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/epub-explorer"
VENV_DIR="${DATA_DIR}/venv"

echo "=== Configuration de l'environnement virtuel EPUB Explorer ==="
mkdir -p "${DATA_DIR}"

python3 - <<'PY'
import sqlite3, sys
conn = sqlite3.connect(":memory:")
conn.execute("CREATE VIRTUAL TABLE t USING fts5(x, tokenize='unicode61 remove_diacritics 2')")
print(f"SQLite {sqlite3.sqlite_version} avec FTS5 remove_diacritics=2 : OK")
PY

if [ ! -d "${VENV_DIR}" ]; then
  echo "Création du venv isolé dans ${VENV_DIR}..."
  python3 -m venv "${VENV_DIR}"
fi

"${VENV_DIR}/bin/python" -m pip install --upgrade pip
"${VENV_DIR}/bin/pip" install -r "${APP_DIR}/requirements.txt"

echo ""
echo "Configuration terminée. Vous pouvez lancer : epub-explorer"
EOF
chmod 0755 "${PKG_DIR}/usr/bin/epub-explorer-setup"

# Interface CLI JSON autonome (stdlib Python 3)
cat > "${PKG_DIR}/usr/bin/epub-explorer-cli" <<'EOF'
#!/bin/bash
set -euo pipefail
export PYTHONPATH="/usr/lib/epub-explorer${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m epub_explorer.cli "$@"
EOF
chmod 0755 "${PKG_DIR}/usr/bin/epub-explorer-cli"

# Utilitaire de sauvegarde SQLite
cat > "${PKG_DIR}/usr/bin/epub-explorer-backup" <<'EOF'
#!/bin/bash
set -euo pipefail
exec /usr/lib/epub-explorer/backup.sh "$@"
EOF
chmod 0755 "${PKG_DIR}/usr/bin/epub-explorer-backup"

# Intégration bureau XDG
cat > "${PKG_DIR}/usr/share/applications/epub-explorer.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=EPUB Explorer
Comment=Recherche plein texte, indexation SQLite FTS5 et lecture sécurisée de livres EPUB
Exec=/usr/bin/epub-explorer
Icon=epub-explorer
StartupWMClass=epub-explorer
Terminal=false
Categories=Office;Viewer;Utility;
Keywords=epub;ebook;lecture;recherche;sqlite;fts5;
EOF
cp "${PROJECT_DIR}/epub-explorer.svg" "${PKG_DIR}/usr/share/icons/hicolor/scalable/apps/epub-explorer.svg"

# Documentation
cp "${PROJECT_DIR}/README.md" "${PKG_DIR}/usr/share/doc/epub-explorer/README.md"
cp "${PROJECT_DIR}/CHANGELOG.md" "${PKG_DIR}/usr/share/doc/epub-explorer/CHANGELOG.md"
cp "${PROJECT_DIR}/CONTEXT.md" "${PKG_DIR}/usr/share/doc/epub-explorer/CONTEXT.md"
cp "${PROJECT_DIR}/RELEASE_NOTES.md" "${PKG_DIR}/usr/share/doc/epub-explorer/RELEASE_NOTES.md"
if [ -d "${PROJECT_DIR}/docs" ]; then
  cp -r "${PROJECT_DIR}/docs" "${PKG_DIR}/usr/share/doc/epub-explorer/"
fi
if [ -d "${PROJECT_DIR}/assets" ]; then
  cp -r "${PROJECT_DIR}/assets" "${PKG_DIR}/usr/share/doc/epub-explorer/"
fi
cat > "${PKG_DIR}/usr/share/doc/epub-explorer/copyright" <<EOF
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: epub-explorer
Source: Local project release ${VERSION}

Files: *
Copyright: 2026-2027 EPUB Explorer contributors
License: Apache-2.0

License: Apache-2.0
 Licensed under the Apache License, Version 2.0 (the "License");
 you may not use this file except in compliance with the License.
 You may obtain a copy of the License at
 .
 http://www.apache.org/licenses/LICENSE-2.0
 .
 Unless required by applicable law or agreed to in writing, software
 distributed under the License is distributed on an "AS IS" BASIS,
 WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 .
 On Debian systems, the full text of the Apache License, Version 2.0
 can be found in the file '/usr/share/common-licenses/Apache-2.0'.
EOF

# Journal Debian (changelog.Debian.gz), compressé de façon reproductible
DEB_DATE="$(date -R -u -d "@${SOURCE_DATE_EPOCH:-$(git -C "${PROJECT_DIR}" log -1 --format=%ct 2>/dev/null || date +%s)}")"
cat > "${WORK_DIR}/changelog.Debian" <<EOF
epub-explorer (${VERSION}) unstable; urgency=medium

  * Version ${VERSION}. Détail des changements :
    /usr/share/doc/epub-explorer/CHANGELOG.md

 -- EPUB Explorer Release <release@local.invalid>  ${DEB_DATE}
EOF
gzip -9n -c "${WORK_DIR}/changelog.Debian" > "${PKG_DIR}/usr/share/doc/epub-explorer/changelog.Debian.gz"

# Pages de manuel (epub-explorer(1) ; les autres commandes renvoient vers elle)
if [ -f "${PROJECT_DIR}/docs/epub-explorer.1" ]; then
  sed "s/@VERSION@/${VERSION}/g" "${PROJECT_DIR}/docs/epub-explorer.1" | gzip -9n > "${PKG_DIR}/usr/share/man/man1/epub-explorer.1.gz"
  for cmd in epub-explorer-setup epub-explorer-cli epub-explorer-backup; do
    printf '.so man1/epub-explorer.1\n' | gzip -9n > "${PKG_DIR}/usr/share/man/man1/${cmd}.1.gz"
  done
fi

# Droits normalisés, indépendants de l'umask de la machine de construction
find "${PKG_DIR}/usr" -type d -exec chmod 0755 {} +
find "${PKG_DIR}/usr" -type f -exec chmod 0644 {} +
chmod 0755 "${PKG_DIR}/usr/bin/"* "${PKG_DIR}/usr/lib/epub-explorer/backup.sh"
if [ -f "${PKG_DIR}/usr/lib/epub-explorer/benchmark_load.py" ]; then
  chmod 0755 "${PKG_DIR}/usr/lib/epub-explorer/benchmark_load.py"
fi

# Calcul de la taille installée (en Kio)
INSTALLED_SIZE="$(du -sk "${PKG_DIR}/usr" | awk '{print $1}')"

cat > "${PKG_DIR}/DEBIAN/control" <<EOF
Package: ${PKG_NAME}
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: ${ARCH}
Installed-Size: ${INSTALLED_SIZE}
Depends: python3 (>= 3.11), python3-venv, python3-pip, libegl1, libgl1, libxkbcommon-x11-0, libxcb-cursor0, libnss3, libnspr4, libdbus-1-3, libatk1.0-0, libatk-bridge2.0-0, libcups2, libdrm2, libgbm1, libasound2t64 | libasound2, libxcomposite1, libxdamage1, libxfixes3, libxrandr2, libpango-1.0-0, libcairo2
Suggests: speech-dispatcher, espeak-ng, alsa-utils
Maintainer: EPUB Explorer Release <release@local.invalid>
Homepage: https://github.com/682bmhbzsf-sudo/EpubExplor
Description: Recherche plein texte et lecture sécurisée de fichiers EPUB
 Application desktop locale pour Debian 13 permettant de scanner les disques
 montés, extraire les métadonnées et chapitres EPUB 2/3, indexer en incrémental
 via SQLite FTS5 (insensible aux accents et à la casse) et lire les livres dans
 un lecteur sécurisé sans JavaScript ni accès réseau.
 .
 Après l'installation, chaque utilisateur lance 'epub-explorer-setup' pour
 créer son environnement virtuel Python isolé (~/.local/share/epub-explorer/venv)
 sans modifier les paquets système Debian.
EOF

cat > "${PKG_DIR}/DEBIAN/postinst" <<EOF
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
fi
echo ""
echo "EPUB Explorer ${VERSION} installé."
echo "Pour finaliser l'environnement virtuel Python utilisateur (sans modifier Debian) :"
echo "  epub-explorer-setup"
echo "Puis lancez :"
echo "  epub-explorer"
echo ""
exit 0
EOF
chmod 0755 "${PKG_DIR}/DEBIAN/postinst"

cat > "${PKG_DIR}/DEBIAN/prerm" <<'EOF'
#!/bin/sh
set -e
# Les données utilisateur (~/.local/share/epub-explorer) sont préservées.
exit 0
EOF
chmod 0755 "${PKG_DIR}/DEBIAN/prerm"

# Construction propre avec propriétaires root:root
dpkg-deb --build --root-owner-group "${PKG_DIR}" "${DEB_FILE}"

# Génération des sommes SHA-256
(
  cd "${OUT_DIR}"
  sha256sum "$(basename "${DEB_FILE}")" > SHA256SUMS
)

echo "Paquet construit : ${DEB_FILE}"
cat "${OUT_DIR}/SHA256SUMS"
