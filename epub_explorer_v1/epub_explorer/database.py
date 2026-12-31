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

SCHEMA_VERSION = 2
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

    def initialize_schema(self) -> None:
        with self._lock:
            current = self._get_current_schema_version()
            if 0 < current < SCHEMA_VERSION and self.db_path.exists() and self.db_path.stat().st_size > 0:
                self._backup_before_migration(current, SCHEMA_VERSION)

            with self.transaction() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS schema_migrations (
                        version INTEGER PRIMARY KEY,
                        applied_at TEXT NOT NULL
                    );
                    """
                )
                current = conn.execute("SELECT MAX(version) FROM schema_migrations;").fetchone()[0] or 0
                if current < 1:
                    self._apply_v1_schema(conn)
                    conn.execute(
                        "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?);",
                        (1, utc_now_iso()),
                    )
                if current < 2:
                    self._apply_v2_schema(conn)
                    conn.execute(
                        "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?);",
                        (2, utc_now_iso()),
                    )

    def _apply_v2_schema(self, conn: sqlite3.Connection) -> None:
        conn.executescript(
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
            CREATE INDEX IF NOT EXISTS idx_scan_errors_scan_id ON scan_errors(scan_history_id);
            """
        )

    def _apply_v1_schema(self, conn: sqlite3.Connection) -> None:
        conn.executescript(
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

            CREATE TABLE IF NOT EXISTS favorites (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                book_id INTEGER NOT NULL,
                chapter_id INTEGER,
                passage TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE,
                FOREIGN KEY (chapter_id) REFERENCES chapters(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS reading_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                book_id INTEGER NOT NULL UNIQUE,
                chapter_id INTEGER,
                reading_position REAL NOT NULL DEFAULT 0.0,
                last_opened TEXT NOT NULL,
                FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE,
                FOREIGN KEY (chapter_id) REFERENCES chapters(id) ON DELETE SET NULL
            );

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

            CREATE INDEX IF NOT EXISTS idx_books_title ON books(title);
            CREATE INDEX IF NOT EXISTS idx_books_authors ON books(authors);
            CREATE INDEX IF NOT EXISTS idx_books_language ON books(language);
            CREATE INDEX IF NOT EXISTS idx_books_status ON books(status);
            CREATE INDEX IF NOT EXISTS idx_locations_book_id ON locations(book_id);
            CREATE INDEX IF NOT EXISTS idx_locations_volume_id ON locations(volume_id);
            CREATE INDEX IF NOT EXISTS idx_locations_status ON locations(status);
            CREATE INDEX IF NOT EXISTS idx_chapters_book_id ON chapters(book_id);
            CREATE INDEX IF NOT EXISTS idx_favorites_book_id ON favorites(book_id);
            CREATE INDEX IF NOT EXISTS idx_reading_history_last_opened ON reading_history(last_opened DESC);

            CREATE VIRTUAL TABLE IF NOT EXISTS chapters_fts USING fts5(
                chapter_id UNINDEXED,
                book_id UNINDEXED,
                book_title,
                book_authors,
                chapter_title,
                extracted_text,
                tokenize = 'unicode61 remove_diacritics 2'
            );
            """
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
                        publication_date = ?, isbn = ?, file_size = ?,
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
                        file_size,
                        extracted.word_count,
                        extracted.chapter_count,
                        now,
                        book_id,
                    ),
                )
                self._replace_chapters(conn, book_id, meta.title, meta.authors, extracted.chapters)
            else:
                cur = conn.execute(
                    """
                    INSERT INTO books (
                        title, authors, publisher, language, publication_date, isbn,
                        file_size, sha256, word_count, chapter_count, last_indexed, status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'indexed');
                    """,
                    (
                        meta.title,
                        meta.authors,
                        meta.publisher,
                        meta.language,
                        meta.publication_date,
                        meta.isbn,
                        file_size,
                        sha256,
                        extracted.word_count,
                        extracted.chapter_count,
                        now,
                    ),
                )
                book_id = int(cur.lastrowid)
                self._replace_chapters(conn, book_id, meta.title, meta.authors, extracted.chapters)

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
                INSERT INTO chapters_fts (chapter_id, book_id, book_title, book_authors, chapter_title, extracted_text)
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (chapter_id, book_id, book_title, book_authors, ch.chapter_title, ch.extracted_text),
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

    def remove_book(self, book_id: int) -> None:
        with self.transaction() as conn:
            conn.execute("DELETE FROM chapters_fts WHERE book_id = ?;", (book_id,))
            conn.execute("DELETE FROM books WHERE id = ?;", (book_id,))

    def list_books(
        self,
        title_filter: str = "",
        author_filter: str = "",
        language_filter: str = "",
        folder_filter: str = "",
        sort_by: str = "title",
        sort_dir: str = "asc",
    ) -> List[Dict[str, Any]]:
        allowed_sorts = {
            "title": "b.title COLLATE NOCASE",
            "authors": "b.authors COLLATE NOCASE",
            "word_count": "b.word_count",
            "chapter_count": "b.chapter_count",
            "last_indexed": "b.last_indexed",
            "publication_date": "b.publication_date",
        }
        order_col = allowed_sorts.get(sort_by, "b.title COLLATE NOCASE")
        direction = "DESC" if sort_dir.lower() == "desc" else "ASC"

        clauses: List[str] = []
        params: List[Any] = []
        if title_filter.strip():
            clauses.append("b.title LIKE ?")
            params.append(f"%{title_filter.strip()}%")
        if author_filter.strip():
            clauses.append("b.authors LIKE ?")
            params.append(f"%{author_filter.strip()}%")
        if language_filter.strip():
            clauses.append("LOWER(b.language) = LOWER(?)")
            params.append(language_filter.strip())
        if folder_filter.strip():
            clauses.append(
                "EXISTS (SELECT 1 FROM locations lf WHERE lf.book_id = b.id AND lf.file_path LIKE ?)"
            )
            params.append(f"%{folder_filter.strip()}%")

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT b.*,
                   (SELECT file_path FROM locations l WHERE l.book_id = b.id
                    ORDER BY l.status = 'available' DESC, l.last_seen DESC LIMIT 1) AS primary_path,
                   (SELECT status FROM locations l WHERE l.book_id = b.id
                    ORDER BY l.status = 'available' DESC, l.last_seen DESC LIMIT 1) AS location_status,
                   (SELECT COUNT(*) FROM locations l WHERE l.book_id = b.id) AS location_count
            FROM books b
            {where_sql}
            ORDER BY {order_col} {direction}, b.id ASC;
        """
        return [dict(r) for r in self._conn.execute(sql, params).fetchall()]

    def list_languages(self) -> List[str]:
        rows = self._conn.execute(
            "SELECT DISTINCT language FROM books WHERE language != '' ORDER BY language ASC;"
        ).fetchall()
        return [str(r[0]) for r in rows]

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
    ) -> None:
        pos = max(0.0, min(1.0, float(reading_position)))
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO reading_history (book_id, chapter_id, reading_position, last_opened)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(book_id) DO UPDATE SET
                    chapter_id = excluded.chapter_id,
                    reading_position = excluded.reading_position,
                    last_opened = excluded.last_opened;
                """,
                (book_id, chapter_id, pos, utc_now_iso()),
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
            SELECT h.id, h.book_id, h.chapter_id, h.reading_position, h.last_opened,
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

    def rebuild_fts_index(self) -> int:
        with self.transaction() as conn:
            conn.execute("DELETE FROM chapters_fts;")
            rows = conn.execute(
                """
                SELECT c.id, c.book_id, b.title, b.authors, c.chapter_title, c.extracted_text
                FROM chapters c
                JOIN books b ON b.id = c.book_id;
                """
            ).fetchall()
            for r in rows:
                conn.execute(
                    """
                    INSERT INTO chapters_fts (chapter_id, book_id, book_title, book_authors, chapter_title, extracted_text)
                    VALUES (?, ?, ?, ?, ?, ?);
                    """,
                    (r[0], r[1], r[2], r[3], r[4], r[5]),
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
