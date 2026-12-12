"""Transactional local raw-page archive. No cloud or device deletion."""

from datetime import datetime, timezone
import hashlib
from pathlib import Path
import sqlite3


class NoteStore:
    def __init__(self, path: str | Path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS blobs (
                sha256 TEXT PRIMARY KEY, raw BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS pages (
                device TEXT NOT NULL, page_index INTEGER NOT NULL,
                sha256 TEXT NOT NULL REFERENCES blobs(sha256),
                first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
                page_type INTEGER,
                PRIMARY KEY (device, page_index, sha256));
        """)

    def save(self, device: str, index: int, raw: bytes, page_type: int | None = None) -> str:
        digest = hashlib.sha256(raw).hexdigest()
        now = datetime.now(timezone.utc).isoformat()
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO blobs VALUES (?, ?)", (digest, raw))
            self.db.execute("""INSERT INTO pages VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(device, page_index, sha256) DO UPDATE
                SET last_seen=excluded.last_seen, page_type=excluded.page_type""",
                (device, index, digest, now, now, page_type))
        return digest

    def load(self, digest: str) -> bytes:
        row = self.db.execute("SELECT raw FROM blobs WHERE sha256=?", (digest,)).fetchone()
        if row is None:
            raise KeyError(digest)
        raw = bytes(row[0])
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("Stored page checksum mismatch")
        return raw

    def list_pages(self) -> list[dict]:
        self.db.row_factory = sqlite3.Row
        return [dict(row) for row in self.db.execute(
            "SELECT * FROM pages ORDER BY first_seen, device, page_index")]

    def close(self):
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
