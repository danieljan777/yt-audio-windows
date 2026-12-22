"""Czyta kolekcję z folderu muzyki: albumy, utwory i okładki. Niczego nie zmienia."""
import base64
import hashlib
import re
from pathlib import Path

import mutagen
from mutagen.flac import Picture
from mutagen.mp4 import MP4Cover

TYPES = {".opus": "audio/ogg", ".ogg": "audio/ogg", ".m4a": "audio/mp4", ".mp3": "audio/mpeg"}
IMAGES = {"image/png", "image/jpeg", "image/webp"}  # nic, co przeglądarka mogłaby wykonać


def _get(tags, name):
    try:
        return tags.get(name)
    except ValueError:  # klucz niedozwolony w tym formacie tagów
        return None


def _id(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()[:16]


def _tag(tags, *names) -> str | None:
    for name in names:
        value = _get(tags, name)
        if value:
            return str(value[0])
    return None


def _picture(audio) -> tuple[bytes, str] | None:
    tags = audio.tags or {}
    if blocks := _get(tags, "metadata_block_picture"):  # opus, ogg
        picture = Picture(base64.b64decode(blocks[0]))
        return picture.data, picture.mime
    if covers := _get(tags, "covr"):  # m4a
        png = covers[0].imageformat == MP4Cover.FORMAT_PNG
        return bytes(covers[0]), "image/png" if png else "image/jpeg"
    for key in getattr(tags, "keys", lambda: [])():  # mp3
        if key.startswith("APIC"):
            return tags[key].data, tags[key].mime
    return None


def _read(path: Path) -> dict:
    info = {"title": path.stem, "artist": None, "album": None, "cover": False, "video": None}
    try:
        audio = mutagen.File(path)
        tags = (audio.tags if audio is not None else None) or {}
        info["title"] = _tag(tags, "title", "\xa9nam", "TIT2") or path.stem
        info["artist"] = _tag(tags, "artist", "\xa9ART", "TPE1")
        info["album"] = _tag(tags, "album", "\xa9alb", "TALB")
        # yt-dlp zapisuje adres filmu; po nim playlista pozna, że utwór jest już na dysku
        source = _tag(tags, "purl", "comment", "\xa9cmt", "TXXX:purl") or ""
        if match := re.search(r"youtube\.com/watch\?v=([\w-]{11})", source):
            info["video"] = match[1]
        picture = _picture(audio) if audio is not None else None
        info["cover"] = bool(picture and picture[1] in IMAGES)
    except Exception:  # uszkodzony albo niedokończony plik: zostaje nazwa
        pass
    return info


class Library:
    def __init__(self, root: Path):
        self.root = Path(root)
        self._read_files = {}  # ścieżka -> (czas zmiany, rozmiar, tagi)
        self._covers = {}      # id albumu -> plik z okładką
        self._tracks = {}      # id utworu -> plik

    def _files(self):
        for path in self.root.rglob("*"):
            if path.suffix.lower() in TYPES and ".temp." not in path.name and path.is_file():
                yield path

    def albums(self) -> list[dict]:
        found, seen, covers, tracks = {}, {}, {}, {}
        for path in sorted(self._files()):
            try:
                stat = path.stat()
            except OSError:  # zniknął w trakcie czytania
                continue
            cached = self._read_files.get(path)
            if not cached or cached[:2] != (stat.st_mtime_ns, stat.st_size):
                cached = (stat.st_mtime_ns, stat.st_size, _read(path))
            seen[path], info = cached, cached[2]
            folder = path.parent.relative_to(self.root)
            title = info["album"] or (folder.name or "Singles")
            # wykonawca w kluczu: przy wspólnym folderze "Singles" różnych osób to osobne płyty
            artist = info["artist"] or folder.parent.name or folder.name or "Nieznany wykonawca"
            album_id = _id(f"{folder.as_posix()}\0{title}\0{artist}")
            album = found.setdefault(album_id, {
                "id": album_id, "title": title, "cover": False, "tracks": [],
                "artist": artist})
            track_id = _id(path.relative_to(self.root).as_posix())
            tracks[track_id] = path
            album["tracks"].append({"id": track_id, "title": info["title"], "video": info["video"]})
            if info["cover"] and album_id not in covers:
                covers[album_id], album["cover"] = path, True
        self._read_files, self._covers, self._tracks = seen, covers, tracks
        for album in found.values():
            album["tracks"].sort(key=lambda t: t["title"].casefold())
        return sorted(found.values(), key=lambda a: (a["artist"].casefold(), a["title"].casefold()))

    def track(self, track_id: str) -> tuple[Path, str] | None:
        """Plik utworu i jego typ; klient zna tylko identyfikator, nigdy ścieżkę."""
        if track_id not in self._tracks:
            self.albums()
        path = self._tracks.get(track_id)
        if path is None or not path.is_file():
            return None
        return path, TYPES[path.suffix.lower()]

    def cover(self, album_id: str) -> tuple[bytes, str] | None:
        if album_id not in self._covers:
            self.albums()
        path = self._covers.get(album_id)
        if path is None:
            return None
        try:
            picture = _picture(mutagen.File(path))
        except Exception:
            return None
        return picture if picture and picture[1] in IMAGES else None
