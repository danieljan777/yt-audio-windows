from pathlib import Path

import config


def test_windows_data_goes_to_local_appdata():
    env = {"LOCALAPPDATA": "/users/ala/AppData/Local"}
    assert config.data_dir("win32", env) == Path("/users/ala/AppData/Local/yt-audio")


def test_linux_data_stays_in_project():
    assert config.data_dir("linux", {}) == Path(config.__file__).resolve().parent / "data"


def test_windows_music_folder_follows_system_setting():
    # np. folder Muzyka przeniesiony do OneDrive albo na inny dysk
    assert config.music_dir("win32", lambda: "/d/Moja muzyka") == Path("/d/Moja muzyka")


def test_linux_music_folder():
    assert config.music_dir("linux") == Path.home() / "Muzyka"


def test_firefox_is_default_only_on_windows():
    assert config.browser("win32", {}) == "firefox"
    assert config.browser("linux", {}) is None
    assert config.browser("win32", {"YT_AUDIO_BROWSER": ""}) is None
    assert config.browser("linux", {"YT_AUDIO_BROWSER": "chrome"}) == "chrome"


def test_bundled_tools_are_used(tmp_path):
    (tmp_path / "deno.exe").touch()
    (tmp_path / "ffmpeg.exe").touch()
    assert config.tool_options(tmp_path) == {
        "js_runtimes": {"deno": {"path": str(tmp_path / "deno.exe")}},
        "ffmpeg_location": str(tmp_path)}


def test_system_tools_without_bundle(tmp_path):
    assert config.tool_options(tmp_path) == {"js_runtimes": {"deno": {}, "node": {}}}
