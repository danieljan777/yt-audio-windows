"""Pobieranie najlepszej ścieżki audio z YouTube bez ponownego kodowania."""
import random
import re
import sys
from pathlib import Path

from yt_dlp import YoutubeDL
from yt_dlp.cookies import extract_cookies_from_browser
from yt_dlp.postprocessor import PostProcessor

import config

ARCHIVE = config.data_dir() / "archive.txt"

FORMAT = (
    "bestaudio[acodec=opus][format_id!*=drc]"
    "/bestaudio[ext=m4a][format_id!*=drc]"
    "/bestaudio[format_id!*=drc]"
    "/bestaudio"
)
# jeden wspólny folder; file_name ("Wykonawca - Tytuł (remix)") składa FillTags
TEMPLATE = "%(file_name,title)s.%(ext)s"
NAME_CHARS = 150  # Windows nie lubi ścieżek ponad 260 znaków
RADIO_SECONDS = 720  # radio pomija dłuższe nagrania (sety DJ, koncerty)

# dopiski typu "(Official Video)" czy "[4K]"; "(Extended Mix)" i podobne zostają
NOISE = re.compile(r"\s*[(\[][^()\[\]]*\b(official|video|audio|lyrics?|visuali[sz]er|hd|4k)\b[^()\[\]]*[)\]]",
                   re.IGNORECASE)


def file_name(info: dict) -> str:
    """"Wykonawca - Tytuł"; dopisek o remiksie zostaje częścią tytułu."""
    title = NOISE.sub("", info.get("title") or "").strip()
    artist = info.get("artist") or ", ".join(info.get("artists") or [])
    artist = artist or re.sub(r"\s+- Topic$", "", info.get("uploader") or "")
    first = re.split(r"\s+[-–—]\s+", title, maxsplit=1)
    # tytuł filmu często sam zaczyna się od wykonawcy
    named = len(first) == 2 and artist and (first[0].casefold() in artist.casefold()
                                            or artist.casefold() in first[0].casefold())
    name = title if named or not artist else f"{artist} - {title}"
    return name[:NAME_CHARS].strip() or info.get("id") or "utwor"


class FillTags(PostProcessor):
    """Uzupełnia artist i title z nazwy filmu "Artysta - Utwór" oraz brakujący album."""

    def __init__(self, album=None):
        super().__init__()
        self._album = album  # nazwa playlisty wybranej na stronie

    def run(self, info):
        split = False
        if not info.get("artist") and not info.get("artists"):
            parts = re.split(r"\s+[-–—]\s+", NOISE.sub("", info.get("title") or "").strip(), maxsplit=1)
            if len(parts) == 2 and all(parts):
                info["artist"], info["title"] = parts
                split = True
        # bez tagu album odtwarzacze pokazują "Unknown Album"
        info["album"] = info.get("album") or self._album or info.get("playlist_title") or "Singles"
        # po rozdzieleniu "A - B" tytuł to już sam utwór, więc wykonawcę dokładamy wprost
        info["file_name"] = (f'{info["artist"]} - {info["title"]}'[:NAME_CHARS].strip()
                             if split else file_name(info))
        info.pop("description", None)  # inaczej cały opis z YouTube ląduje w tagach
        return [], info


def build_options(library: Path, archive: Path, progress=None) -> dict:
    def hook(d):
        total = d.get("total_bytes") or d.get("total_bytes_estimate")
        percent = 100.0 if d["status"] == "finished" else None
        if d["status"] == "downloading" and total:
            percent = 100.0 * d.get("downloaded_bytes", 0) / total
        progress(percent, d.get("info_dict", {}).get("title"))

    # np. YT_AUDIO_BROWSER=chrome: pobieraj jako zalogowany użytkownik tej przeglądarki
    browser = config.browser()

    return {
        **({"cookiesfrombrowser": (browser,)} if browser else {}),
        "color": "never",  # błędy trafiają na stronę, bez kodów ANSI
        "progress_hooks": [hook] if progress else [],
        "format": FORMAT,
        "outtmpl": str(library / TEMPLATE),
        "download_archive": str(archive),
        "noplaylist": True,  # link do filmu z &list=... pobiera tylko ten film
        **config.tool_options(),
        "writethumbnail": True,
        # okładka: środkowy kwadrat z miniatury 16:9
        "postprocessor_args": {"thumbnailsconvertor+ffmpeg_o": ["-vf", "crop='min(iw,ih)':'min(iw,ih)'"]},
        "postprocessors": [
            {"key": "FFmpegExtractAudio", "preferredcodec": "best"},  # remux
            {"key": "FFmpegMetadata"},
            {"key": "FFmpegThumbnailsConvertor", "format": "png"},
            {"key": "EmbedThumbnail"},
        ],
    }


def make_ydl(library: Path, archive: Path, progress=None, album=None) -> YoutubeDL:
    options = build_options(library, archive, progress)
    if album:  # utwór z playlisty: seria pobrań, więc z przerwami (błąd 429)
        options |= {"sleep_interval": 5, "max_sleep_interval": 10}
    ydl = YoutubeDL(options)
    ydl.add_post_processor(FillTags(album), when="pre_process")  # przed nazwą pliku i tagami
    return ydl


def download(urls: list[str], library: Path | None = None, archive: Path = ARCHIVE,
             progress=None, album=None) -> int:
    archive.parent.mkdir(parents=True, exist_ok=True)
    with make_ydl(library or config.library(), archive, progress, album) as ydl:
        return ydl.download(urls)


def thumbnail(video_id) -> str | None:
    if re.fullmatch(r"[\w-]{11}", video_id or ""):
        return f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg"
    return None


def playlist_entry(e: dict) -> dict:
    thumb = thumbnail(e.get("id"))
    return {"url": e["url"], "title": e.get("title") or e["url"], "thumb": thumb,
            "id": e["id"] if thumb else None}


def playlist_summary(info: dict) -> dict:
    if info.get("_type") != "playlist":
        raise ValueError("to nie jest link do playlisty")
    return {"title": info.get("title") or "Playlista",
            "entries": [playlist_entry(e)
                        for e in info.get("entries") or []
                        if e.get("title") not in ("[Private video]", "[Deleted video]")]}


def flat_info(url: str, limit: int = 1000) -> dict:
    """Same tytuły i linki, bez pobierania."""
    options = build_options(config.library(), ARCHIVE)
    keep = ("cookiesfrombrowser", "js_runtimes", "color")
    with YoutubeDL({k: options[k] for k in keep if k in options}
                   | {"extract_flat": "in_playlist", "playlistend": limit, "quiet": True}) as ydl:
        return ydl.extract_info(url, download=False)


def list_playlist(url: str) -> dict:
    return playlist_summary(flat_info(url))


def own_playlists(info: dict) -> list[dict]:
    # "RD..." to automatyczne miksy YouTube o zmiennej zawartości
    return [{"title": e.get("title") or e["url"], "url": e["url"]}
            for e in info.get("entries") or [] if not str(e.get("id")).startswith("RD")]


def list_my_playlists() -> list[dict]:
    if not config.browser():
        raise ValueError("lista playlist wymaga cookies: ustaw YT_AUDIO_BROWSER")
    return own_playlists(flat_info("https://www.youtube.com/feed/playlists"))


def login_status(load=extract_cookies_from_browser) -> dict:
    """Czy w przeglądarce jest zalogowane konto YouTube. Tylko lokalnie, bez łączenia z siecią."""
    browser = config.browser()
    if not browser:
        return {"browser": None, "status": "off"}
    try:
        names = {c.name for c in load(browser) if c.domain.endswith("youtube.com")}
    except FileNotFoundError:
        return {"browser": browser, "status": "no_browser"}
    logged_in = "LOGIN_INFO" in names and names & {"SAPISID", "__Secure-3PAPISID"}
    return {"browser": browser, "status": "ok" if logged_in else "logged_out"}


def radio_entries(info: dict) -> list[dict]:
    """Utwory do radia: bez niedostępnych i bez bardzo długich nagrań."""
    return [playlist_entry(e) for e in info.get("entries") or []
            if thumbnail(e.get("id")) and e.get("title") not in ("[Private video]", "[Deleted video]")
            and (e.get("duration") or 0) <= RADIO_SECONDS]


def radio(source: str | None, seed: str | None, own: list[str], fetch=flat_info) -> dict:
    """Lista podobnych utworów: od utworu seed albo z profilu (source: mix, liked, library)."""
    logged_in = bool(config.browser())

    def liked() -> list[str]:
        entries = radio_entries(fetch("https://www.youtube.com/playlist?list=LL", limit=200))
        if not entries:
            raise ValueError("nie masz jeszcze polubionych utworów")
        return [e["id"] for e in entries]

    def similar(video_id: str, mix: str) -> list[dict]:
        return radio_entries(fetch(f"https://www.youtube.com/watch?v={video_id}&list={mix}", limit=50))

    if source in ("mix", "liked") and not logged_in:
        raise ValueError("to radio wymaga zalogowania na YouTube w Firefoxie")
    if source is None:
        if not thumbnail(seed):
            raise ValueError("to nie jest film z YouTube")
        return {"title": "Radio od utworu", "entries": similar(seed, f"RD{seed}")}
    def from_any(starts: list[str], title: str, mix=None) -> dict:
        """Film na start bywa już niedostępny: próbuje kolejnych, najwyżej pięciu."""
        picked = random.sample(starts, min(len(starts), 5))
        for start in picked:
            try:
                return {"title": title, "entries": similar(start, mix or f"RD{start}")}
            except Exception:
                if start == picked[-1]:
                    raise

    if source == "mix":  # RDMM to miks całego konta, film tylko otwiera listę
        return from_any(own or liked(), "Mój miks", "RDMM")
    if source == "liked":
        return from_any(liked(), "Radio z polubionych")
    if source == "library":
        if not own:
            raise ValueError("płytoteka jest pusta: najpierw coś pobierz")
        return from_any(own, "Radio z płytoteki")
    raise ValueError("nie ma takiego radia")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("użycie: python downloader.py URL [URL ...]")
    sys.exit(download(sys.argv[1:]))
