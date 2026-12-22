"""Przy starcie: czy jest Firefox i czy zalogowano w nim YouTube; jeśli nie, pomaga to naprawić."""
import os
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

import downloader

LOGIN_URL = "https://accounts.google.com/ServiceLogin?service=youtube&continue=https://www.youtube.com/"
DOWNLOAD_PAGE = "https://www.mozilla.org/pl/firefox/new/"


def find_firefox() -> str | None:
    if sys.platform != "win32":
        return None
    import winreg
    key = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\firefox.exe"
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            path = winreg.QueryValue(hive, key)
        except OSError:
            continue
        if Path(path).is_file():
            return path
    for root in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        path = Path(os.environ.get(root, "")) / "Mozilla Firefox" / "firefox.exe"
        if root in os.environ and path.is_file():
            return str(path)
    return None


def install_firefox() -> None:
    """Przez winget; Windows sam zapyta o zgodę. Czy się udało, sprawdza find_firefox."""
    command = ["winget", "install", "--exact", "--id", "Mozilla.Firefox.pl", "--source", "winget",
               "--accept-source-agreements", "--silent"]
    try:
        subprocess.run(command, check=False, timeout=900,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"winget: {exc}")


def open_login(path: str) -> None:
    subprocess.Popen([path, LOGIN_URL])


class Account:
    """state: checking, installing, waiting, ok, logged_out, missing, install_failed."""

    def __init__(self, find=find_firefox, status=downloader.login_status, install=install_firefox,
                 open_login=open_login, download_page=lambda: webbrowser.open(DOWNLOAD_PAGE),
                 pause: float = 3, tries: int = 200):
        self._find, self._status, self._install = find, status, install
        self._open_login, self._download_page = open_login, download_page
        self._pause, self._tries = pause, tries
        self._busy = threading.Lock()
        self.state = "checking"

    def start(self, act: bool = True) -> None:
        if not self._busy.acquire(blocking=False):
            return  # poprzednie sprawdzenie jeszcze trwa

        def work():
            try:
                self.run(act)
            finally:
                self._busy.release()

        threading.Thread(target=work, daemon=True).start()

    def _logged_in(self) -> bool:
        try:
            return self._status()["status"] == "ok"
        except Exception as exc:  # np. Firefox właśnie zapisuje cookies
            print(f"logowanie: {exc}")
            return False

    def run(self, act: bool = True) -> None:
        """act=False tylko sprawdza, bez instalowania i otwierania okien (start w tle)."""
        self.state = "checking"
        path = self._find()
        if not path:
            if not act:
                self.state = "missing"
                return
            self.state = "installing"
            self._install()
            path = self._find()
            if not path:
                self.state = "install_failed"
                self._download_page()
                return
            self.state = "checking"
        if self._logged_in():
            self.state = "ok"
            return
        if not act:
            self.state = "logged_out"
            return
        self.state = "waiting"
        self._open_login(path)
        for _ in range(self._tries):  # domyślnie 10 minut
            time.sleep(self._pause)
            if self._logged_in():
                self.state = "ok"
                return
        self.state = "logged_out"
