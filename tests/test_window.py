import sys
import time
import types

import pytest

import tray
from app import create_app


@pytest.fixture
def make_app(tmp_path):
    def _make():
        return create_app(lambda urls, progress: 0, tmp_path / "jobs.db", stream_seconds=0,
                          password_file=tmp_path / "password", settings=tmp_path / "s.json",
                          login_status=lambda: {"browser": None, "status": "off"})
    return _make


class Event:
    def __init__(self):
        self.handlers = []

    def __iadd__(self, handler):
        self.handlers.append(handler)
        return self


class Window:
    """Zamiast okna WebView2: zapamiętuje, co z nim robiono."""

    def __init__(self):
        self.events = types.SimpleNamespace(closing=Event())
        self.log = []

    def __getattr__(self, name):
        if name in ("show", "hide", "restore", "destroy"):
            return lambda: self.log.append(name)
        raise AttributeError(name)

    def close_button(self):
        answer = self.events.closing.handlers[0]()
        time.sleep(0.05)  # chowanie idzie osobnym wątkiem
        return answer


@pytest.fixture
def desktop(monkeypatch):
    """Podstawia bibliotekę okna i ikonę; scenario to działania użytkownika."""
    def make(scenario):
        seen = types.SimpleNamespace(window=Window(), icon_stopped=False)

        def create_window(title, url, **options):
            seen.title, seen.url, seen.options = title, url, options
            return seen.window

        fake = types.ModuleType("webview")
        fake.create_window = create_window
        fake.start = lambda **options: scenario(seen)
        monkeypatch.setitem(sys.modules, "webview", fake)

        def make_icon(show, quit):
            seen.show, seen.quit = show, quit
            return types.SimpleNamespace(run_detached=lambda: None,
                                         stop=lambda: setattr(seen, "icon_stopped", True))

        monkeypatch.setattr(tray, "make_icon", make_icon)
        return seen
    return make


def test_close_button_only_hides_the_window(desktop, make_app, tmp_path):
    def scenario(seen):
        assert seen.window.close_button() is False
        assert seen.window.log == ["hide"]
        seen.show()
        assert seen.window.log == ["hide", "restore", "show"]

    seen = desktop(scenario)
    tray.run_window(make_app(), "http://x/", False, tmp_path)
    assert (seen.title, seen.url, seen.options["hidden"]) == ("yt-audio", "http://x/", False)
    assert seen.icon_stopped


def test_quit_from_icon_really_closes(desktop, make_app, tmp_path):
    def scenario(seen):
        seen.quit()
        assert seen.window.close_button() is True
        assert seen.window.log == ["destroy"]

    desktop(scenario)
    tray.run_window(make_app(), "http://x/", True, tmp_path)


@pytest.mark.parametrize("password", [None, "tajne"])
def test_second_copy_shows_the_running_window(make_app, tmp_path, password):
    if password:
        (tmp_path / "password").write_text(password)
    app = make_app()
    shown = []
    app.state.show = lambda: shown.append(1)
    sock = tray.claim_port(0)
    server = tray.Background(app, sock)
    server.start()
    try:
        assert tray.show_running(sock.getsockname()[1], tmp_path / "password")
        assert shown == [1]
    finally:
        server.stop(timeout=10)
        sock.close()


def test_show_without_window_reports_failure(make_app, tmp_path):
    sock = tray.claim_port(0)
    server = tray.Background(make_app(), sock)
    server.start()
    try:
        assert not tray.show_running(sock.getsockname()[1], tmp_path / "password")
    finally:
        server.stop(timeout=10)
        sock.close()
