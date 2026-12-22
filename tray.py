"""Uruchamia aplikację bez okna konsoli, z ikoną w zasobniku. Opcja --hidden nie otwiera strony."""
import http.client
import os
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

import config
import updater

PORT = 8765
MUTEX = "yt-audio-running"  # po tym instalator poznaje, że aplikacja działa
LOG = config.data_dir() / "app.log"


def claim_port(port: int) -> socket.socket | None:
    """Zajmuje port na tym komputerze; None, gdy jest zajęty."""
    sock = socket.socket()
    if sys.platform == "win32":  # bez tego Windows pozwala dwóm programom zająć ten sam port
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind(("127.0.0.1", port))
        sock.listen()
    except OSError:
        sock.close()
        return None
    return sock


def is_running(port: int, wait: float = 10) -> bool:
    """Czy na porcie odpowiada nasza aplikacja (druga kopia może się dopiero uruchamiać)."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.monotonic() + wait
    while True:
        try:
            with opener.open(f"http://127.0.0.1:{port}/", timeout=2) as page:
                return b"<title>yt-audio</title>" in page.read()
        except urllib.error.HTTPError as error:
            return error.code == 401  # włączone hasło
        except http.client.HTTPException:  # inny protokół
            return False
        except (OSError, ValueError):
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.3)


class Background:
    """Serwer w osobnym wątku, bo ikona zajmuje główny."""

    def __init__(self, app, sock: socket.socket):
        import uvicorn
        self.app = app
        self._sock = sock
        self._server = uvicorn.Server(uvicorn.Config(app, access_log=False, use_colors=False))
        self._thread = threading.Thread(target=self._server.run, kwargs={"sockets": [sock]}, daemon=True)

    def start(self) -> None:
        self._thread.start()
        while not self._server.started:
            if not self._thread.is_alive():
                raise RuntimeError("serwer nie wystartował")
            time.sleep(0.05)

    def stop(self, timeout: float) -> bool:
        """False, gdy trwa pobieranie; kolejka wznowi je przy następnym starcie."""
        self._server.should_exit = True
        self._thread.join(timeout)
        return not self._thread.is_alive()


def redirect_output(log: Path) -> None:
    """pythonw.exe nie ma konsoli, więc komunikaty idą do pliku (nowy przy każdym starcie)."""
    log.parent.mkdir(parents=True, exist_ok=True)
    sys.stdout = sys.stderr = open(log, "w", encoding="utf-8", errors="replace", buffering=1)


def show_error(text: str) -> None:
    print(text)
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "yt-audio", 0x10)


def open_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(path)
    else:
        subprocess.Popen(["xdg-open", str(path)])


def hold_mutex() -> None:
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.kernel32.CreateMutexW(None, False, MUTEX)  # zwalnia się z końcem procesu


def draw_icon():
    from PIL import Image, ImageDraw
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((2, 2, 62, 62), fill="#1f6feb")
    draw.ellipse((16, 38, 32, 50), fill="white")  # nuta
    draw.rectangle((28, 14, 32, 44), fill="white")
    draw.polygon([(32, 14), (46, 22), (46, 30), (32, 22)], fill="white")
    return image


def run_icon(open_page) -> None:
    import pystray
    pystray.Icon("yt-audio", draw_icon(), "yt-audio", pystray.Menu(
        pystray.MenuItem("Otwórz yt-audio", lambda: open_page(), default=True),
        pystray.MenuItem("Pokaż folder z muzyką", lambda: open_folder(config.library())),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Zakończ", lambda icon: icon.stop()),
    )).run()


def main() -> None:
    def open_page():
        webbrowser.open(f"http://127.0.0.1:{PORT}/")

    sock = claim_port(PORT)
    if sock is None:
        if is_running(PORT, wait=150):  # pierwsza kopia może właśnie aktualizować yt-dlp
            open_page()
        else:
            show_error(f"Port {PORT} zajmuje inny program. Zamknij go i spróbuj ponownie.")
        return

    hold_mutex()
    redirect_output(LOG)  # dopiero tutaj, żeby druga kopia nie skasowała logu pierwszej
    try:
        updater.update_if_due()
        from app import app  # dopiero po aktualizacji, bo ładuje yt-dlp
        server = Background(app, sock)
        server.start()
        if "--hidden" not in sys.argv:
            open_page()
        run_icon(open_page)
        server.stop(timeout=5)
    except Exception:
        traceback.print_exc()
        show_error(f"yt-audio nie może działać. Szczegóły: {LOG}")
    os._exit(0)  # trwające pobieranie wznowi się przy następnym starcie


if __name__ == "__main__":
    main()
