"""Raz w tygodniu aktualizuje yt-dlp, zanim aplikacja go załaduje. Nie importuje yt_dlp."""
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import config

STATE = config.data_dir() / "update.json"
PACKAGE = "yt-dlp[default]"
WEEK = 7 * 24 * 3600


def run_pip(args: list[str], timeout: float | None) -> None:
    subprocess.run([sys.executable, "-m", "pip", "--disable-pip-version-check", *args],
                   check=True, timeout=timeout, stdin=subprocess.DEVNULL,
                   stdout=sys.stdout, stderr=subprocess.STDOUT,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))  # bez czarnego okna


def _last_check(state: Path) -> float | None:
    try:
        return float(json.loads(state.read_text(encoding="utf-8"))["checked"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def update_if_due(state: Path = STATE, now: float | None = None, pip=run_pip) -> None:
    now = time.time() if now is None else now
    last = _last_check(state)
    if last is not None and 0 <= now - last < WEEK:
        return
    print("sprawdzam aktualizację yt-dlp", flush=True)
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            # pobieranie można przerwać; instalacja idzie potem z dysku i bez limitu czasu
            pip(["download", "--retries", "0", "--timeout", "10", "-d", folder, PACKAGE], 120)
            pip(["install", "--upgrade", "--no-index", "--find-links", folder, PACKAGE], None)
    except (OSError, subprocess.SubprocessError) as exc:  # np. brak sieci: ponowi przy następnym starcie
        print(f"aktualizacja yt-dlp nieudana: {exc}", flush=True)
        return
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps({"checked": now}), encoding="utf-8")


def request_update(state: Path = STATE) -> None:
    state.unlink(missing_ok=True)
