from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import config
import downloader
from app import create_app


@pytest.fixture
def settings(tmp_path):
    return tmp_path / "data" / "settings.json"


def test_default_library_without_settings(settings):
    assert config.library(settings) == config.music_dir()


def test_chosen_library_is_remembered_and_created(tmp_path, settings):
    config.set_library(str(tmp_path / "Muzyka ż"), settings)
    assert config.library(settings) == tmp_path / "Muzyka ż"
    assert (tmp_path / "Muzyka ż").is_dir()


def test_empty_path_restores_default(tmp_path, settings):
    config.set_library(str(tmp_path / "a"), settings)
    config.set_library("  ", settings)
    assert config.library(settings) == config.music_dir()


def test_relative_path_is_rejected(settings):
    with pytest.raises(ValueError):
        config.set_library("muzyka", settings)


def test_path_that_is_a_file_is_rejected(tmp_path, settings):
    (tmp_path / "plik").touch()
    with pytest.raises(ValueError):
        config.set_library(str(tmp_path / "plik"), settings)
    assert config.library(settings) == config.music_dir()


def test_damaged_settings_fall_back_to_default(settings):
    settings.parent.mkdir()
    settings.write_text("{uszkodzone")
    assert config.library(settings) == config.music_dir()


def jar(*names, domain=".youtube.com"):
    return lambda browser: [SimpleNamespace(name=n, domain=domain) for n in names]


@pytest.mark.parametrize("load, status", [
    (jar("LOGIN_INFO", "SAPISID"), "ok"),
    (jar("LOGIN_INFO", "__Secure-3PAPISID"), "ok"),
    (jar("PREF"), "logged_out"),
    (jar("LOGIN_INFO", "SAPISID", domain=".example.com"), "logged_out"),
])
def test_login_status(monkeypatch, load, status):
    monkeypatch.setenv("YT_AUDIO_BROWSER", "firefox")
    assert downloader.login_status(load) == {"browser": "firefox", "status": status}


def test_login_status_without_browser_profile(monkeypatch):
    def missing(browser):
        raise FileNotFoundError("could not find firefox cookies database")

    monkeypatch.setenv("YT_AUDIO_BROWSER", "firefox")
    assert downloader.login_status(missing)["status"] == "no_browser"


def test_login_status_when_cookies_are_off():
    assert downloader.login_status(jar())["status"] == "off"


@pytest.fixture
def client(tmp_path, settings):
    app = create_app(lambda urls, progress: 0, tmp_path / "jobs.db", stream_seconds=0,
                     password_file=tmp_path / "none", settings=settings,
                     login_status=lambda: {"browser": "firefox", "status": "ok"})
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        yield c


def test_settings_api(client, tmp_path):
    assert client.get("/settings").json() == {"library": str(config.music_dir())}
    chosen = str(tmp_path / "nowy")
    assert client.put("/settings", json={"library": chosen}).json() == {"library": chosen}
    assert client.get("/settings").json() == {"library": chosen}


def test_settings_api_reports_bad_path(client):
    res = client.put("/settings", json={"library": "wzgledna"})
    assert res.status_code == 422
    assert isinstance(res.json()["detail"], str)


def test_login_api(client):
    assert client.get("/login").json() == {"browser": "firefox", "status": "ok"}


def test_download_uses_chosen_library(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "library", lambda: tmp_path / "wybrany")
    used = []

    class Stop(Exception):
        pass

    def fake_ydl(library, *args):
        used.append(library)
        raise Stop

    monkeypatch.setattr(downloader, "make_ydl", fake_ydl)
    with pytest.raises(Stop):
        downloader.download(["x"], archive=tmp_path / "a.txt")
    assert used == [tmp_path / "wybrany"]


def test_version_api(client):
    from yt_dlp.version import __version__
    assert client.get("/version").json() == {"app": config.VERSION, "date": config.RELEASED, "yt_dlp": __version__}


def test_update_can_be_requested_from_page(tmp_path):
    requested = []
    app = create_app(lambda urls, progress: 0, tmp_path / "jobs.db", password_file=tmp_path / "none",
                     request_update=lambda: requested.append(1))
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        assert c.post("/update").status_code == 204
    assert requested == [1]
