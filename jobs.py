"""Kolejka pobierania w SQLite, wykonywana po kolei w jednym wątku."""
import sqlite3
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import config

DB = config.data_dir() / "jobs.db"
HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"}


@dataclass
class Job:
    id: str
    url: str
    status: str = "queued"  # queued -> running -> done | error
    error: str | None = None
    progress: float | None = None  # procenty; tylko w pamięci
    title: str | None = None
    album: str | None = None


def check(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or parts.hostname not in HOSTS:
        raise ValueError(f"to nie jest link do YouTube: {url}")


COLUMNS = "id, url, status, error, album"


class JobQueue:
    def __init__(self, download, db: Path = DB):
        self._download = download
        self._db = db
        self._pool = None
        self._live: dict[str, dict] = {}  # id -> progress, title

    def start(self) -> None:
        """Tworzy bazę i wznawia zadania przerwane przez restart."""
        self._db.parent.mkdir(parents=True, exist_ok=True)
        self._sql("CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, url TEXT NOT NULL,"
                  " status TEXT NOT NULL, error TEXT)")
        if "album" not in [column[1] for column in self._sql("PRAGMA table_info(jobs)")]:
            self._sql("ALTER TABLE jobs ADD COLUMN album TEXT")
        self._sql("UPDATE jobs SET status = 'queued' WHERE status = 'running'")
        self._pool = ThreadPoolExecutor(max_workers=1)
        for (job_id,) in self._sql("SELECT id FROM jobs WHERE status = 'queued' ORDER BY rowid"):
            self._pool.submit(self._run, job_id)

    def submit(self, url: str) -> Job:
        return self.submit_many([url])[0]

    def submit_many(self, urls: list[str], album: str | None = None) -> list[Job]:
        for url in urls:  # jeden zły link odrzuca całą paczkę
            check(url)
        jobs = [Job(id=uuid.uuid4().hex, url=url, album=album) for url in urls]
        for job in jobs:
            self._sql("INSERT INTO jobs (id, url, status, album) VALUES (?, ?, ?, ?)",
                      (job.id, job.url, job.status, job.album))
            self._pool.submit(self._run, job.id)
        return jobs

    def get(self, job_id: str) -> Job | None:
        rows = self._sql(f"SELECT {COLUMNS} FROM jobs WHERE id = ?", (job_id,))
        return self._job(rows[0]) if rows else None

    def recent(self, limit: int = 50) -> list[Job]:
        rows = self._sql(f"SELECT {COLUMNS} FROM jobs ORDER BY rowid DESC LIMIT ?", (limit,))
        return [self._job(row) for row in rows]

    def _job(self, row: tuple) -> Job:
        job_id, url, status, error, album = row
        return Job(job_id, url, status, error, album=album, **self._live.get(job_id, {}))

    def close(self, drain: bool = False) -> None:
        """drain=False: kończy bieżące zadanie, reszta poczeka na następny start."""
        self._pool.shutdown(wait=True, cancel_futures=not drain)

    def _sql(self, query: str, args: tuple = ()) -> list:
        with closing(sqlite3.connect(self._db)) as con, con:
            return con.execute(query, args).fetchall()

    def _set(self, job_id: str, status: str, error: str | None = None) -> None:
        self._sql("UPDATE jobs SET status = ?, error = ? WHERE id = ?", (status, error, job_id))

    def _run(self, job_id: str) -> None:
        self._set(job_id, "running")
        def progress(percent, title):
            self._live[job_id] = {"progress": percent, "title": title}

        try:
            job = self.get(job_id)
            extra = {"album": job.album} if job.album else {}
            code = self._download([job.url], progress=progress, **extra)
        except Exception as exc:  # błąd trafia do statusu zadania
            self._set(job_id, "error", str(exc))
        else:
            if code:
                self._set(job_id, "error", f"yt-dlp zakończył się kodem {code}")
            else:
                self._set(job_id, "done")
