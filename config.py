"""Różnice między Windows a Linuksem: ścieżki, przeglądarka, narzędzia."""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VERSION = "1.1.0"
RELEASED = "2026-12-22"


def data_dir(platform: str = sys.platform, env=os.environ) -> Path:
    if platform == "win32":
        return Path(env["LOCALAPPDATA"]) / "yt-audio"
    return ROOT / "data"


def _windows_music() -> str:
    # z rejestru, bo folder Muzyka bywa przeniesiony (OneDrive, inny dysk)
    import winreg
    path = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
        return os.path.expandvars(winreg.QueryValueEx(key, "My Music")[0])


def music_dir(platform: str = sys.platform, windows_music=_windows_music) -> Path:
    if platform == "win32":
        return Path(windows_music())
    return Path.home() / "Muzyka"


SETTINGS = data_dir() / "settings.json"


def library(settings: Path = SETTINGS) -> Path:
    """Folder muzyki wybrany w ustawieniach albo systemowy."""
    try:
        return Path(json.loads(settings.read_text(encoding="utf-8"))["library"])
    except (OSError, ValueError, KeyError, TypeError):  # brak pliku albo uszkodzony
        return music_dir()


def set_library(path: str, settings: Path = SETTINGS) -> None:
    path = path.strip().strip('"')  # Eksplorator kopiuje ścieżki w cudzysłowie
    if path:
        if not Path(path).is_absolute():
            raise ValueError("podaj pełną ścieżkę do folderu")
        try:
            Path(path).mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise ValueError(f"nie można użyć tego folderu: {exc.strerror}")
        if not os.access(path, os.W_OK):
            raise ValueError("brak prawa zapisu w tym folderze")
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text(json.dumps({"library": path} if path else {}), encoding="utf-8")


def browser(platform: str = sys.platform, env=os.environ) -> str | None:
    """Skąd brać cookies; na Windows działa tylko Firefox. Puste = bez cookies."""
    default = "firefox" if platform == "win32" else ""
    return env.get("YT_AUDIO_BROWSER", default) or None


def tool_options(tools: Path = ROOT / "tools") -> dict:
    """deno i ffmpeg z instalatora, a bez nich te z systemu."""
    deno = tools / "deno.exe"
    options = {"js_runtimes": {"deno": {"path": str(deno)}} if deno.exists()
               else {"deno": {}, "node": {}}}
    if (tools / "ffmpeg.exe").exists():
        options["ffmpeg_location"] = str(tools)
    return options
