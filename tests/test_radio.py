import pytest
from fastapi.testclient import TestClient

import config
import downloader
from app import create_app
from stream import Streamer

SEED, OTHER, LIKED = "aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc"


def entry(video_id, title="T", duration=200):
    return {"id": video_id, "url": f"https://www.youtube.com/watch?v={video_id}",
            "title": title, "duration": duration}


class YouTube:
    def __init__(self, *entries):
        self.asked, self.entries = [], list(entries) or [entry(SEED), entry(OTHER)]

    def __call__(self, url, limit=50):
        self.asked.append(url)
        if url.endswith("list=LL"):
            return {"_type": "playlist", "entries": [entry(LIKED)]}
        return {"_type": "playlist", "entries": self.entries}


@pytest.fixture(autouse=True)
def cookies(monkeypatch):
    monkeypatch.setenv("YT_AUDIO_BROWSER", "chrome")


def test_radio_from_a_track():
    youtube = YouTube()
    result = downloader.radio(None, SEED, [], youtube)
    assert youtube.asked == [f"https://www.youtube.com/watch?v={SEED}&list=RD{SEED}"]
    assert [e["id"] for e in result["entries"]] == [SEED, OTHER]
    assert result["entries"][0]["thumb"].endswith(f"{SEED}/mqdefault.jpg")


@pytest.mark.parametrize("source, asked", [
    ("mix", [f"https://www.youtube.com/watch?v={OTHER}&list=RDMM"]),
    ("library", [f"https://www.youtube.com/watch?v={OTHER}&list=RD{OTHER}"]),
    ("liked", ["https://www.youtube.com/playlist?list=LL",
               f"https://www.youtube.com/watch?v={LIKED}&list=RD{LIKED}"]),
])
def test_profile_radio(source, asked):
    youtube = YouTube()
    downloader.radio(source, None, [OTHER], youtube)
    assert youtube.asked == asked


def test_mix_starts_from_liked_when_library_is_empty():
    youtube = YouTube()
    downloader.radio("mix", None, [], youtube)
    assert youtube.asked[-1] == f"https://www.youtube.com/watch?v={LIKED}&list=RDMM"


def test_long_sets_and_unavailable_are_skipped():
    youtube = YouTube(entry(SEED, duration=720), entry(OTHER, duration=3600),
                      entry(LIKED, "[Private video]"), entry("zle"))
    assert [e["id"] for e in downloader.radio(None, SEED, [], youtube)["entries"]] == [SEED]


@pytest.mark.parametrize("source, seed, own", [
    ("library", None, []), (None, "../x", []), ("cos", None, [SEED])])
def test_bad_requests(source, seed, own):
    with pytest.raises(ValueError):
        downloader.radio(source, seed, own, YouTube())


def test_profile_radio_needs_login_but_track_radio_does_not(monkeypatch):
    monkeypatch.delenv("YT_AUDIO_BROWSER")
    for source in ("mix", "liked"):
        with pytest.raises(ValueError):
            downloader.radio(source, None, [SEED], YouTube())
    assert downloader.radio(None, SEED, [], YouTube())["entries"]


def test_radio_api_and_preparing_next_track(tmp_path):
    asked, resolved = [], []

    def radio(source, seed, own):
        asked.append((source, seed, own))
        if source == "zly":
            raise ValueError("nie ma takiego radia")
        return {"title": "Radio", "entries": []}

    streamer = Streamer(lambda v: resolved.append(v) or ("u", {}, "audio/webm"), None)
    config.set_library(str(tmp_path / "music"), tmp_path / "s.json")  # pusta płytoteka
    app = create_app(lambda urls, progress: 0, tmp_path / "jobs.db", stream_seconds=0,
                     password_file=tmp_path / "none", settings=tmp_path / "s.json",
                     login_status=lambda: {"browser": None, "status": "off"},
                     streamer=streamer, radio=radio)
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        assert c.get("/radio", params={"seed": SEED}).json() == {"title": "Radio", "entries": []}
        assert c.get("/radio", params={"source": "zly"}).status_code == 422
        assert c.post(f"/prepare/{SEED}").status_code == 204
        assert c.post("/prepare/zle").status_code == 404
        assert c.get("/radio.js").status_code == 200
    assert asked[0] == (None, SEED, []) and resolved == [SEED]


class Broken(YouTube):
    """Pierwsze `broken` filmów startowych jest niedostępnych, którekolwiek zostaną wylosowane."""

    def __init__(self, broken):
        super().__init__()
        self.broken, self.starts = broken, 0

    def __call__(self, url, limit=50):
        if not url.endswith("list=LL"):
            self.starts += 1
            if self.starts <= self.broken:
                raise OSError("Video unavailable")
        result = super().__call__(url, limit)
        if url.endswith("list=LL"):
            result = {"_type": "playlist", "entries": [entry(SEED), entry(OTHER), entry(LIKED)]}
        return result


@pytest.mark.parametrize("source", ["mix", "library", "liked"])
def test_unavailable_start_video_does_not_stop_the_radio(source):
    youtube = Broken(2)
    assert downloader.radio(source, None, [SEED, OTHER, LIKED], youtube)["entries"]


def test_radio_reports_the_error_when_no_start_works():
    with pytest.raises(OSError):
        downloader.radio("library", None, [SEED, OTHER], Broken(9))
