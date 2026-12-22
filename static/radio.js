// Radio: lista podobnych utworów (od utworu albo z profilu), która sama się przedłuża.
let station = [], stationTitle = "", asked = 0, extending = false;

const onAir = () => station.length > 0 && source === station;
const owned = video => albums.some(album => album.tracks.some(track => track.video === video));

function radioItem(entry) {
  const item = fromPlaylist(entry, "Radio");
  if (item.streamed) item.subtitle = "Z radia";
  item.entry = entry;
  return item;
}

function renderRadio() {
  $("radio-title").textContent = stationTitle;
  $("radio-tracks").replaceChildren(...station.map((item, index) => {
    const li = element("li");
    li.dataset.video = item.video;
    const listen = element("button", "▶", "listen");
    listen.type = "button";
    listen.setAttribute("aria-label", "Odtwórz: " + item.title);
    listen.addEventListener("click", () => { arrange(station, index); start(); });
    const art = element("img", "", "thumb");
    art.alt = "";
    art.loading = "lazy";
    art.referrerPolicy = "no-referrer";
    art.src = item.entry.thumb;
    const get = element("button", owned(item.video) ? "Na półce" : "Pobierz", "get");
    get.type = "button";
    get.disabled = owned(item.video);
    get.addEventListener("click", async () => {
      get.disabled = true;
      try {
        await postJobs({urls: [item.entry.url]});
        get.textContent = "W kolejce";
      } catch (error) {
        get.disabled = false;
        $("radio-message").textContent = error.message;
      }
    });
    li.append(listen, art, element("span", item.entry.title), get);
    return li;
  }));
  markPlaying();
}

async function startRadio(query) {
  const request = ++asked;
  location.hash = "radio";
  $("radio-message").textContent = "Układam radio…";
  try {
    const data = await api("/radio?" + new URLSearchParams(query));
    if (request !== asked) return;  // w międzyczasie wybrano inne radio
    if (!data.entries.length) throw new Error("YouTube nie zaproponował żadnych utworów.");
    const keep = query.seed && current()?.video === query.seed && !audio.paused ? current() : null;
    const items = data.entries.filter(entry => entry.id !== keep?.video).map(radioItem);
    if (keep) keep.entry = data.entries.find(entry => entry.id === keep.video)
      || {id: keep.video, url: "https://www.youtube.com/watch?v=" + keep.video, title: keep.title,
          thumb: "https://i.ytimg.com/vi/" + keep.video + "/mqdefault.jpg"};
    station = keep ? [keep, ...items] : items;
    stationTitle = data.title;
    shuffled = false;  // radio ma własną kolejność
    $("shuffle").setAttribute("aria-pressed", false);
    arrange(station, 0);
    if (!keep) start();
    renderRadio();
    $("radio-message").textContent = "";
  } catch (error) {
    if (request === asked) $("radio-message").textContent = error.message;
  }
}

async function extendRadio() {
  if (extending || !onAir() || queue.length - position > 3) return;
  extending = true;
  const list = station;
  try {
    const data = await api("/radio?seed=" + list[list.length - 1].video);
    if (list !== station) return;
    const known = new Set(list.map(item => item.video));
    const fresh = data.entries.filter(entry => !known.has(entry.id)).map(radioItem);
    list.push(...fresh);
    if (queue !== list) queue.push(...fresh);  // losowa kolejność to kopia
    renderRadio();
  } catch (error) {
    $("radio-message").textContent = error.message;
  } finally {
    extending = false;
  }
}

audio.addEventListener("playing", () => {
  extendRadio();
  const next = queue[position + 1];  // adres następnego szukany zawczasu
  if (next?.streamed) fetch("/prepare/" + next.video, {method: "POST"}).catch(() => {});
});
// w radiu zepsuty utwór nie zatrzymuje muzyki
audio.addEventListener("error", () => { if (onAir()) step(1); });

for (const button of document.querySelectorAll("[data-radio]")) {
  button.addEventListener("click", () => startRadio({source: button.dataset.radio}));
}
$("radio-now").addEventListener("click", () => { if (current()?.video) startRadio({seed: current().video}); });
