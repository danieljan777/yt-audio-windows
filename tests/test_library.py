import base64
import json
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient
from mutagen.flac import Picture
from mutagen.oggopus import OggOpus

from app import create_app
from library import Library

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


@pytest.fixture(scope="module")
def silence(tmp_path_factory):
    path = tmp_path_factory.mktemp("audio") / "silence.opus"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=48000",
                    "-t", "0.1", "-c:a", "libopus", str(path)], check=True)
    return path


@pytest.fixture
def add(tmp_path, silence):
    def _add(relative, cover=None, mime="image/png", **tags):
        path = tmp_path / "music" / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(silence, path)
        audio = OggOpus(path)
        audio.delete()
        audio.update(tags)
        if cover:
            picture = Picture()
            picture.data, picture.mime, picture.type = cover, mime, 3
            audio["metadata_block_picture"] = [base64.b64encode(picture.write()).decode()]
        audio.save()
        return path
    return _add


def titles(album):
    return [track["title"] for track in album["tracks"]]


def test_albums_come_from_tags(tmp_path, add):
    add("Kanal/Folder/01.opus", artist="Modrzew", album="Nocny kurs", title="Świt")
    add("Kanal/Folder/02.opus", artist="Modrzew", album="Nocny kurs", title="Bruk")
    [album] = Library(tmp_path / "music").albums()
    assert (album["artist"], album["title"], album["cover"]) == ("Modrzew", "Nocny kurs", False)
    assert titles(album) == ["Bruk", "Świt"]


def test_without_tags_folder_and_file_names_are_used(tmp_path, add):
    add("Lena Far/Przypływ/Fala.opus")
    [album] = Library(tmp_path / "music").albums()
    assert (album["artist"], album["title"], titles(album)) == ("Lena Far", "Przypływ", ["Fala"])


def test_damaged_and_unfinished_files(tmp_path, add):
    folder = add("A/B/dobry.opus", title="Dobry").parent
    (folder / "zepsuty.opus").write_bytes(b"to nie jest audio")
    (folder / "w trakcie.temp.opus").write_bytes(b"")
    (folder / "okladka.png").write_bytes(PNG)
    [album] = Library(tmp_path / "music").albums()
    assert titles(album) == ["Dobry", "zepsuty"]


def test_missing_folder_is_empty_collection(tmp_path):
    assert Library(tmp_path / "nie ma").albums() == []


def test_new_files_appear_without_restart(tmp_path, add):
    library = Library(tmp_path / "music")
    add("A/Jeden/x.opus")
    assert len(library.albums()) == 1
    add("A/Dwa/y.opus")
    assert [a["title"] for a in library.albums()] == ["Dwa", "Jeden"]


def test_cover(tmp_path, add):
    add("A/B/x.opus", cover=PNG)
    library = Library(tmp_path / "music")
    [album] = library.albums()
    assert album["cover"] and library.cover(album["id"]) == (PNG, "image/png")


def test_cover_of_unexpected_type_is_ignored(tmp_path, add):
    add("A/B/x.opus", cover=b"<svg onload=alert(1)>", mime="image/svg+xml")
    library = Library(tmp_path / "music")
    [album] = library.albums()
    assert not album["cover"] and library.cover(album["id"]) is None


@pytest.fixture
def client(tmp_path):
    def _client(source="127.0.0.1"):
        settings = tmp_path / "settings.json"
        settings.write_text(json.dumps({"library": str(tmp_path / "music")}))
        app = create_app(lambda urls, progress: 0, tmp_path / "jobs.db", stream_seconds=0,
                         password_file=tmp_path / "none", settings=settings)
        return TestClient(app, base_url="http://127.0.0.1", client=(source, 50000))
    return _client


def test_library_and_cover_api(client, add):
    add("A/B/x.opus", cover=PNG)
    with client() as c:
        [album] = c.get("/library").json()
        cover = c.get(f"/cover/{album['id']}")
        assert cover.content == PNG and cover.headers["content-type"] == "image/png"
        assert cover.headers["x-content-type-options"] == "nosniff"
        assert c.get("/cover/..%2F..%2Fetc%2Fpasswd").status_code == 404


@pytest.mark.parametrize("path", ["/", "/app.css", "/app.js", "/player.js", "/font.ttf", "/library", "/cover/x", "/track/x", "/stream/x"])
def test_new_routes_need_login_from_network(client, path):
    with client(source="192.168.20.50") as c:
        assert c.get(path).status_code == 403


@pytest.mark.parametrize("path", ["/", "/app.css", "/app.js", "/player.js", "/font.ttf"])
def test_page_files_are_served(client, path):
    with client() as c:
        assert c.get(path).status_code == 200


def test_track_is_served_with_seeking(client, add):
    data = add("A/B/x.opus").read_bytes()
    with client() as c:
        [album] = c.get("/library").json()
        url = f"/track/{album['tracks'][0]['id']}"
        whole = c.get(url)
        assert whole.content == data and whole.headers["content-type"] == "audio/ogg"
        part = c.get(url, headers={"Range": "bytes=4-11"})
        assert part.status_code == 206 and part.content == data[4:12]


def test_unknown_or_removed_track_is_not_served(client, add):
    path = add("A/B/x.opus")
    with client() as c:
        [album] = c.get("/library").json()
        assert c.get("/track/..%2F..%2Fetc%2Fpasswd").status_code == 404
        path.unlink()
        assert c.get(f"/track/{album['tracks'][0]['id']}").status_code == 404


def test_collection_follows_folder_from_settings(client, add, tmp_path):
    add("A/B/x.opus")
    with client() as c:
        assert len(c.get("/library").json()) == 1
        assert c.put("/settings", json={"library": str(tmp_path / "pusty")}).status_code == 200
        assert c.get("/library").json() == []


@pytest.mark.parametrize("tags, video", [
    ({"purl": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"}, "dQw4w9WgXcQ"),
    ({"comment": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"}, "dQw4w9WgXcQ"),
    ({"comment": "świetny numer"}, None),
    ({}, None),
])
def test_downloaded_track_knows_its_video(tmp_path, add, tags, video):
    add("A/B/x.opus", **tags)
    [album] = Library(tmp_path / "music").albums()
    assert album["tracks"][0]["video"] == video


def test_songs_in_one_folder_stay_separate_records(tmp_path, add):
    add("A - x.opus", artist="A", album="Singles", title="x")
    add("B - y.opus", artist="B", album="Singles", title="y")
    add("A - z.opus", artist="A", album="Singles", title="z")
    albums = Library(tmp_path / "music").albums()
    assert [(a["artist"], titles(a)) for a in albums] == [("A", ["x", "z"]), ("B", ["y"])]


def test_untagged_file_in_music_folder_has_a_record(tmp_path, add):
    add("A - x.opus")
    [album] = Library(tmp_path / "music").albums()
    assert (album["title"], album["artist"], titles(album)) == ("Singles", "Nieznany wykonawca", ["A - x"])
