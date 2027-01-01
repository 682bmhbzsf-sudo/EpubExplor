"""Gestion de la base de données SQLite persistante, schéma, migrations et FTS5."""

from __future__ import annotations

import os
import shutil
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Set, Tuple, Union

from .models import ChapterData, ExtractedBook, ScanError

SCHEMA_VERSION = 3
_REQUIRED_TABLES = {"books", "locations", "chapters", "schema_migrations"}


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _is_under_any_dir(file_path: str, dirs: Set[str]) -> bool:
    norm = os.path.normpath(os.path.abspath(file_path))
    for d in dirs:
        nd = os.path.normpath(os.path.abspath(d))
        if norm == nd or norm.startswith(nd + os.sep):
            return True
    return False


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class DatabaseManager:
    """Encapsule toutes les opérations SQLite avec transactions, index et FTS5."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path).expanduser()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.last_migration_backup: Optional[Path] = None
        self._conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._configure_connection()
        self.initialize_schema()

    def _configure_connection(self) -> None:
        self._conn.execute("PRAGMA foreign_keys = ON;")
        self._conn.execute("PRAGMA busy_timeout = 30000;")
        try:
            self._conn.execute("PRAGMA journal_mode = WAL;")
        except sqlite3.OperationalError:
            pass
        self._conn.execute("PRAGMA synchronous = NORMAL;")
        self._conn.execute("PRAGMA temp_store = MEMORY;")

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    @property
    def connection(self) -> sqlite3.Connection:
        return self._conn

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.commit()
            except Exception:
                pass
            self._conn.close()

    def _get_current_schema_version(self) -> int:
        with self._lock:
            table_row = self._conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_migrations';"
            ).fetchone()
            if table_row is None:
                return 0
            val = self._conn.execute("SELECT MAX(version) FROM schema_migrations;").fetchone()[0]
            return int(val or 0)

    def _backup_before_migration(self, from_version: int, to_version: int) -> Path:
        ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        backup_dir = self.db_path.parent / "backups"
        dest = backup_dir / f"{self.db_path.stem}.pre-v{from_version}-to-v{to_version}-{ts}.db"
        try:
            verified = self.backup_to(dest)
        except Exception as exc:
            raise RuntimeError(
                f"Échec de la sauvegarde préalable avant migration v{from_version} -> v{to_version} : {exc}"
            ) from exc
        self.last_migration_backup = verified
        return verified

    @staticmethod
    def _execute_statements(conn: sqlite3.Connection, statements: Tuple[str, ...]) -> None:
        for stmt in statements:
            conn.execute(stmt)

    @staticmethod
    def _table_columns(conn: sqlite3.Connection, table_name: str) -> Set[str]:
        rows = conn.execute(f"PRAGMA table_info({table_name});").fetchall()
        return {str(r[1]) for r in rows}

    def initialize_schema(self) -> None:
        with self._lock:
            current = self._get_current_schema_version()
            if current >= SCHEMA_VERSION:
                return

            if self._conn.in_transaction:
                self._conn.commit()
            self._conn.execute("BEGIN IMMEDIATE;")
            try:
                self._conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS schema_migrations (
                        version INTEGER PRIMARY KEY,
                        applied_at TEXT NOT NULL
                    );
                    """
                )
                current = int(
                    self._conn.execute("SELECT MAX(version) FROM schema_migrations;").fetchone()[0] or 0
                )
                if 0 < current < SCHEMA_VERSION and self.db_path.exists() and self.db_path.stat().st_size > 0:
                    self._backup_before_migration(current, SCHEMA_VERSION)
                if current < 1:
                    self._apply_v1_schema(self._conn)
                    self._conn.execute(
                        "INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES (?, ?);",
                        (1, utc_now_iso()),
                    )
                if current < 2:
                    self._apply_v2_schema(self._conn)
                    self._conn.execute(
                        "INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES (?, ?);",
                        (2, utc_now_iso()),
                    )
                if current < 3:
                    self._apply_v3_schema(self._conn)
                    self._conn.execute(
                        "INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES (?, ?);",
                        (3, utc_now_iso()),
                    )
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    def _apply_v3_schema(self, conn: sqlite3.Connection) -> None:
        book_cols = self._table_columns(conn, "books")
        if "description" not in book_cols:
            conn.execute("ALTER TABLE books ADD COLUMN description TEXT NOT NULL DEFAULT '';")

        hist_cols = self._table_columns(conn, "reading_history")
        if "is_finished" not in hist_cols:
            conn.execute("ALTER TABLE reading_history ADD COLUMN is_finished INTEGER NOT NULL DEFAULT 0;")

        self._execute_statements(
            conn,
            (
                """
                CREATE TABLE IF NOT EXISTS scan_queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    scan_history_id INTEGER NOT NULL,
                    file_path TEXT NOT NULL,
                    volume_id TEXT NOT NULL,
                    file_size INTEGER NOT NULL DEFAULT 0,
                    file_mtime REAL NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'pending',
                    attempts INTEGER NOT NULL DEFAULT 0,
                    error_message TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    UNIQUE(scan_history_id, file_path),
                    FOREIGN KEY (scan_history_id) REFERENCES scan_history(id) ON DELETE CASCADE
                );
                """,
                "CREATE INDEX IF NOT EXISTS idx_scan_queue_status ON scan_queue(scan_history_id, status, id);",
                """
                CREATE TABLE IF NOT EXISTS chapter_embeddings (
                    chapter_id INTEGER NOT NULL,
                    book_id INTEGER NOT NULL,
                    model_name TEXT NOT NULL,
                    dimension INTEGER NOT NULL,
                    embedding BLOB NOT NULL,
                    content_sha256 TEXT NOT NULL,
                    excerpt TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (chapter_id, model_name),
                    FOREIGN KEY (chapter_id) REFERENCES chapters(id) ON DELETE CASCADE,
                    FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE
                );
                """,
                "CREATE INDEX IF NOT EXISTS idx_embeddings_model_book ON chapter_embeddings(model_name, book_id);",
                "CREATE INDEX IF NOT EXISTS idx_books_last_indexed ON books(last_indexed DESC);",
            ),
        )

        # Étendre chapters_fts avec book_description sans perdre de données
        fts_cols = self._table_columns(conn, "chapters_fts")
        if "book_description" not in fts_cols:
            conn.execute("DROP TABLE IF EXISTS chapters_fts;")
            conn.execute(
                """
                CREATE VIRTUAL TABLE chapters_fts USING fts5(
                    chapter_id UNINDEXED,
                    book_id UNINDEXED,
                    book_title,
                    book_authors,
                    book_description,
                    chapter_title,
                    extracted_text,
                    tokenize = 'unicode61 remove_diacritics 2'
                );
                """
            )
            conn.execute(
                """
                INSERT INTO chapters_fts (chapter_id, book_id, book_title, book_authors, book_description, chapter_title, extracted_text)
                SELECT c.id, c.book_id, b.title, b.authors, b.description, c.chapter_title, c.extracted_text
                FROM chapters c
                JOIN books b ON b.id = c.book_id;
                """
            )

    def _apply_v2_schema(self, conn: sqlite3.Connection) -> None:
        self._execute_statements(
            conn,
            (
                """
                CREATE TABLE IF NOT EXISTS scan_errors (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    scan_history_id INTEGER NOT NULL,
                    file_path TEXT NOT NULL,
                    message TEXT NOT NULL,
                    stage TEXT NOT NULL DEFAULT 'indexing',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (scan_history_id) REFERENCES scan_history(id) ON DELETE CASCADE
                );
                """,
                "CREATE INDEX IF NOT EXISTS idx_scan_errors_scan_id ON scan_errors(scan_history_id);",
            ),
        )

    def _apply_v1_schema(self, conn: sqlite3.Connection) -> None:
        self._execute_statements(
            conn,
            (
                """
                CREATE TABLE IF NOT EXISTS books (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    authors TEXT NOT NULL DEFAULT '',
                    publisher TEXT NOT NULL DEFAULT '',
                    language TEXT NOT NULL DEFAULT '',
                    publication_date TEXT NOT NULL DEFAULT '',
                    isbn TEXT NOT NULL DEFAULT '',
                    file_size INTEGER NOT NULL DEFAULT 0,
                    sha256 TEXT NOT NULL UNIQUE,
                    word_count INTEGER NOT NULL DEFAULT 0,
                    chapter_count INTEGER NOT NULL DEFAULT 0,
                    last_indexed TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'indexed'
                );
                """,
                """
                CREATE TABLE IF NOT EXISTS locations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    book_id INTEGER NOT NULL,
                    file_path TEXT NOT NULL UNIQUE,
                    volume_id TEXT NOT NULL,
                    last_seen TEXT NOT NULL,
                    file_size INTEGER NOT NULL DEFAULT 0,
                    file_mtime REAL NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'available',
                    FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE
                );
                """,
                """
                CREATE TABLE IF NOT EXISTS chapters (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    book_id INTEGER NOT NULL,
                    chapter_order INTEGER NOT NULL,
                    chapter_title TEXT NOT NULL,
                    source_href TEXT NOT NULL,
                    extracted_text TEXT NOT NULL,
                    word_count INTEGER NOT NULL DEFAULT 0,
                    UNIQUE(book_id, chapter_order),
                    FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE
                );
                """,
                """
                CREATE TABLE IF NOT EXISTS favorites (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    book_id INTEGER NOT NULL,
                    chapter_id INTEGER,
                    passage TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE,
                    FOREIGN KEY (chapter_id) REFERENCES chapters(id) ON DELETE SET NULL
                );
                """,
                """
                CREATE TABLE IF NOT EXISTS reading_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    book_id INTEGER NOT NULL UNIQUE,
                    chapter_id INTEGER,
                    reading_position REAL NOT NULL DEFAULT 0.0,
                    last_opened TEXT NOT NULL,
                    FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE,
                    FOREIGN KEY (chapter_id) REFERENCES chapters(id) ON DELETE SET NULL
                );
                """,
                """
                CREATE TABLE IF NOT EXISTS scan_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    volume_path TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    finished_at TEXT,
                    discovered_count INTEGER NOT NULL DEFAULT 0,
                    indexed_count INTEGER NOT NULL DEFAULT 0,
                    error_count INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'running'
                );
                """,
                "CREATE INDEX IF NOT EXISTS idx_books_title ON books(title);",
                "CREATE INDEX IF NOT EXISTS idx_books_authors ON books(authors);",
                "CREATE INDEX IF NOT EXISTS idx_books_language ON books(language);",
                "CREATE INDEX IF NOT EXISTS idx_books_status ON books(status);",
                "CREATE INDEX IF NOT EXISTS idx_locations_book_id ON locations(book_id);",
                "CREATE INDEX IF NOT EXISTS idx_locations_volume_id ON locations(volume_id);",
                "CREATE INDEX IF NOT EXISTS idx_locations_status ON locations(status);",
                "CREATE INDEX IF NOT EXISTS idx_chapters_book_id ON chapters(book_id);",
                "CREATE INDEX IF NOT EXISTS idx_favorites_book_id ON favorites(book_id);",
                "CREATE INDEX IF NOT EXISTS idx_reading_history_last_opened ON reading_history(last_opened DESC);",
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS chapters_fts USING fts5(
                    chapter_id UNINDEXED,
                    book_id UNINDEXED,
                    book_title,
                    book_authors,
                    chapter_title,
                    extracted_text,
                    tokenize = 'unicode61 remove_diacritics 2'
                );
                """,
            ),
        )

    # ── Gestion des livres et emplacements ────────────────────────────────────

    def get_book_by_sha256(self, sha256: str) -> Optional[sqlite3.Row]:
        return self._conn.execute(
            "SELECT * FROM books WHERE sha256 = ?;",
            (sha256,),
        ).fetchone()

    def get_book_by_id(self, book_id: int) -> Optional[Dict[str, Any]]:
        row = self._conn.execute("SELECT * FROM books WHERE id = ?;", (book_id,)).fetchone()
        if row is None:
            return None
        book = dict(row)
        book["locations"] = [
            dict(loc)
            for loc in self._conn.execute(
                "SELECT * FROM locations WHERE book_id = ? ORDER BY status = 'available' DESC, last_seen DESC;",
                (book_id,),
            ).fetchall()
        ]
        book["chapters"] = [
            dict(ch)
            for ch in self._conn.execute(
                """
                SELECT id, book_id, chapter_order, chapter_title, source_href, word_count
                FROM chapters WHERE book_id = ? ORDER BY chapter_order ASC;
                """,
                (book_id,),
            ).fetchall()
        ]
        return book

    def get_location_by_path(self, file_path: str) -> Optional[sqlite3.Row]:
        return self._conn.execute(
            """
            SELECT l.*, b.sha256, b.title, b.status AS book_status
            FROM locations l
            JOIN books b ON b.id = l.book_id
            WHERE l.file_path = ?;
            """,
            (file_path,),
        ).fetchone()

    def upsert_book_with_chapters(
        self,
        extracted: ExtractedBook,
        sha256: str,
        file_size: int,
        file_path: str,
        volume_id: str,
        file_mtime: float,
    ) -> Tuple[int, bool]:
        """
        Insère ou met à jour un livre, ses chapitres et son index FTS5.
        Retourne (book_id, created_new).
        """
        now = utc_now_iso()
        meta = extracted.metadata
        with self.transaction() as conn:
            existing = conn.execute("SELECT id FROM books WHERE sha256 = ?;", (sha256,)).fetchone()
            created = existing is None
            if existing:
                book_id = int(existing["id"])
                conn.execute(
                    """
                    UPDATE books
                    SET title = ?, authors = ?, publisher = ?, language = ?,
                        publication_date = ?, isbn = ?, description = ?, file_size = ?,
                        word_count = ?, chapter_count = ?, last_indexed = ?, status = 'indexed'
                    WHERE id = ?;
                    """,
                    (
                        meta.title,
                        meta.authors,
                        meta.publisher,
                        meta.language,
                        meta.publication_date,
                        meta.isbn,
                        meta.description,
                        file_size,
                        extracted.word_count,
                        extracted.chapter_count,
                        now,
                        book_id,
                    ),
                )
                self._replace_chapters(
                    conn,
                    book_id,
                    meta.title,
                    meta.authors,
                    meta.description,
                    extracted.chapters,
                )
            else:
                cur = conn.execute(
                    """
                    INSERT INTO books (
                        title, authors, publisher, language, publication_date, isbn, description,
                        file_size, sha256, word_count, chapter_count, last_indexed, status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'indexed');
                    """,
                    (
                        meta.title,
                        meta.authors,
                        meta.publisher,
                        meta.language,
                        meta.publication_date,
                        meta.isbn,
                        meta.description,
                        file_size,
                        sha256,
                        extracted.word_count,
                        extracted.chapter_count,
                        now,
                    ),
                )
                book_id = int(cur.lastrowid)
                self._replace_chapters(
                    conn,
                    book_id,
                    meta.title,
                    meta.authors,
                    meta.description,
                    extracted.chapters,
                )

            conn.execute(
                """
                INSERT INTO locations (book_id, file_path, volume_id, last_seen, file_size, file_mtime, status)
                VALUES (?, ?, ?, ?, ?, ?, 'available')
                ON CONFLICT(file_path) DO UPDATE SET
                    book_id = excluded.book_id,
                    volume_id = excluded.volume_id,
                    last_seen = excluded.last_seen,
                    file_size = excluded.file_size,
                    file_mtime = excluded.file_mtime,
                    status = 'available';
                """,
                (book_id, file_path, volume_id, now, file_size, file_mtime),
            )
            return book_id, created

    def _replace_chapters(
        self,
        conn: sqlite3.Connection,
        book_id: int,
        book_title: str,
        book_authors: str,
        book_description: str,
        chapters: List[ChapterData],
    ) -> None:
        conn.execute("DELETE FROM chapters_fts WHERE book_id = ?;", (book_id,))
        conn.execute("DELETE FROM chapters WHERE book_id = ?;", (book_id,))
        for ch in chapters:
            cur = conn.execute(
                """
                INSERT INTO chapters (book_id, chapter_order, chapter_title, source_href, extracted_text, word_count)
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (book_id, ch.chapter_order, ch.chapter_title, ch.source_href, ch.extracted_text, ch.word_count),
            )
            chapter_id = int(cur.lastrowid)
            conn.execute(
                """
                INSERT INTO chapters_fts (
                    chapter_id, book_id, book_title, book_authors, book_description, chapter_title, extracted_text
                ) VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                (chapter_id, book_id, book_title, book_authors, book_description, ch.chapter_title, ch.extracted_text),
            )

    def register_location(
        self,
        book_id: int,
        file_path: str,
        volume_id: str,
        file_size: int,
        file_mtime: float,
    ) -> None:
        now = utc_now_iso()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO locations (book_id, file_path, volume_id, last_seen, file_size, file_mtime, status)
                VALUES (?, ?, ?, ?, ?, ?, 'available')
                ON CONFLICT(file_path) DO UPDATE SET
                    book_id = excluded.book_id,
                    volume_id = excluded.volume_id,
                    last_seen = excluded.last_seen,
                    file_size = excluded.file_size,
                    file_mtime = excluded.file_mtime,
                    status = 'available';
                """,
                (book_id, file_path, volume_id, now, file_size, file_mtime),
            )
            conn.execute("UPDATE books SET status = 'indexed' WHERE id = ?;", (book_id,))

    def count_locations_in_root(self, root_dir: str, seen_paths: Optional[set[str]] = None) -> int:
        norm_root = os.path.normpath(os.path.abspath(root_dir))
        prefix = norm_root.rstrip("/") + "/"
        like_pattern = _escape_like(prefix) + "%"
        with self._lock:
            rows = self._conn.execute(
                "SELECT file_path FROM locations WHERE file_path LIKE ? ESCAPE '\\' OR file_path = ?;",
                (like_pattern, norm_root),
            ).fetchall()
        seen_norm = {os.path.normpath(os.path.abspath(p)) for p in (seen_paths or set())}
        return sum(1 for r in rows if os.path.normpath(os.path.abspath(r["file_path"])) not in seen_norm)

    def mark_missing_locations_in_root(
        self,
        root_dir: str,
        seen_paths: set[str],
        excluded_dirs: Optional[Set[str]] = None,
        return_preserved: bool = False,
    ) -> Union[int, Tuple[int, int]]:
        """
        Marque les emplacements absents sous root_dir sans jamais supprimer les données.
        Ignore strictement tout emplacement inclus dans `excluded_dirs` (dossiers ou fichiers
        inaccessibles pendant le parcours) ainsi que les volumes hors ligne.
        """
        norm_root = os.path.normpath(os.path.abspath(root_dir))
        prefix = norm_root.rstrip("/") + "/"
        like_pattern = _escape_like(prefix) + "%"
        seen_norm = {os.path.normpath(os.path.abspath(p)) for p in seen_paths}
        excluded_norm = {os.path.normpath(os.path.abspath(d)) for d in (excluded_dirs or set())}

        with self._lock:
            rows = self._conn.execute(
                "SELECT id, book_id, file_path, status FROM locations WHERE file_path LIKE ? ESCAPE '\\' OR file_path = ?;",
                (like_pattern, norm_root),
            ).fetchall()
            missing = 0
            preserved = 0
            with self.transaction() as conn:
                for row in rows:
                    fp = os.path.normpath(os.path.abspath(row["file_path"]))
                    if fp in seen_norm:
                        continue
                    if row["status"] == "volume_offline":
                        preserved += 1
                        continue
                    if excluded_norm and _is_under_any_dir(fp, excluded_norm):
                        preserved += 1
                        continue
                    if row["status"] != "missing":
                        conn.execute("UPDATE locations SET status = 'missing' WHERE id = ?;", (row["id"],))
                        missing += 1
                    remaining = conn.execute(
                        "SELECT COUNT(*) FROM locations WHERE book_id = ? AND status = 'available';",
                        (row["book_id"],),
                    ).fetchone()[0]
                    if remaining == 0:
                        conn.execute("UPDATE books SET status = 'missing' WHERE id = ?;", (row["book_id"],))
        if return_preserved:
            return missing, preserved
        return missing

    def mark_volume_disconnected(self, volume_id: str) -> int:
        with self.transaction() as conn:
            cur = conn.execute(
                "UPDATE locations SET status = 'volume_offline' WHERE volume_id = ?;",
                (volume_id,),
            )
            return int(cur.rowcount)

    def list_missing_books(self) -> List[Dict[str, Any]]:
        """Livres dont aucun emplacement n'est disponible (fichier déplacé, renommé ou supprimé)."""
        rows = self._conn.execute(
            """
            SELECT b.id, b.title, b.authors, b.sha256, b.file_size,
                   (SELECT l.file_path FROM locations l WHERE l.book_id = b.id
                    ORDER BY l.last_seen DESC LIMIT 1) AS last_path
            FROM books b
            WHERE b.status = 'missing'
            ORDER BY b.title COLLATE NOCASE;
            """
        ).fetchall()
        return [dict(r) for r in rows]

    def relink_book(self, book_id: int, file_path: str, volume_id: str, file_size: int, file_mtime: float) -> None:
        """Nouvel emplacement d'un livre déplacé : l'ancien chemin disparu est oublié."""
        self.register_location(book_id, file_path, volume_id, file_size, file_mtime)
        with self.transaction() as conn:
            conn.execute(
                "DELETE FROM locations WHERE book_id = ? AND status = 'missing' AND file_path != ?;",
                (book_id, file_path),
            )

    def remove_book(self, book_id: int) -> None:
        with self.transaction() as conn:
            conn.execute("DELETE FROM chapters_fts WHERE book_id = ?;", (book_id,))
            conn.execute("DELETE FROM books WHERE id = ?;", (book_id,))

    def _build_books_filter_sql(
        self,
        title_filter: str = "",
        author_filter: str = "",
        language_filter: str = "",
        folder_filter: str = "",
        volume_filter: str = "",
        publisher_filter: str = "",
        year_from: int = 0,
        year_to: int = 0,
        shelf: str = "all",
        duplicates_only: bool = False,
    ) -> Tuple[str, List[Any]]:
        clauses: List[str] = []
        params: List[Any] = []
        if title_filter.strip():
            clauses.append("(b.title LIKE ? ESCAPE '\\' OR b.description LIKE ? ESCAPE '\\')")
            pat = f"%{_escape_like(title_filter.strip())}%"
            params.extend([pat, pat])
        if author_filter.strip():
            clauses.append("b.authors LIKE ? ESCAPE '\\'")
            params.append(f"%{_escape_like(author_filter.strip())}%")
        if language_filter.strip():
            clauses.append("LOWER(b.language) = LOWER(?)")
            params.append(language_filter.strip())
        if folder_filter.strip():
            clauses.append(
                "EXISTS (SELECT 1 FROM locations lf WHERE lf.book_id = b.id AND lf.file_path LIKE ? ESCAPE '\\')"
            )
            params.append(f"%{_escape_like(folder_filter.strip())}%")
        if volume_filter.strip():
            clauses.append("EXISTS (SELECT 1 FROM locations lv WHERE lv.book_id = b.id AND lv.volume_id = ?)")
            params.append(volume_filter.strip())
        if publisher_filter.strip():
            clauses.append("b.publisher = ?")
            params.append(publisher_filter.strip())
        if year_from or year_to:
            # Année = 4 premiers caractères de dc:date (« 2019 », « 2019-05-02 », « 2019-05-02T… »)
            clauses.append("substr(b.publication_date, 1, 4) GLOB '[0-9][0-9][0-9][0-9]'")
            if year_from:
                clauses.append("CAST(substr(b.publication_date, 1, 4) AS INTEGER) >= ?")
                params.append(int(year_from))
            if year_to:
                clauses.append("CAST(substr(b.publication_date, 1, 4) AS INTEGER) <= ?")
                params.append(int(year_to))
        if duplicates_only:
            clauses.append("(SELECT COUNT(*) FROM locations ld WHERE ld.book_id = b.id) > 1")

        shelf_key = (shelf or "all").strip().lower()
        if shelf_key == "recent_opened":
            clauses.append("EXISTS (SELECT 1 FROM reading_history rh WHERE rh.book_id = b.id)")
        elif shelf_key == "in_progress":
            clauses.append(
                "EXISTS (SELECT 1 FROM reading_history rh WHERE rh.book_id = b.id AND rh.is_finished = 0 AND rh.reading_position > 0 AND rh.reading_position < 0.98)"
            )
        elif shelf_key == "finished":
            clauses.append(
                "EXISTS (SELECT 1 FROM reading_history rh WHERE rh.book_id = b.id AND (rh.is_finished = 1 OR rh.reading_position >= 0.98))"
            )
        elif shelf_key == "favorites":
            clauses.append("EXISTS (SELECT 1 FROM favorites fv WHERE fv.book_id = b.id)")
        elif shelf_key == "unread":
            clauses.append("NOT EXISTS (SELECT 1 FROM reading_history rh WHERE rh.book_id = b.id)")

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        return where_sql, params

    def list_books(
        self,
        title_filter: str = "",
        author_filter: str = "",
        language_filter: str = "",
        folder_filter: str = "",
        volume_filter: str = "",
        publisher_filter: str = "",
        year_from: int = 0,
        year_to: int = 0,
        shelf: str = "all",
        duplicates_only: bool = False,
        sort_by: str = "title",
        sort_dir: str = "asc",
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        shelf_key = (shelf or "all").strip().lower()
        allowed_sorts = {
            "title": "b.title COLLATE NOCASE",
            "authors": "b.authors COLLATE NOCASE",
            "word_count": "b.word_count",
            "chapter_count": "b.chapter_count",
            "last_indexed": "b.last_indexed",
            "publication_date": "b.publication_date",
            "last_opened": "COALESCE(rh_cur.last_opened, '')",
        }
        if shelf_key == "recent_opened" and sort_by == "title":
            order_col = "COALESCE(rh_cur.last_opened, '')"
            direction = "DESC"
        elif shelf_key == "recently_added" and sort_by == "title":
            order_col = "b.last_indexed"
            direction = "DESC"
        else:
            order_col = allowed_sorts.get(sort_by, "b.title COLLATE NOCASE")
            direction = "DESC" if sort_dir.lower() == "desc" else "ASC"

        where_sql, params = self._build_books_filter_sql(
            title_filter=title_filter,
            author_filter=author_filter,
            language_filter=language_filter,
            folder_filter=folder_filter,
            volume_filter=volume_filter,
            publisher_filter=publisher_filter,
            year_from=year_from,
            year_to=year_to,
            shelf=shelf_key,
            duplicates_only=duplicates_only,
        )
        limit_sql = ""
        if limit is not None:
            limit_sql = "LIMIT ? OFFSET ?"
            params = list(params) + [max(1, min(500, int(limit))), max(0, int(offset))]

        sql = f"""
            SELECT b.*,
                   rh_cur.chapter_id AS last_chapter_id,
                   rh_cur.reading_position AS reading_position,
                   rh_cur.last_opened AS last_opened,
                   COALESCE(rh_cur.is_finished, 0) AS is_finished,
                   (SELECT file_path FROM locations l WHERE l.book_id = b.id
                    ORDER BY l.status = 'available' DESC, l.last_seen DESC LIMIT 1) AS primary_path,
                   (SELECT volume_id FROM locations l WHERE l.book_id = b.id
                    ORDER BY l.status = 'available' DESC, l.last_seen DESC LIMIT 1) AS primary_volume_id,
                   (SELECT status FROM locations l WHERE l.book_id = b.id
                    ORDER BY l.status = 'available' DESC, l.last_seen DESC LIMIT 1) AS location_status,
                   (SELECT COUNT(*) FROM locations l WHERE l.book_id = b.id) AS location_count,
                   (SELECT COUNT(*) FROM favorites fv WHERE fv.book_id = b.id) AS favorite_count
            FROM books b
            LEFT JOIN reading_history rh_cur ON rh_cur.book_id = b.id
            {where_sql}
            ORDER BY {order_col} {direction}, b.id ASC
            {limit_sql};
        """
        return [dict(r) for r in self._conn.execute(sql, params).fetchall()]

    def list_books_paginated(
        self,
        title_filter: str = "",
        author_filter: str = "",
        language_filter: str = "",
        folder_filter: str = "",
        volume_filter: str = "",
        publisher_filter: str = "",
        year_from: int = 0,
        year_to: int = 0,
        shelf: str = "all",
        duplicates_only: bool = False,
        sort_by: str = "title",
        sort_dir: str = "asc",
        page: int = 1,
        page_size: int = 50,
    ) -> Dict[str, Any]:
        safe_page = max(1, int(page))
        safe_size = max(1, min(200, int(page_size)))
        where_sql, params = self._build_books_filter_sql(
            title_filter=title_filter,
            author_filter=author_filter,
            language_filter=language_filter,
            folder_filter=folder_filter,
            volume_filter=volume_filter,
            publisher_filter=publisher_filter,
            year_from=year_from,
            year_to=year_to,
            shelf=shelf,
            duplicates_only=duplicates_only,
        )
        total = int(
            self._conn.execute(f"SELECT COUNT(*) FROM books b {where_sql};", params).fetchone()[0]
        )
        books = self.list_books(
            title_filter=title_filter,
            author_filter=author_filter,
            language_filter=language_filter,
            folder_filter=folder_filter,
            volume_filter=volume_filter,
            publisher_filter=publisher_filter,
            year_from=year_from,
            year_to=year_to,
            shelf=shelf,
            duplicates_only=duplicates_only,
            sort_by=sort_by,
            sort_dir=sort_dir,
            limit=safe_size,
            offset=(safe_page - 1) * safe_size,
        )
        return {
            "books": books,
            "total": total,
            "page": safe_page,
            "page_size": safe_size,
        }

    def get_library_shelf_counts(self) -> Dict[str, int]:
        row = self._conn.execute(
            """
            SELECT
                COUNT(*) AS all_count,
                SUM(CASE WHEN rh.book_id IS NOT NULL THEN 1 ELSE 0 END) AS recent_opened,
                SUM(CASE WHEN rh.book_id IS NOT NULL AND rh.is_finished = 0 AND rh.reading_position > 0 AND rh.reading_position < 0.98 THEN 1 ELSE 0 END) AS in_progress,
                SUM(CASE WHEN rh.book_id IS NOT NULL AND (rh.is_finished = 1 OR rh.reading_position >= 0.98) THEN 1 ELSE 0 END) AS finished,
                SUM(CASE WHEN EXISTS (SELECT 1 FROM favorites fv WHERE fv.book_id = b.id) THEN 1 ELSE 0 END) AS favorites,
                SUM(CASE WHEN rh.book_id IS NULL THEN 1 ELSE 0 END) AS unread
            FROM books b
            LEFT JOIN reading_history rh ON rh.book_id = b.id;
            """
        ).fetchone()
        return {
            "all": int(row["all_count"] or 0),
            "recent_opened": int(row["recent_opened"] or 0),
            "in_progress": int(row["in_progress"] or 0),
            "finished": int(row["finished"] or 0),
            "favorites": int(row["favorites"] or 0),
            "unread": int(row["unread"] or 0),
            "recently_added": int(row["all_count"] or 0),
        }

    def list_publishers(self) -> List[str]:
        rows = self._conn.execute(
            "SELECT DISTINCT publisher FROM books WHERE TRIM(publisher) != '' ORDER BY publisher COLLATE NOCASE ASC;"
        ).fetchall()
        return [str(r[0]) for r in rows]

    def list_publication_years(self) -> List[int]:
        rows = self._conn.execute(
            """
            SELECT DISTINCT CAST(substr(publication_date, 1, 4) AS INTEGER) AS y FROM books
            WHERE substr(publication_date, 1, 4) GLOB '[0-9][0-9][0-9][0-9]' ORDER BY y DESC;
            """
        ).fetchall()
        return [int(r[0]) for r in rows if r[0]]

    def list_languages(self) -> List[str]:
        rows = self._conn.execute(
            "SELECT DISTINCT language FROM books WHERE language != '' ORDER BY language ASC;"
        ).fetchall()
        return [str(r[0]) for r in rows]

    def list_indexed_volumes(self) -> List[str]:
        rows = self._conn.execute(
            "SELECT DISTINCT volume_id FROM locations WHERE volume_id != '' ORDER BY volume_id ASC;"
        ).fetchall()
        return [str(r[0]) for r in rows]

    def list_indexed_folders(self, limit: int = 200) -> List[str]:
        rows = self._conn.execute("SELECT file_path FROM locations ORDER BY file_path ASC;").fetchall()
        folders: Set[str] = set()
        for r in rows:
            fp = str(r[0] or "")
            if fp:
                folders.add(os.path.dirname(fp))
        return sorted(folders)[: max(1, int(limit))]

    def get_chapter(self, chapter_id: int) -> Optional[Dict[str, Any]]:
        row = self._conn.execute("SELECT * FROM chapters WHERE id = ?;", (chapter_id,)).fetchone()
        return dict(row) if row else None

    def get_book_chapters(self, book_id: int) -> List[Dict[str, Any]]:
        rows = self._conn.execute(
            """
            SELECT id, book_id, chapter_order, chapter_title, source_href, extracted_text, word_count
            FROM chapters WHERE book_id = ? ORDER BY chapter_order ASC;
            """,
            (book_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    # ── Favoris ───────────────────────────────────────────────────────────────

    def add_favorite(self, book_id: int, chapter_id: Optional[int], passage: str) -> int:
        with self.transaction() as conn:
            cur = conn.execute(
                """
                INSERT INTO favorites (book_id, chapter_id, passage, created_at)
                VALUES (?, ?, ?, ?);
                """,
                (book_id, chapter_id, passage.strip(), utc_now_iso()),
            )
            return int(cur.lastrowid)

    def remove_favorite(self, favorite_id: int) -> None:
        with self.transaction() as conn:
            conn.execute("DELETE FROM favorites WHERE id = ?;", (favorite_id,))

    def list_favorites(self) -> List[Dict[str, Any]]:
        rows = self._conn.execute(
            """
            SELECT f.id, f.book_id, f.chapter_id, f.passage, f.created_at,
                   b.title AS book_title, b.authors AS book_authors,
                   c.chapter_title, c.chapter_order
            FROM favorites f
            JOIN books b ON b.id = f.book_id
            LEFT JOIN chapters c ON c.id = f.chapter_id
            ORDER BY f.created_at DESC, f.id DESC;
            """
        ).fetchall()
        return [dict(r) for r in rows]

    # ── Historique de lecture ─────────────────────────────────────────────────

    def record_reading_position(
        self,
        book_id: int,
        chapter_id: Optional[int],
        reading_position: float,
        is_finished: Optional[bool] = None,
    ) -> None:
        pos = max(0.0, min(1.0, float(reading_position)))
        with self.transaction() as conn:
            if is_finished is None:
                auto_fin = 1 if pos >= 0.99 else 0
                conn.execute(
                    """
                    INSERT INTO reading_history (book_id, chapter_id, reading_position, last_opened, is_finished)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(book_id) DO UPDATE SET
                        chapter_id = excluded.chapter_id,
                        reading_position = excluded.reading_position,
                        last_opened = excluded.last_opened,
                        is_finished = CASE WHEN excluded.reading_position >= 0.99 THEN 1 ELSE reading_history.is_finished END;
                    """,
                    (book_id, chapter_id, pos, utc_now_iso(), auto_fin),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO reading_history (book_id, chapter_id, reading_position, last_opened, is_finished)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(book_id) DO UPDATE SET
                        chapter_id = excluded.chapter_id,
                        reading_position = excluded.reading_position,
                        last_opened = excluded.last_opened,
                        is_finished = excluded.is_finished;
                    """,
                    (book_id, chapter_id, pos, utc_now_iso(), 1 if is_finished else 0),
                )

    def set_book_finished(self, book_id: int, is_finished: bool) -> None:
        with self.transaction() as conn:
            existing = conn.execute(
                "SELECT chapter_id, reading_position FROM reading_history WHERE book_id = ?;",
                (book_id,),
            ).fetchone()
            pos = 1.0 if is_finished else (
                min(0.95, float(existing["reading_position"])) if existing else 0.0
            )
            ch_id = existing["chapter_id"] if existing else None
            conn.execute(
                """
                INSERT INTO reading_history (book_id, chapter_id, reading_position, last_opened, is_finished)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(book_id) DO UPDATE SET
                    is_finished = excluded.is_finished,
                    reading_position = excluded.reading_position,
                    last_opened = excluded.last_opened;
                """,
                (book_id, ch_id, pos, utc_now_iso(), 1 if is_finished else 0),
            )

    def get_reading_position(self, book_id: int) -> Optional[Dict[str, Any]]:
        row = self._conn.execute(
            "SELECT * FROM reading_history WHERE book_id = ?;",
            (book_id,),
        ).fetchone()
        return dict(row) if row else None

    def list_reading_history(self, limit: int = 50) -> List[Dict[str, Any]]:
        rows = self._conn.execute(
            """
            SELECT h.id, h.book_id, h.chapter_id, h.reading_position, h.last_opened, h.is_finished,
                   b.title AS book_title, b.authors AS book_authors, b.chapter_count,
                   c.chapter_title, c.chapter_order
            FROM reading_history h
            JOIN books b ON b.id = h.book_id
            LEFT JOIN chapters c ON c.id = h.chapter_id
            ORDER BY h.last_opened DESC
            LIMIT ?;
            """,
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    # ── Historique des scans ──────────────────────────────────────────────────

    def start_scan_record(self, volume_path: str) -> int:
        with self.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO scan_history (volume_path, started_at, status) VALUES (?, ?, 'running');",
                (volume_path, utc_now_iso()),
            )
            return int(cur.lastrowid)

    def finish_scan_record(
        self,
        scan_id: int,
        discovered_count: int,
        indexed_count: int,
        error_count: int,
        status: str,
    ) -> None:
        with self.transaction() as conn:
            conn.execute(
                """
                UPDATE scan_history
                SET finished_at = ?, discovered_count = ?, indexed_count = ?, error_count = ?, status = ?
                WHERE id = ?;
                """,
                (utc_now_iso(), discovered_count, indexed_count, error_count, status, scan_id),
            )

    def list_scan_history(self, limit: int = 30) -> List[Dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM scan_history ORDER BY started_at DESC, id DESC LIMIT ?;",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    def record_scan_errors(self, scan_id: int, errors: List[ScanError]) -> None:
        if not errors:
            return
        now = utc_now_iso()
        with self.transaction() as conn:
            conn.executemany(
                """
                INSERT INTO scan_errors (scan_history_id, file_path, message, stage, created_at)
                VALUES (?, ?, ?, ?, ?);
                """,
                [(scan_id, e.file_path, e.message, e.stage, now) for e in errors],
            )

    def list_scan_errors(
        self,
        scan_history_id: Optional[int] = None,
        limit: int = 500,
    ) -> List[Dict[str, Any]]:
        if scan_history_id is not None:
            rows = self._conn.execute(
                """
                SELECT e.id, e.scan_history_id, e.file_path, e.message, e.stage, e.created_at,
                       s.volume_path
                FROM scan_errors e
                LEFT JOIN scan_history s ON s.id = e.scan_history_id
                WHERE e.scan_history_id = ?
                ORDER BY e.id ASC
                LIMIT ?;
                """,
                (int(scan_history_id), limit),
            ).fetchall()
        else:
            rows = self._conn.execute(
                """
                SELECT e.id, e.scan_history_id, e.file_path, e.message, e.stage, e.created_at,
                       s.volume_path
                FROM scan_errors e
                LEFT JOIN scan_history s ON s.id = e.scan_history_id
                ORDER BY e.id DESC
                LIMIT ?;
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    # ── Statistiques, maintenance et sauvegarde ───────────────────────────────

    def get_stats(self) -> Dict[str, Any]:
        books_count = self._conn.execute("SELECT COUNT(*) FROM books;").fetchone()[0]
        chapters_count = self._conn.execute("SELECT COUNT(*) FROM chapters;").fetchone()[0]
        total_words = self._conn.execute("SELECT COALESCE(SUM(word_count), 0) FROM books;").fetchone()[0]
        favorites_count = self._conn.execute("SELECT COUNT(*) FROM favorites;").fetchone()[0]
        duplicates_count = self._conn.execute(
            """
            SELECT COUNT(*) FROM (
                SELECT book_id FROM locations GROUP BY book_id HAVING COUNT(*) > 1
            );
            """
        ).fetchone()[0]
        missing_count = self._conn.execute(
            "SELECT COUNT(*) FROM locations WHERE status != 'available';"
        ).fetchone()[0]
        db_size = self.db_path.stat().st_size if self.db_path.exists() else 0
        return {
            "books_count": int(books_count),
            "chapters_count": int(chapters_count),
            "total_words": int(total_words),
            "favorites_count": int(favorites_count),
            "duplicates_count": int(duplicates_count),
            "missing_count": int(missing_count),
            "db_size_bytes": int(db_size),
            "db_path": str(self.db_path),
            "sqlite_version": sqlite3.sqlite_version,
        }

    # ── File persistante d'indexation par lots (scan_queue) ───────────────────

    def enqueue_scan_files(self, scan_id: int, items: List[Tuple[str, str, int, float]]) -> int:
        if not items:
            return 0
        now = utc_now_iso()
        with self.transaction() as conn:
            conn.executemany(
                """
                INSERT OR IGNORE INTO scan_queue (
                    scan_history_id, file_path, volume_id, file_size, file_mtime, status, attempts, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'pending', 0, ?);
                """,
                [(scan_id, p, vol, int(sz), float(mt), now) for (p, vol, sz, mt) in items],
            )
        return len(items)

    def reset_stale_queue_processing(self, scan_id: int) -> int:
        with self.transaction() as conn:
            cur = conn.execute(
                """
                UPDATE scan_queue
                SET status = 'pending', updated_at = ?
                WHERE scan_history_id = ? AND status = 'processing';
                """,
                (utc_now_iso(), scan_id),
            )
            return int(cur.rowcount)

    def claim_scan_queue_batch(self, scan_id: int, batch_size: int = 25) -> List[Dict[str, Any]]:
        size = max(1, min(500, int(batch_size)))
        with self.transaction() as conn:
            rows = conn.execute(
                """
                SELECT id, file_path, volume_id, file_size, file_mtime, attempts
                FROM scan_queue
                WHERE scan_history_id = ? AND status = 'pending'
                ORDER BY id ASC
                LIMIT ?;
                """,
                (scan_id, size),
            ).fetchall()
            if not rows:
                return []
            now = utc_now_iso()
            ids = [(now, int(r["id"])) for r in rows]
            conn.executemany(
                "UPDATE scan_queue SET status = 'processing', attempts = attempts + 1, updated_at = ? WHERE id = ?;",
                ids,
            )
            return [dict(r) for r in rows]

    def mark_scan_queue_batch_results(self, results: List[Tuple[int, str, str]]) -> None:
        if not results:
            return
        now = utc_now_iso()
        with self.transaction() as conn:
            conn.executemany(
                """
                UPDATE scan_queue
                SET status = ?, error_message = ?, updated_at = ?
                WHERE id = ?;
                """,
                [(st, msg[:500], now, int(qid)) for (qid, st, msg) in results],
            )

    def get_scan_queue_summary(self, scan_id: Optional[int] = None) -> Dict[str, int]:
        if scan_id is not None:
            rows = self._conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM scan_queue WHERE scan_history_id = ? GROUP BY status;",
                (int(scan_id),),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM scan_queue GROUP BY status;"
            ).fetchall()
        counts = {"pending": 0, "processing": 0, "done": 0, "error": 0, "total": 0}
        for r in rows:
            st = str(r["status"])
            cnt = int(r["cnt"])
            if st in counts:
                counts[st] = cnt
            counts["total"] += cnt
        return counts

    def list_resumable_scans(self, limit: int = 20) -> List[Dict[str, Any]]:
        rows = self._conn.execute(
            """
            SELECT s.id, s.volume_path, s.started_at, s.finished_at, s.status,
                   s.discovered_count, s.indexed_count, s.error_count,
                   SUM(CASE WHEN q.status IN ('pending', 'processing') THEN 1 ELSE 0 END) AS pending_count,
                   SUM(CASE WHEN q.status = 'done' THEN 1 ELSE 0 END) AS done_count,
                   SUM(CASE WHEN q.status = 'error' THEN 1 ELSE 0 END) AS queue_error_count
            FROM scan_history s
            JOIN scan_queue q ON q.scan_history_id = s.id
            GROUP BY s.id
            HAVING pending_count > 0
            ORDER BY s.started_at DESC, s.id DESC
            LIMIT ?;
            """,
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    def get_scan_queue_seen_paths(self, scan_id: int) -> Set[str]:
        rows = self._conn.execute(
            "SELECT file_path FROM scan_queue WHERE scan_history_id = ?;",
            (int(scan_id),),
        ).fetchall()
        return {os.path.normpath(os.path.abspath(str(r["file_path"]))) for r in rows}

    # ── Embeddings locaux (recherche sémantique optionnelle) ──────────────────

    def upsert_chapter_embeddings(
        self,
        entries: List[Tuple[int, int, str, int, bytes, str, str]],
    ) -> int:
        if not entries:
            return 0
        now = utc_now_iso()
        with self.transaction() as conn:
            conn.executemany(
                """
                INSERT INTO chapter_embeddings (
                    chapter_id, book_id, model_name, dimension, embedding, content_sha256, excerpt, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(chapter_id, model_name) DO UPDATE SET
                    book_id = excluded.book_id,
                    dimension = excluded.dimension,
                    embedding = excluded.embedding,
                    content_sha256 = excluded.content_sha256,
                    excerpt = excluded.excerpt,
                    updated_at = excluded.updated_at;
                """,
                [(cid, bid, model, dim, blob, sha, exc, now) for (cid, bid, model, dim, blob, sha, exc) in entries],
            )
        return len(entries)

    def get_chapters_pending_embeddings(
        self,
        model_name: str,
        limit: int = 32,
        book_id: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        params: List[Any] = [model_name]
        book_clause = ""
        if book_id is not None:
            book_clause = "AND c.book_id = ?"
            params.append(int(book_id))
        params.append(max(1, min(500, int(limit))))
        rows = self._conn.execute(
            f"""
            SELECT c.id AS chapter_id, c.book_id, c.chapter_title, c.extracted_text,
                   b.title AS book_title, b.authors AS book_authors,
                   e.content_sha256 AS existing_sha256
            FROM chapters c
            JOIN books b ON b.id = c.book_id
            LEFT JOIN chapter_embeddings e ON e.chapter_id = c.id AND e.model_name = ?
            WHERE (e.chapter_id IS NULL) {book_clause}
            ORDER BY c.id ASC
            LIMIT ?;
            """,
            params,
        ).fetchall()
        return [dict(r) for r in rows]

    def get_semantic_index_stats(self, model_name: str = "") -> Dict[str, Any]:
        total_chapters = int(self._conn.execute("SELECT COUNT(*) FROM chapters;").fetchone()[0])
        if model_name:
            indexed = int(
                self._conn.execute(
                    "SELECT COUNT(*) FROM chapter_embeddings WHERE model_name = ?;",
                    (model_name,),
                ).fetchone()[0]
            )
            models = [model_name] if indexed > 0 else []
        else:
            indexed = int(self._conn.execute("SELECT COUNT(*) FROM chapter_embeddings;").fetchone()[0])
            models = [
                str(r[0])
                for r in self._conn.execute("SELECT DISTINCT model_name FROM chapter_embeddings ORDER BY model_name;").fetchall()
            ]
        return {
            "total_chapters": total_chapters,
            "indexed_chapters": indexed,
            "pending_chapters": max(0, total_chapters - indexed) if model_name else max(0, total_chapters - indexed),
            "models": models,
        }

    def clear_chapter_embeddings(self, model_name: str = "") -> int:
        with self.transaction() as conn:
            if model_name:
                cur = conn.execute("DELETE FROM chapter_embeddings WHERE model_name = ?;", (model_name,))
            else:
                cur = conn.execute("DELETE FROM chapter_embeddings;")
            return int(cur.rowcount)

    def rebuild_fts_index(self) -> int:
        with self.transaction() as conn:
            conn.execute("DELETE FROM chapters_fts;")
            rows = conn.execute(
                """
                SELECT c.id, c.book_id, b.title, b.authors, b.description, c.chapter_title, c.extracted_text
                FROM chapters c
                JOIN books b ON b.id = c.book_id;
                """
            ).fetchall()
            conn.executemany(
                """
                INSERT INTO chapters_fts (
                    chapter_id, book_id, book_title, book_authors, book_description, chapter_title, extracted_text
                ) VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                rows,
            )
            return len(rows)

    def check_integrity(self) -> Tuple[bool, str]:
        with self._lock:
            row = self._conn.execute("PRAGMA integrity_check;").fetchone()
        result = str(row[0]) if row else "erreur inconnue"
        return result.lower() == "ok", result

    def backup_to(self, target_path: str | Path) -> Path:
        dest = Path(target_path).expanduser().resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp_dest = dest.with_name(f".{dest.name}.tmp-{os.getpid()}")
        with self._lock:
            try:
                self._conn.commit()
                # API de sauvegarde en ligne SQLite : cohérente même en mode WAL
                backup_conn = sqlite3.connect(str(tmp_dest), timeout=30.0)
                try:
                    self._conn.backup(backup_conn)
                    check = backup_conn.execute("PRAGMA integrity_check;").fetchone()
                    result = str(check[0]) if check else "erreur inconnue"
                    if result.lower() != "ok":
                        raise RuntimeError(f"Intégrité de la sauvegarde invalide : {result}")
                finally:
                    backup_conn.close()
                os.replace(tmp_dest, dest)
            except Exception:
                for suffix in ("", "-wal", "-shm"):
                    Path(f"{tmp_dest}{suffix}").unlink(missing_ok=True)
                raise
            finally:
                for suffix in ("-wal", "-shm"):
                    Path(f"{tmp_dest}{suffix}").unlink(missing_ok=True)
        return dest

    def restore_from(self, backup_path: str | Path) -> Path:
        """
        Restaure la base depuis une sauvegarde SQLite vérifiée sans risque de corruption :
        1) vérifie l'intégrité et les tables requises de la sauvegarde source ;
        2) crée une sauvegarde de sécurité de la base courante ;
        3) restaure via l'API SQLite en ligne (`backup`), compatible WAL ;
        4) réapplique les migrations éventuelles et revérifie l'intégrité finale.
        Retourne le chemin de la sauvegarde de sécurité créée avant restauration.
        """
        src = Path(backup_path).expanduser().resolve()
        if not src.exists() or not src.is_file():
            raise FileNotFoundError(f"Sauvegarde introuvable : {src}")
        if src == self.db_path.resolve():
            raise ValueError("Impossible de restaurer la base depuis elle-même.")

        with self._lock:
            src_conn = sqlite3.connect(f"file:{src}?mode=ro", uri=True, timeout=30.0)
            try:
                check = src_conn.execute("PRAGMA integrity_check;").fetchone()
                result = str(check[0]) if check else "erreur inconnue"
                if result.lower() != "ok":
                    raise RuntimeError(f"Sauvegarde source corrompue : {result}")
                tables = {
                    str(r[0])
                    for r in src_conn.execute("SELECT name FROM sqlite_master WHERE type = 'table';").fetchall()
                }
                missing = _REQUIRED_TABLES - tables
                if missing:
                    raise RuntimeError(f"Tables requises absentes dans la sauvegarde : {sorted(missing)}")

                ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
                safety_path = self.db_path.parent / "backups" / f"{self.db_path.stem}.pre-restore-{ts}.db"
                safety_backup = self.backup_to(safety_path)

                self._conn.commit()
                src_conn.backup(self._conn)
            finally:
                src_conn.close()

            self._configure_connection()
            self.initialize_schema()
            ok, msg = self.check_integrity()
            if not ok:
                raise RuntimeError(f"Intégrité invalide après restauration : {msg}")
            return safety_backup

    def copy_snapshot(self, target_path: str | Path) -> Path:
        return self.backup_to(target_path)
