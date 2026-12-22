"""Strona, API zadań i strumień postępu (SSE). Poza tym komputerem tylko z hasłem."""
import asyncio
import os
import re
import secrets
import time
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel
from yt_dlp.version import __version__ as yt_dlp_version

import config
import downloader
import updater
from jobs import DB, JobQueue, check as check_url
from library import Library
from stream import Streamer

STATIC = Path(__file__).resolve().parent / "static"
PAGE = STATIC / "index.html"
# jawne trasy zamiast StaticFiles, żeby pliki strony też wymagały logowania;
# typ podany wprost, bo Windows bierze go z rejestru i bywa błędny
ASSETS = {"app.css": ("app.css", "text/css"), "app.js": ("app.js", "text/javascript"),
          "player.js": ("player.js", "text/javascript"), "radio.js": ("radio.js", "text/javascript"),
          "font.ttf": ("fonts/BricolageGrotesque.ttf", "font/ttf")}
PASSWORD_FILE = DB.parent / "password"  # poza gitem; brak pliku = bez logowania


def password_check(password_file: Path):
    password = password_file.read_text().strip() if password_file.exists() else ""

    def check(request: Request,
              credentials: HTTPBasicCredentials | None = Depends(HTTPBasic(auto_error=False))):
        if not password:
            # bez hasła tylko ten komputer, także gdy serwer nasłuchuje w sieci
            if request.client.host not in ("127.0.0.1", "::1"):
                raise HTTPException(403, "ustaw hasło, żeby łączyć się z sieci")
            return
        if not credentials or not secrets.compare_digest(credentials.password.encode(), password.encode()):
            raise HTTPException(401, "wymagane hasło", headers={"WWW-Authenticate": "Basic"})

    return check


class NewJob(BaseModel):
    url: str | None = None
    urls: list[str] = []
    album: str | None = None


class Settings(BaseModel):
    library: str


def create_app(download=downloader.download, db: Path = DB, stream_seconds: float = 10,
               password_file: Path = PASSWORD_FILE,
               list_playlist=downloader.list_playlist,
               list_mine=downloader.list_my_playlists,
               settings: Path = config.SETTINGS,
               login_status=downloader.login_status,
               request_update=updater.request_update,
               streamer: Streamer | None = None,
               radio=downloader.radio) -> FastAPI:
    queue = JobQueue(download, db)
    streamer = streamer or Streamer()
    shelf = Library(config.library(settings))

    def library() -> Library:
        nonlocal shelf
        root = config.library(settings)  # folder można zmienić w ustawieniach
        if shelf.root != root:
            shelf = Library(root)
        return shelf

    @asynccontextmanager
    async def lifespan(app):
        queue.start()
        yield
        queue.close()

    app = FastAPI(title="yt-audio", lifespan=lifespan,
                  dependencies=[Depends(password_check(password_file))],
                  docs_url=None, redoc_url=None, openapi_url=None)
    app.state.queue = queue
    app.state.show = None  # ustawia okno aplikacji (tray.py)
    app.state.account = None  # pilnowanie Firefoxa i logowania, włącza tray.py
    # chroni przed DNS rebinding: obca strona nie dostanie się do API przez swoją domenę
    hosts = ["127.0.0.1", "localhost"]
    if lan_host := os.environ.get("YT_AUDIO_LAN_HOST"):  # adres tego komputera w sieci domowej
        hosts.append(lan_host)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    @app.post("/jobs", status_code=202)
    def add_job(new: NewJob):
        urls = ([new.url] if new.url else []) + new.urls
        if not urls:
            raise HTTPException(422, "podaj url albo urls")
        try:
            jobs = queue.submit_many(urls, album=new.album)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        ids = [job.id for job in jobs]
        return {"job_id": ids[0], "job_ids": ids}

    @app.post("/show", status_code=204)
    def show_window():
        if app.state.show is None:
            raise HTTPException(404, "aplikacja nie ma własnego okna")
        app.state.show()

    @app.get("/account")
    def account():
        return {"state": app.state.account.state if app.state.account else "off"}

    @app.post("/account", status_code=202)
    def connect_account():
        if app.state.account is None:
            raise HTTPException(404, "ta kopia nie pilnuje logowania")
        app.state.account.start()

    @app.get("/")
    def index():
        return FileResponse(PAGE)

    for name, (file, kind) in ASSETS.items():
        app.get(f"/{name}")(lambda file=file, kind=kind: FileResponse(STATIC / file, media_type=kind))

    @app.get("/library")
    def albums():
        return library().albums()

    @app.get("/cover/{album_id}")
    def cover(album_id: str):
        picture = library().cover(album_id)
        if picture is None:
            raise HTTPException(404, "brak okładki")
        return Response(picture[0], media_type=picture[1],
                        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=3600"})

    @app.get("/track/{track_id}")
    def track(track_id: str):
        found = library().track(track_id)
        if found is None:
            raise HTTPException(404, "nie ma takiego utworu")
        return FileResponse(found[0], media_type=found[1])  # obsługuje Range, czyli przewijanie

    @app.get("/stream/{video_id}")
    def stream(video_id: str, request: Request):
        if not re.fullmatch(r"[\w-]{11}", video_id):
            raise HTTPException(404, "to nie jest film z YouTube")
        try:
            data, start, total, mime = streamer.chunk(video_id, request.headers.get("range"))
        except Exception as exc:  # np. błąd YouTube
            raise HTTPException(502, str(exc))
        if not data:
            raise HTTPException(416, "poza końcem pliku")
        return Response(data, status_code=206, media_type=mime, headers={
            "Content-Range": f"bytes {start}-{start + len(data) - 1}/{total}",
            "Accept-Ranges": "bytes", "Cache-Control": "no-store"})

    @app.get("/radio")
    def similar(source: str | None = None, seed: str | None = None):
        own = [t["video"] for a in library().albums() for t in a["tracks"] if t["video"]]
        try:
            return radio(source, seed, own)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        except Exception as exc:  # np. błąd YouTube
            raise HTTPException(502, str(exc))

    @app.post("/prepare/{video_id}", status_code=204)
    def prepare(video_id: str):
        if not re.fullmatch(r"[\w-]{11}", video_id):
            raise HTTPException(404, "to nie jest film z YouTube")
        try:
            streamer.prepare(video_id)
        except Exception as exc:
            raise HTTPException(502, str(exc))

    @app.get("/playlist")
    def playlist(url: str):
        try:
            check_url(url)
            return list_playlist(url)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        except Exception as exc:  # np. błąd YouTube: pokaż go na stronie
            raise HTTPException(502, str(exc))

    @app.get("/playlists")
    def playlists():
        try:
            return list_mine()
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        except Exception as exc:
            raise HTTPException(502, str(exc))

    @app.get("/settings")
    def get_settings():
        return {"library": str(config.library(settings))}

    @app.put("/settings")
    def put_settings(new: Settings):
        try:
            config.set_library(new.library, settings)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        return get_settings()

    @app.get("/login")
    def login():
        try:
            return login_status()
        except Exception as exc:
            raise HTTPException(502, str(exc))

    @app.get("/version")
    def version():
        return {"app": config.VERSION, "date": config.RELEASED, "yt_dlp": yt_dlp_version}

    @app.post("/update", status_code=204)
    def update():
        request_update()  # sama aktualizacja dopiero przy starcie, zanim yt-dlp się załaduje

    @app.get("/events", response_class=EventSourceResponse)
    async def events():
        # strumień sam się kończy, żeby otwarta karta nie blokowała Ctrl+C;
        # przeglądarka (EventSource) łączy się ponownie
        deadline, last = time.monotonic() + stream_seconds, None
        while True:
            jobs = [asdict(job) for job in queue.recent()]
            if jobs != last:
                last = jobs
                yield ServerSentEvent(data=jobs, retry=1000)
            if time.monotonic() >= deadline:
                return
            await asyncio.sleep(0.5)

    @app.get("/jobs/{job_id}")
    def get_job(job_id: str):
        job = queue.get(job_id)
        if job is None:
            raise HTTPException(404, "nie ma takiego zadania")
        return asdict(job)

    return app


app = create_app()
