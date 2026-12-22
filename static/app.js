const LABELS = {queued: "w kolejce", running: "pobieranie", done: "gotowe", error: "błąd"};
const OFFLINE = "Brak połączenia z serwerem.";
const $ = id => document.getElementById(id);

function element(tag, text = "", className = "") {
  const el = document.createElement(tag);
  el.textContent = text;  // tytuły z YouTube i tagi nigdy jako HTML
  if (className) el.className = className;
  return el;
}

const plural = new Intl.PluralRules("pl");
function count(n, one, few, many) {
  return n + " " + ({one, few, many}[plural.select(n)] || many);
}

async function api(path, options) {
  let res;
  try {
    res = await fetch(path, options);
  } catch {
    throw new Error(OFFLINE);
  }
  const data = await res.json();
  if (!res.ok) throw new Error(data.detail);
  return data;
}

const postJobs = body => api("/jobs", {method: "POST",
  headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});

// widoki
const VIEWS = ["kolekcja", "pobieranie", "playlisty", "radio", "ustawienia"];
function show() {
  const current = VIEWS.includes(location.hash.slice(1)) ? location.hash.slice(1) : VIEWS[0];
  for (const view of VIEWS) $(view).hidden = view !== current;
  for (const link of document.querySelectorAll(".side a")) {
    if (link.hash === "#" + current) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  scrollTo(0, 0);
}
addEventListener("hashchange", show);

// kolekcja
let albums = [];

function hue(text) {
  let value = 0;
  for (const char of text) value = (value * 31 + char.codePointAt(0)) % 360;
  return value;
}

// "Singles" nic nie mówi, więc przy jednym utworze płytę nazywa jego tytuł
const nameOf = album => album.title === "Singles" && album.tracks.length === 1 ? album.tracks[0].title : album.title;

function sleeve(album) {
  const box = element("span", "", "sleeve");
  box.style.setProperty("--hue", hue(album.artist + album.title));
  let art;
  if (album.cover) {
    art = element("img", "", "art");
    art.src = "/cover/" + album.id;
    art.alt = "";
    art.loading = "lazy";
  } else {
    art = element("span", nameOf(album), "art blank");
  }
  box.append(element("span", "", "disc"), art);
  return box;
}

function openAlbum(album) {
  $("album-art").replaceChildren(sleeve(album));
  $("album-title").textContent = nameOf(album);
  $("album-artist").textContent = album.artist;
  $("album-tracks").replaceChildren(...album.tracks.map(track => {
    const button = element("button", track.title, "track");
    button.type = "button";
    button.addEventListener("click", () => { $("album").close(); play(track.id); });
    const li = element("li");
    li.append(button);
    if (track.video) li.append(radioButton(track.video, track.title, () => $("album").close()));
    return li;
  }));
  $("album").showModal();
}

function radioButton(video, title, before) {
  const button = element("button", "Radio", "tracklist");
  button.type = "button";
  button.setAttribute("aria-label", "Radio od utworu: " + title);
  button.addEventListener("click", () => { before?.(); startRadio({seed: video}); });
  return button;
}

function renderAlbums() {
  const query = $("search").value.trim().toLocaleLowerCase("pl");
  const found = albums.filter(a => [a.title, a.artist, ...a.tracks.map(t => t.title)]
    .some(text => text.toLocaleLowerCase("pl").includes(query)));
  $("albums").replaceChildren(...found.map(album => {
    const card = element("button", "", "card");
    card.type = "button";
    card.append(sleeve(album), element("strong", nameOf(album)), element("span", album.artist, "muted"));
    card.dataset.album = album.id;
    card.addEventListener("click", () => play(album.tracks[0].id));
    const li = element("li");
    li.append(card);
    if (album.tracks.length > 1) {
      const list = element("button", count(album.tracks.length, "utwór", "utwory", "utworów"), "tracklist");
      list.type = "button";
      list.addEventListener("click", () => openAlbum(album));
      li.append(list);
    } else if (album.tracks[0].video) {
      li.append(radioButton(album.tracks[0].video, album.tracks[0].title));
    }
    return li;
  }));
  markPlaying();
  $("empty").hidden = found.length > 0;
  $("empty").textContent = albums.length
    ? "Nic nie pasuje do „" + $("search").value.trim() + "”."
    : "Półka jest pusta. Wklej link z YouTube powyżej, a pierwszy album pojawi się tutaj.";
}

async function loadLibrary() {
  try {
    albums = await api("/library");
  } catch (error) {
    $("message").textContent = "Nie udało się wczytać kolekcji. " + error.message;
    return;
  }
  const tracks = albums.reduce((sum, a) => sum + a.tracks.length, 0);
  $("stats").textContent = count(albums.length, "album", "albumy", "albumów") + ", "
    + count(tracks, "utwór", "utwory", "utworów");
  renderAlbums();
}
$("search").addEventListener("input", renderAlbums);
$("album").addEventListener("click", event => { if (event.target === $("album")) $("album").close(); });

// pobieranie
let finished = null;

function statusOf(job) {
  if (job.status !== "running") return LABELS[job.status];
  if (job.progress === 100) return "przetwarzanie";
  return job.progress === null ? LABELS.running : LABELS.running + " " + Math.round(job.progress) + "%";
}

function progressBar(job) {
  const bar = element("progress");
  bar.max = 100;
  if (job.progress !== null) bar.value = job.progress;
  return bar;
}

function renderJobs(jobs) {
  $("jobs").replaceChildren(...jobs.map(job => {
    const li = element("li");
    const head = element("div", "", "job-head");
    head.append(element("span", job.title || job.url), element("span", statusOf(job), job.status));
    li.append(head);
    if (job.status === "running") li.append(progressBar(job));
    if (job.error) li.append(element("div", job.error, "error"));
    return li;
  }));
  $("no-jobs").hidden = jobs.length > 0;

  const active = jobs.filter(job => job.status === "running" || job.status === "queued");
  $("badge").hidden = !active.length;
  $("badge").textContent = active.length;
  const now = active.find(job => job.status === "running") || active[0];
  $("dock").hidden = !now;
  if (now) {
    $("dock-title").textContent = now.title || now.url;
    const waiting = active.length - 1;
    $("dock-status").textContent = statusOf(now) + (waiting ? ", w kolejce jeszcze " + waiting : "");
    if (now.progress === null) $("dock-bar").removeAttribute("value");
    else $("dock-bar").value = now.progress;
  }

  const done = jobs.filter(job => job.status === "done").map(job => job.id).join();
  if (finished !== null && done !== finished) loadLibrary();  // nowy utwór na półce
  finished = done;
}

$("form").addEventListener("submit", async event => {
  event.preventDefault();
  $("message").textContent = "";
  const urls = $("urls").value.split("\n").map(line => line.trim()).filter(Boolean);
  if (!urls.length) return;
  try {
    await postJobs({urls});
    $("urls").value = "";
    $("urls").rows = 1;
    $("message").textContent = "Dodano do kolejki: " + urls.length;
  } catch (error) {
    $("message").textContent = error.message;
  }
});
$("urls").addEventListener("keydown", event => {
  if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); $("form").requestSubmit(); }
});
$("urls").addEventListener("input", () => $("urls").rows = Math.min($("urls").value.split("\n").length, 5));

// playlisty
let playlist = null;
const boxes = () => [...$("tracks").querySelectorAll("input")];

$("playlist-form").addEventListener("submit", async event => {
  event.preventDefault();
  $("playlist").hidden = true;
  $("playlist-message").textContent = "Wczytuję…";
  try {
    const data = await api("/playlist?url=" + encodeURIComponent($("playlist-url").value.trim()));
    playlist = data.title;
    $("playlist-title").textContent = data.title + " (" + data.entries.length + ")";
    $("tracks").replaceChildren(...data.entries.map((entry, index) => {
      const label = element("label");
      const box = element("input");
      box.type = "checkbox";
      box.value = entry.url;
      const art = element("img", "", "thumb");
      art.alt = "";
      art.loading = "lazy";
      art.referrerPolicy = "no-referrer";  // YouTube nie dowie się, skąd pochodzi zapytanie
      if (entry.thumb) art.src = entry.thumb;
      const listen = element("button", "▶", "listen");
      listen.type = "button";  // przycisk wewnątrz label nie przełącza zaznaczenia
      listen.setAttribute("aria-label", "Odtwórz: " + entry.title);
      listen.disabled = !entry.id;
      listen.addEventListener("click", () => playPlaylist(data.entries, index, data.title));
      label.dataset.video = entry.id || "";
      label.append(box, art, listen, element("span", entry.title));
      if (entry.id) label.append(radioButton(entry.id, entry.title));
      return label;
    }));
    $("all").checked = false;
    $("playlist").hidden = false;
    $("playlist-message").textContent = "";
    markPlaying();
  } catch (error) {
    $("playlist-message").textContent = error.message;
  }
});

$("my-playlists").addEventListener("click", async () => {
  $("playlist-message").textContent = "Wczytuję…";
  try {
    const data = await api("/playlists");
    $("mine").replaceChildren(new Option("wybierz playlistę…", ""), ...data.map(p => new Option(p.title, p.url)));
    $("mine").hidden = false;
    $("playlist-message").textContent = "";
  } catch (error) {
    $("playlist-message").textContent = error.message;
  }
});

$("mine").addEventListener("change", () => {
  if (!$("mine").value) return;
  $("playlist-url").value = $("mine").value;
  $("playlist-form").requestSubmit();
});

$("all").addEventListener("change", () => boxes().forEach(box => box.checked = $("all").checked));

$("download-selected").addEventListener("click", async () => {
  const urls = boxes().filter(box => box.checked).map(box => box.value);
  if (!urls.length) { $("playlist-message").textContent = "Zaznacz utwory."; return; }
  try {
    await postJobs({urls, album: playlist});
    $("playlist-message").textContent = "Dodano do kolejki: " + urls.length;
    boxes().forEach(box => box.checked = false);
    $("all").checked = false;
  } catch (error) {
    $("playlist-message").textContent = error.message;
  }
});

// ustawienia i konto
const LOGIN = {
  ok: b => "Zalogowano na YouTube w przeglądarce " + b + ".",
  logged_out: b => "Nie jesteś zalogowany na YouTube. Otwórz " + b + ", zaloguj się na youtube.com i sprawdź ponownie w Ustawieniach.",
  no_browser: b => "Nie znaleziono przeglądarki " + b + ". Zainstaluj ją i zaloguj się w niej na youtube.com.",
  off: () => "Logowanie wyłączone: playlisty z konta są niedostępne.",
};

async function checkLogin() {
  $("account-status").textContent = "Sprawdzam logowanie…";
  let text, ok = false;
  try {
    const data = await api("/login");
    const name = data.browser ? data.browser[0].toUpperCase() + data.browser.slice(1) : "";
    text = LOGIN[data.status](name);
    ok = data.status === "ok";
  } catch (error) {
    text = "Nie udało się sprawdzić logowania. " + error.message;
  }
  $("account-status").textContent = $("login").textContent = text;
  $("login").hidden = ok || guided;  // problem widać w każdym widoku
}
$("check-login").addEventListener("click", checkLogin);

// Windows: aplikacja sama pilnuje Firefoxa i logowania, strona pokazuje, na czym stoi
const ACCOUNT = {
  checking: ["Sprawdzam Firefoxa i logowanie do YouTube…"],
  installing: ["Instaluję Firefoxa. Jeśli Windows zapyta o zgodę, wybierz „Tak”."],
  waiting: ["Zaloguj się na YouTube w oknie Firefoxa, a potem zamknij Firefoxa."],
  logged_out: ["Nie jesteś zalogowany na YouTube.", "Zaloguj w Firefoxie"],
  missing: ["Do logowania na YouTube potrzebny jest Firefox.", "Zainstaluj i zaloguj"],
  install_failed: ["Nie udało się zainstalować Firefoxa. Zainstaluj go ze strony, która się otworzyła.", "Spróbuj ponownie"],
};
let guided = false, accountState = null;

async function watchAccount() {
  let state;
  try {
    state = (await api("/account")).state;
  } catch {
    setTimeout(watchAccount, 5000);
    return;
  }
  if (state === "off") return;
  guided = true;
  const [text, action] = ACCOUNT[state] || [""];
  $("account").hidden = state === "ok";
  $("account-text").textContent = text;
  $("connect").hidden = !action;
  $("connect").textContent = action || "";
  if (state !== accountState && state === "ok") checkLogin();  // odśwież stan w Ustawieniach
  if (state !== accountState) $("login").hidden = true;
  accountState = state;
  setTimeout(watchAccount, state === "ok" ? 30000 : 2000);
}

$("connect").addEventListener("click", async () => {
  $("connect").hidden = true;
  try {
    await fetch("/account", {method: "POST"});
  } catch {
    $("message").textContent = OFFLINE;
  }
});

$("settings-form").addEventListener("submit", async event => {
  event.preventDefault();
  try {
    const data = await api("/settings", {method: "PUT", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({library: $("library").value})});
    $("library").value = data.library;
    $("settings-message").textContent = "Zapisano.";
    loadLibrary();  // kolekcja z nowego folderu
  } catch (error) {
    $("settings-message").textContent = error.message;
  }
});

$("update").addEventListener("click", async () => {
  try {
    const res = await fetch("/update", {method: "POST"});
    $("update-message").textContent = res.ok
      ? "Zakończ aplikację z menu ikony i uruchom ponownie." : "Błąd " + res.status;
  } catch {
    $("update-message").textContent = OFFLINE;
  }
});

api("/settings").then(data => $("library").value = data.library).catch(() => {});
api("/version").then(data => {
  $("version").textContent = data.yt_dlp;
  $("app-version").textContent = "yt-audio " + data.app + " z " + data.date.split("-").reverse().join(".");
}).catch(() => {});
checkLogin();
watchAccount();

show();
// po wczytaniu wszystkich skryptów, bo lista korzysta z odtwarzacza
addEventListener("DOMContentLoaded", loadLibrary);
new EventSource("/events").onmessage = event => renderJobs(JSON.parse(event.data));
