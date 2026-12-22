// Odtwarzacz: kolejka całej kolekcji, pasek na dole, sterowanie z ekranu blokady.
const audio = $("audio");
let queue = [], position = -1, shuffled = false;

const current = () => queue[position];
const inOrder = () => albums.flatMap(album => album.tracks.map(track => ({...track, album})));

function mix(list) {
  for (let i = list.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [list[i], list[j]] = [list[j], list[i]];
  }
  return list;
}

// kolejka zaczynająca się od wybranego utworu: po kolei z kolekcji albo losowo
function arrange(trackId) {
  const all = inOrder();
  const start = Math.max(all.findIndex(track => track.id === trackId), 0);
  queue = shuffled ? [all[start], ...mix(all.filter((_, i) => i !== start))] : all;
  position = shuffled ? 0 : start;
}

const artistAndAlbum = album => album.title === "Singles" ? album.artist : album.artist + ", " + album.title;

function start() {
  const track = current();
  audio.src = "/track/" + track.id;
  audio.play().catch(() => {});  // błąd pliku zgłasza zdarzenie "error"
  $("player").hidden = false;
  document.body.classList.add("has-player");
  $("now-title").textContent = track.title;
  $("now-artist").textContent = artistAndAlbum(track.album);
  $("now-art").replaceChildren(sleeve(track.album));
  if ("mediaSession" in navigator) {
    navigator.mediaSession.metadata = new MediaMetadata({
      title: track.title, artist: track.album.artist, album: track.album.title,
      artwork: track.album.cover ? [{src: "/cover/" + track.album.id}] : []});
  }
  markPlaying();
}

function play(trackId) {
  arrange(trackId);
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
    const now = current()?.album.id === card.dataset.album;
    card.classList.toggle("now", now);
    card.classList.toggle("spinning", now && !audio.paused);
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
  if (current()) arrange(current().id);  // bieżący utwór gra dalej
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
audio.addEventListener("error", () => $("message").textContent = "Nie można odtworzyć tego pliku w tej przeglądarce.");

if ("mediaSession" in navigator) {
  const actions = {play: toggle, pause: toggle, previoustrack: () => step(-1), nexttrack: () => step(1),
    seekto: event => audio.currentTime = event.seekTime};
  for (const [name, action] of Object.entries(actions)) navigator.mediaSession.setActionHandler(name, action);
}
