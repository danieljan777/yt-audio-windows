import pytest
from fastapi.testclient import TestClient

from app import create_app
from stream import CHUNK, Streamer

DATA = bytes(range(256)) * 40000  # ok. 10 MB
VIDEO = "dQw4w9WgXcQ"


class Upstream:
    """Zamiast YouTube: liczy wyszukiwania adresu i oddaje zakresy bajtów."""

    def __init__(self, broken=0):
        self.resolved, self.ranges, self.broken = [], [], broken

    def resolve(self, video_id):
        self.resolved.append(video_id)
        return f"https://example/{len(self.resolved)}", {"User-Agent": "x"}, "audio/webm"

    def fetch(self, url, headers, start, end):
        if self.broken:
            self.broken -= 1
            raise OSError("adres wygasł")
        self.ranges.append((start, end))
        return DATA[start:end + 1], len(DATA)


@pytest.fixture
def client(tmp_path):
    def make(upstream):
        app = create_app(lambda urls, progress: 0, tmp_path / "jobs.db", stream_seconds=0,
                         password_file=tmp_path / "none", settings=tmp_path / "settings.json",
                         streamer=Streamer(upstream.resolve, upstream.fetch))
        return TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000))
    return make


def test_stream_is_sent_in_chunks(client):
    upstream = Upstream()
    with client(upstream) as c:
        first = c.get(f"/stream/{VIDEO}", headers={"Range": "bytes=0-"})
        assert first.status_code == 206 and first.content == DATA[:CHUNK]
        assert first.headers["content-range"] == f"bytes 0-{CHUNK - 1}/{len(DATA)}"
        assert first.headers["content-type"] == "audio/webm"
        part = c.get(f"/stream/{VIDEO}", headers={"Range": "bytes=100-199"})
        assert part.content == DATA[100:200]
    assert upstream.resolved == [VIDEO]  # adres szukany raz


def test_expired_address_is_looked_up_again(client):
    upstream = Upstream(broken=1)
    with client(upstream) as c:
        assert c.get(f"/stream/{VIDEO}").status_code == 206
    assert len(upstream.resolved) == 2


def test_youtube_failure_is_reported(client):
    with client(Upstream(broken=9)) as c:
        assert c.get(f"/stream/{VIDEO}").status_code == 502


@pytest.mark.parametrize("video_id", ["krotki", "a" * 12, "..%2F..%2Fetcpw"])
def test_only_video_ids_are_accepted(client, video_id):
    upstream = Upstream()
    with client(upstream) as c:
        assert c.get(f"/stream/{video_id}").status_code == 404
    assert upstream.resolved == []


def test_start_past_the_end_is_rejected(client):
    with client(Upstream()) as c:
        assert c.get(f"/stream/{VIDEO}", headers={"Range": f"bytes={len(DATA)}-"}).status_code == 416
