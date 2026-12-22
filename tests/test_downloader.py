import subprocess
from pathlib import Path

import pytest
from yt_dlp import YoutubeDL
from yt_dlp.postprocessor import FFmpegMetadataPP

from downloader import (build_options, list_my_playlists, make_ydl, own_playlists,
                        playlist_summary)


def fmt(format_id, ext, acodec, abr):
    return {"format_id": format_id, "ext": ext, "acodec": acodec,
            "vcodec": "none", "abr": abr, "tbr": abr, "url": "x"}


def pick(formats):
    with YoutubeDL(build_options(Path("/m"), Path("/d/a.txt")) | {"quiet": True}) as ydl:
        selector = ydl.build_format_selector(ydl.params["format"])
        ctx = {"formats": formats, "has_merged_format": False, "incomplete_formats": True}
        return [f["format_id"] for f in selector(ctx)]


def path_for(**info):
    with YoutubeDL(build_options(Path("/m"), Path("/d/a.txt"))) as ydl:
        return ydl.prepare_filename({"id": "i", "ext": "opus", **info})


def test_prefers_opus_and_skips_drc():
    formats = [fmt("140", "m4a", "mp4a.40.2", 130), fmt("251", "webm", "opus", 106),
               fmt("251-drc", "webm", "opus", 200)]
    assert pick(formats) == ["251"]


def test_falls_back_to_m4a_without_opus():
    assert pick([fmt("140", "m4a", "mp4a.40.2", 130),
                 fmt("140-drc", "m4a", "mp4a.40.2", 200)]) == ["140"]


def test_uses_drc_only_when_nothing_else():
    assert pick([fmt("251-drc", "webm", "opus", 100)]) == ["251-drc"]


def test_path_uses_artist_and_album():
    assert Path(path_for(artist="A", uploader="U", album="Al", title="T")) == Path("/m/A/Al/T.opus")


def test_path_falls_back_to_uploader_and_singles():
    assert Path(path_for(uploader="U", title="T")) == Path("/m/U/Singles/T.opus")


def test_no_transcoding():
    pp = build_options(Path("/m"), Path("/d/a.txt"))["postprocessors"][0]
    assert (pp["key"], pp["preferredcodec"]) == ("FFmpegExtractAudio", "best")


def test_progress_hook_reports_percent_and_title():
    seen = []
    hook = build_options(Path("/m"), Path("/d/a.txt"), lambda *a: seen.append(a))["progress_hooks"][0]
    hook({"status": "downloading", "downloaded_bytes": 25, "total_bytes": 100, "info_dict": {"title": "T"}})
    hook({"status": "downloading", "downloaded_bytes": 25, "info_dict": {"title": "T"}})
    hook({"status": "finished", "info_dict": {"title": "T"}})
    assert seen == [(25.0, "T"), (None, "T"), (100.0, "T")]


def test_browser_cookies_only_when_requested(monkeypatch):
    monkeypatch.setenv("YT_AUDIO_BROWSER", "")
    assert "cookiesfrombrowser" not in build_options(Path("/m"), Path("/d/a.txt"))
    monkeypatch.setenv("YT_AUDIO_BROWSER", "chrome")
    assert build_options(Path("/m"), Path("/d/a.txt"))["cookiesfrombrowser"] == ("chrome",)


def processed(**info):
    """Przepuszcza dane filmu przez prawdziwe przetwarzanie yt-dlp, bez sieci."""
    with make_ydl(Path("/m"), Path("/d/a.txt")) as ydl:
        ydl.params["simulate"] = True
        result, _ = ydl.pre_process({"id": "i", "ext": "opus", "uploader": "Kanał", **info})
        return result.get("artist"), result["title"], Path(ydl.prepare_filename(result))


@pytest.mark.parametrize("title, artist, track", [
    ("Bonafique - Swing 57 (Dr. Alban Vocal) Extended Mix", "Bonafique",
     "Swing 57 (Dr. Alban Vocal) Extended Mix"),
    ("Daft Punk – One More Time (Official Video)", "Daft Punk", "One More Time"),
    ("A - B [Official Music Video] [4K]", "A", "B"),
    ("A - B - Live", "A", "B - Live"),
])
def test_artist_and_title_from_video_name(title, artist, track):
    assert processed(title=title) == (artist, track, Path(f"/m/{artist}/Singles/{track}.opus"))


def test_title_without_dash_is_untouched():
    assert processed(title="Jay-Z mix") == (None, "Jay-Z mix", Path("/m/Kanał/Singles/Jay-Z mix.opus"))


def test_artist_from_youtube_wins():
    assert processed(title="X - Y", artist="Prawdziwy")[:2] == ("Prawdziwy", "X - Y")


@pytest.mark.parametrize("info, album", [
    ({}, "Singles"),
    ({"playlist_title": "Lato"}, "Lato"),
    ({"album": "Discovery", "playlist_title": "Lato"}, "Discovery"),
])
def test_album_tag_matches_folder(info, album):
    with make_ydl(Path("/m"), Path("/d/a.txt")) as ydl:
        result, _ = ydl.pre_process({"id": "i", "ext": "opus", "uploader": "U", "title": "T", **info})
        assert result["album"] == album
        assert Path(ydl.prepare_filename(result)) == Path(f"/m/U/{album}/T.opus")


def test_description_is_not_written_to_tags(tmp_path):
    song = tmp_path / "s.opus"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "anullsrc", "-t", "0.2",
                    "-c:a", "libopus", str(song)], check=True)
    with make_ydl(tmp_path, tmp_path / "a.txt") as ydl:
        info, _ = ydl.pre_process({"id": "i", "ext": "opus", "title": "A - B",
                                   "description": "linki i reklamy",
                                   "webpage_url": "https://youtu.be/i"})
        info["filepath"] = str(song)
        FFmpegMetadataPP(ydl).run(info)
    tags = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream_tags", str(song)],
                          check=True, capture_output=True, encoding="utf-8").stdout
    assert "linki i reklamy" not in tags
    assert "TAG:title=B" in tags
    assert "https://youtu.be/i" in tags  # skąd pochodzi plik


def test_cover_is_cropped_to_square(tmp_path):
    song, thumb = tmp_path / "s.opus", tmp_path / "s.webp"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "anullsrc", "-t", "0.2",
                    "-c:a", "libopus", str(song)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=320x180",
                    "-frames:v", "1", str(thumb)], check=True)
    with make_ydl(tmp_path, tmp_path / "a.txt") as ydl:
        ydl.post_process(str(song), {"id": "i", "ext": "opus", "title": "T", 
                                     "thumbnails": [{"id": "0", "url": "x", "filepath": str(thumb)}]},
                         {str(thumb): str(thumb)})
    size = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries",
                           "stream=width,height", "-of", "csv=p=0", str(song)],
                          check=True, capture_output=True, encoding="utf-8").stdout.strip()
    assert size == "180,180"


def test_playlist_name_becomes_album():
    with make_ydl(Path("/m"), Path("/d/a.txt"), album="Lato") as ydl:
        result, _ = ydl.pre_process({"id": "i", "ext": "opus", "uploader": "U", "title": "T"})
        assert Path(ydl.prepare_filename(result)) == Path("/m/U/Lato/T.opus")
        assert ydl.params["sleep_interval"] > 0  # przerwy, żeby uniknąć błędu 429


def test_single_download_has_no_delay():
    with make_ydl(Path("/m"), Path("/d/a.txt")) as ydl:
        assert not ydl.params.get("sleep_interval")


def test_playlist_entries_skip_unavailable():
    info = {"_type": "playlist", "title": "Lato", "entries": [
        {"url": "https://www.youtube.com/watch?v=a", "title": "A"},
        {"url": "https://www.youtube.com/watch?v=b", "title": "[Private video]"},
        {"url": "https://www.youtube.com/watch?v=c", "title": "[Deleted video]"}]}
    assert playlist_summary(info) == {
        "title": "Lato", "entries": [{"url": "https://www.youtube.com/watch?v=a", "title": "A", "thumb": None, "id": None}]}


def test_single_video_is_not_a_playlist():
    with pytest.raises(ValueError):
        playlist_summary({"title": "film"})


def test_my_playlists_skip_automatic_mixes():
    def entry(list_id, title):
        return {"id": list_id, "title": title, "url": f"https://www.youtube.com/playlist?list={list_id}"}

    info = {"_type": "playlist", "entries": [entry("PL1", "Lato"), entry("RDx", "Mix - A"), entry("LL", "Liked videos")]}
    assert [p["title"] for p in own_playlists(info)] == ["Lato", "Liked videos"]


def test_my_playlists_need_browser_cookies(monkeypatch):
    monkeypatch.setenv("YT_AUDIO_BROWSER", "")
    with pytest.raises(ValueError):
        list_my_playlists()


def test_long_names_fit_windows_path_limit():
    name = path_for(artist="A" * 200, album="B" * 200, title="C" * 200)
    assert len(name) < 250
    assert name.endswith(".opus")


@pytest.mark.parametrize("video_id, thumb", [
    ("dQw4w9WgXcQ", "https://i.ytimg.com/vi/dQw4w9WgXcQ/mqdefault.jpg"),
    ("../../etc", None),
    (None, None),
])
def test_playlist_entries_have_thumbnail(video_id, thumb):
    info = {"_type": "playlist", "entries": [{"id": video_id, "url": "u", "title": "t"}]}
    entry = playlist_summary(info)["entries"][0]
    assert entry["thumb"] == thumb
    assert entry["id"] == (video_id if thumb else None)
