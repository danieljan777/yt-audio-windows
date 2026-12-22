"""Odsłuch bez pobierania: adres ścieżki audio z YouTube i przekazywanie jej po kawałku."""
import re
import time
import urllib.request

from yt_dlp import YoutubeDL

import config
import downloader

CHUNK = 2 * 1024 * 1024  # małe zakresy YouTube oddaje od razu, cały plik dławi
TTL = 3600
# zwykłe HTTP (bez HLS), bo tylko ono pozwala prosić o zakresy bajtów
FORMAT = "/".join(f"bestaudio{codec}[protocol^=http][format_id!*=drc]" for codec in ("[acodec=opus]", ""))
MIME = {"webm": "audio/webm", "m4a": "audio/mp4", "mp4": "audio/mp4"}


def resolve(video_id: str) -> tuple[str, dict, str]:
    options = downloader.build_options(config.library(), downloader.ARCHIVE)
    keep = ("cookiesfrombrowser", "js_runtimes", "color")
    with YoutubeDL({k: options[k] for k in keep if k in options}
                   | {"format": FORMAT, "quiet": True, "noplaylist": True}) as ydl:
        info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False)
    return info["url"], info.get("http_headers") or {}, MIME.get(info.get("ext"), "audio/webm")


def fetch(url: str, headers: dict, start: int, end: int) -> tuple[bytes, int]:
    """Zakres bajtów i rozmiar całego pliku."""
    request = urllib.request.Request(url, headers=headers | {"Range": f"bytes={start}-{end}"})
    with urllib.request.urlopen(request, timeout=30) as response:
        total = response.headers.get("Content-Range", "").rpartition("/")[2]
        if response.status != 206 or not total.isdigit():
            raise OSError("serwer nie oddał zakresu")
        return response.read(), int(total)


def wanted(header: str | None) -> tuple[int, int]:
    match = re.fullmatch(r"bytes=(\d+)-(\d*)", header or "")
    start = int(match[1]) if match else 0
    end = int(match[2]) if match and match[2] else start + CHUNK - 1
    return start, max(start, min(end, start + CHUNK - 1))


class Streamer:
    def __init__(self, resolve=resolve, fetch=fetch):
        self._resolve, self._fetch = resolve, fetch
        self._found = {}  # id filmu -> (kiedy, wynik resolve)

    def _address(self, video_id: str):
        cached = self._found.get(video_id)
        if not cached or time.monotonic() - cached[0] > TTL:
            cached = self._found[video_id] = (time.monotonic(), self._resolve(video_id))
        return cached[1]

    def prepare(self, video_id: str) -> None:
        """Szuka adresu zawczasu, żeby następny utwór ruszył od razu."""
        self._address(video_id)

    def chunk(self, video_id: str, header: str | None) -> tuple[bytes, int, int, str]:
        """(dane, początek, rozmiar całości, typ). Wygasły adres szukany drugi raz."""
        start, end = wanted(header)
        for last in (False, True):
            url, headers, mime = self._address(video_id)
            try:
                data, total = self._fetch(url, headers, start, end)
                if start >= total:
                    return b"", start, total, mime
                return data, start, total, mime
            except OSError as exc:
                self._found.pop(video_id, None)
                status = getattr(exc, "code", None)
                if status == 416:  # początek za końcem pliku
                    return b"", start, 0, mime
                if last:
                    raise
