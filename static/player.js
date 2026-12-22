// Odtwarzacz: kolejka całej kolekcji, pasek na dole, sterowanie z ekranu blokady.
const audio = $("audio");
let queue = [], source = [], position = -1, shuffled = false;

const current = () => queue[position];

const artistAndAlbum = album => album.title === "Singles" ? album.artist : album.artist + ", " + album.title;

// pozycja kolejki z kolekcji
const fromLibrary = (track, album) => ({
  src: "/track/" + track.id, title: track.title, subtitle: artistAndAlbum(album),
  artist: album.artist, album: album.title, albumId: album.id, video: track.video,
  cover: album.cover ? "/cover/" + album.id : null, art: () => sleeve(album)});

// utwór z playlisty: z dysku, jeśli już pobrany, inaczej prosto z YouTube
function fromPlaylist(entry, name) {
  for (const album of albums) {
    const track = album.tracks.find(t => t.video === entry.id);
    if (track) return fromLibrary(track, album);
  }
  return {
    src: "/stream/" + entry.id, title: entry.title, subtitle: "Z playlisty " + name,
    artist: "", album: name, video: entry.id, cover: entry.thumb, streamed: true,
    art: () => {
      const box = element("span", "", "sleeve");
      const image = element("img", "", "art");
      image.alt = "";
      image.referrerPolicy = "no-referrer";
      image.src = entry.thumb;
      box.append(image);
      return box;
    }};
}

function mix(list) {
  for (let i = list.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [list[i], list[j]] = [list[j], list[i]];
  }
  return list;
}

// kolejka od wybranej pozycji: po kolei albo losowo
function arrange(list, start) {
  source = list;
  queue = shuffled ? [list[start], ...mix(list.filter((_, i) => i !== start))] : list;
  position = shuffled ? 0 : start;
}

function start() {
  const item = current();
  audio.src = item.src;
  audio.play().catch(() => {});  // błąd pliku zgłasza zdarzenie "error"
  $("player").hidden = false;
  document.body.classList.add("has-player");
  $("message").textContent = "";
  $("now-title").textContent = item.title;
  $("now-artist").textContent = item.streamed ? "Łączę z YouTube…" : item.subtitle;
  $("now-art").replaceChildren(item.art());
  if ("mediaSession" in navigator) {
    navigator.mediaSession.metadata = new MediaMetadata({
      title: item.title, artist: item.artist, album: item.album,
      artwork: item.cover ? [{src: item.cover}] : []});
  }
  markPlaying();
}

function play(trackId) {
  const all = albums.flatMap(album => album.tracks.map(track => fromLibrary(track, album)));
  arrange(all, Math.max(all.findIndex(item => item.src === "/track/" + trackId), 0));
  if (current()) start();
}

function playPlaylist(entries, index, name) {
  const playable = entries.filter(entry => entry.id);
  arrange(playable.map(entry => fromPlaylist(entry, name)), Math.max(playable.indexOf(entries[index]), 0));
  if (current()) start();
}

function step(by) {
  if (by < 0 && audio.currentTime > 3) { audio.currentTime = 0; return; }
  if (!queue[position + by]) return;  // koniec kolekcji
  position += by;
  start();
}

const toggle = () => audio.paused ? audio.play().catch(() => {}) : audio.pause();

// płyta w kolekcji, która właśnie gra, wysuwa się i kręci
function markPlaying() {
  for (const card of document.querySelectorAll(".card")) {
    const now = current()?.albumId === card.dataset.album;
    card.classList.toggle("now", now);
    card.classList.toggle("spinning", now && !audio.paused);
  }
  $("radio-now").disabled = !current()?.video;
  for (const row of document.querySelectorAll("#tracks label, #radio-tracks li")) {
    row.classList.toggle("now", !!row.dataset.video && current()?.video === row.dataset.video);
  }
}

const clock = seconds => Number.isFinite(seconds)
  ? Math.floor(seconds / 60) + ":" + String(Math.floor(seconds % 60)).padStart(2, "0") : "0:00";

function showState() {
  $("play").classList.toggle("playing", !audio.paused);
  $("play").setAttribute("aria-label", audio.paused ? "Odtwórz" : "Wstrzymaj");
  markPlaying();
}

function showTime() {
  $("elapsed").textContent = clock(audio.currentTime);
  $("length").textContent = clock(audio.duration);
  $("seek").value = audio.duration ? audio.currentTime / audio.duration * 1000 : 0;
}

$("play").addEventListener("click", toggle);
$("prev").addEventListener("click", () => step(-1));
$("next").addEventListener("click", () => step(1));
$("shuffle").addEventListener("click", () => {
  shuffled = !shuffled;
  $("shuffle").setAttribute("aria-pressed", shuffled);
  if (current()) arrange(source, source.indexOf(current()));  // bieżący utwór gra dalej
});
$("seek").addEventListener("input", () => {
  if (audio.duration) audio.currentTime = $("seek").value / 1000 * audio.duration;
});
$("volume").addEventListener("input", () => audio.volume = $("volume").value);

audio.addEventListener("play", showState);
audio.addEventListener("pause", showState);
audio.addEventListener("timeupdate", showTime);
audio.addEventListener("durationchange", showTime);
audio.addEventListener("ended", () => step(1));
audio.addEventListener("playing", () => { if (current()) $("now-artist").textContent = current().subtitle; });
audio.addEventListener("error", () => {
  $("message").textContent = "Nie można odtworzyć: " + (current()?.title || "");
  if (current()) $("now-artist").textContent = current().subtitle;
});

if ("mediaSession" in navigator) {
  const actions = {play: toggle, pause: toggle, previoustrack: () => step(-1), nexttrack: () => step(1),
    seekto: event => audio.currentTime = event.seekTime};
  for (const [name, action] of Object.entries(actions)) navigator.mediaSession.setActionHandler(name, action);
}
