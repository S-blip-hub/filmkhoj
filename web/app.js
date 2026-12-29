import { Engine, SemanticIndex, terms } from "./engine.js";
import { loadEncoder } from "./model.js";

const $ = (s, root = document) => root.querySelector(s);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const COMMONS = "https://upload.wikimedia.org/wikipedia/commons/transcoded/";
const PLANS = [
  { key: "free", name: "Free", month: 0, height: 240, lists: 10, perks: ["Every search, with no limit", "Open films at 240p", "10 films in each list"] },
  { key: "plus", name: "Plus", month: 149, height: 480, lists: 100, perks: ["Open films at 480p", "100 films in each list", "Cancel any time and get unused days back"] },
  { key: "max", name: "Max", month: 299, height: 1080, lists: 1000, perks: ["Open films in full HD, 1080p", "1,000 films in each list", "Cancel any time and get unused days back"] },
];
const HUE = { Horror: 350, Thriller: 12, Crime: 24, Action: 16, War: 95, Western: 32, Comedy: 42, Musical: 312, Romance: 334, Drama: 262, Fantasy: 282, "Science Fiction": 214, Animation: 192, Adventure: 146, Mystery: 236, Sports: 126, Family: 176, Superhero: 224, Biopic: 252, Historical: 48 };
const START = ["Inception", "The Lion King", "Jaws", "Knives Out", "WALL-E", "The Dark Knight", "Titanic", "Coco", "Alien", "Groundhog Day", "Rocky", "Get Out", "Ratatouille", "The Matrix", "Hidden Figures", "Home Alone", "Whiplash", "Jurassic Park"];

let engine, films, encoder = null, loading = null, run = 0;

// The saved account. This public page has no server, so everything stays in this browser.
const fresh = { name: "", plan: "free", ends: null, later: [], favourite: [], history: [], stars: {} };
let me = fresh;
try { me = { ...fresh, ...JSON.parse(localStorage.getItem("filmkhoj") || "{}") }; } catch { /* private window */ }
const save = () => { try { localStorage.setItem("filmkhoj", JSON.stringify(me)); } catch { /* keeps working for this visit */ } };
const plan = () => PLANS.find((p) => p.key === me.plan);
const toast = (text) => { const t = $("#toast"); t.textContent = text; t.classList.add("on"); clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.remove("on"), 3200); };

function poster(f, wide = false) {
  const hue = HUE[f.genres.find((g) => HUE[g] !== undefined)] ?? 200, long = Math.max(...f.title.split(/\s+/).map((w) => w.length)), n = f.title.length;
  const size = Math.min(wide ? 2.5 : 3.2, (wide ? 21.5 : 21) / Math.max(6, long), n > 44 ? 1.6 : n > 28 ? 2 : 3.2);
  return `<span class="poster" style="--h:${hue};--tilt:${(f.id % 7) * 4 - 12}deg;--size:${size.toFixed(2)}rem"><b>${esc(f.title)}</b><span>${f.year}${wide ? ` · ${f.open.minutes} min` : ""}</span>${wide ? '<span class="live">Play</span>' : ""}</span>`;
}
const tile = (f, wide) => `<button class="tile" type="button" data-film="${f.id}" aria-label="${esc(f.title)}, ${f.year}">${poster(f, wide)}</button>`;
const shelf = (title, list, wide) => list.length ? `<section class="shelf"><h2>${title}</h2><div class="${wide ? "strip" : "grid"}">${list.map((f) => tile(f, wide)).join("")}</div></section>` : "";

function home() {
  const pick = (g, n) => films.filter((f) => f.genres.includes(g) && f.year > 1975 && f.plot.length > 560).sort((a, b) => ((a.id * 7919) % 997) - ((b.id * 7919) % 997)).slice(0, n);
  $("#view").innerHTML = shelf("Play now", films.filter((f) => f.open), true)
    + shelf("Start with these", START.map((t) => films.filter((f) => f.title === t).at(-1)).filter(Boolean))
    + shelf("Science fiction", pick("Science Fiction", 6)) + shelf("Crime", pick("Crime", 6));
}

const WHY = { title: () => "Title match", typo: (h) => `Spelling fixed: ${esc(h.matched)}`, cast: (h) => `Stars ${esc(h.matched)}`, series: () => "From the same series", similar: () => "Similar story", both: () => "Matches the story and the words", meaning: () => "Matches the story", words: () => "Matches the words" };

function show(query, hits, note) {
  $("#view").innerHTML = hits.length
    ? `<p class="count">${note}</p><ol class="results">${hits.map((h) => { const f = engine.films.get(h.id); return `<li><button class="hit" type="button" data-film="${f.id}">${poster(f)}<span><h3>${esc(f.title)} <small>${f.year}</small></h3><span class="why">${WHY[h.why](h)}</span><p>${esc(plotLine(f, query))}</p></span></button></li>`; }).join("")}</ol>`
    : `<p class="count">Nothing matches “${esc(query)}”. Try fewer words, or describe what happens in the film.</p>`;
}
// Show the sentence that has most in common with what was typed.
function plotLine(f, query) {
  const want = new Set(terms(query)), parts = f.plot.split(/(?<=[.!?])\s+(?=[A-Z"“])/);
  const score = (s) => terms(s).filter((t) => want.has(t)).length + (/\b(follows|tells|plot|must|centers|focuses|in which|set in)\b/i.test(s) ? 0.5 : 0) - (/\b(directed|produced|released|grossed|box office|awards?)\b/i.test(s) ? 0.9 : 0);
  return parts.reduce((a, b) => (score(b) > score(a) ? b : a), parts[0]);
}

function loadModel() {
  if (loading) return loading;
  const total = 29.3e6; let got = 0;
  const tick = (n) => { got += n; $("#progress").value = (100 * got) / total; $("#loadtext").textContent = `Getting story search ready: ${Math.round(got / 1e6)} of 29 MB. This happens once.`; };
  $("#loading").hidden = false; tick(0);
  const binary = async (name) => { const b = await (await fetch(`data/${name}.bin`)).arrayBuffer(); tick(b.byteLength); return b; };
  loading = Promise.all([binary("stories"), binary("sentences-1"), binary("sentences-2"), binary("owners"), loadEncoder(tick)]).then(([s, t1, t2, o, enc]) => {
    const t = new Int8Array(t1.byteLength + t2.byteLength); t.set(new Int8Array(t1)); t.set(new Int8Array(t2), t1.byteLength);
    engine.semantic = new SemanticIndex(films.map((f) => f.id), new Int8Array(s), t, new Uint16Array(o)); encoder = enc;
  }).catch((e) => { loading = null; console.error(e); throw e; }).finally(() => { $("#loading").hidden = true; });
  return loading;
}

async function search(query) {
  const mine = ++run; $("#find").classList.add("small"); $("#q").value = query; closeSuggest();
  const label = (n, extra = "") => `${n} film${n === 1 ? "" : "s"} for “${esc(query)}”${extra}`;
  const known = engine.sure(query)[0], quick = engine.search(query);
  if (known && encoder === null) { show(query, quick, label(quick.length)); return; }
  if (!encoder) show(query, quick, label(quick.length, ". Showing word matches while story search loads."));
  try {
    if (!encoder) await loadModel();
    const vector = await encoder(query);
    if (mine === run) { const hits = engine.search(query, vector); show(query, hits, label(hits.length)); }
  } catch { if (mine === run) show(query, quick, label(quick.length, ". Story search could not load, so these match the words only.")); }
}

// Autocomplete
let options = [], active = -1;
const closeSuggest = () => { $("#suggest").hidden = true; $("#q").setAttribute("aria-expanded", "false"); $("#q").removeAttribute("aria-activedescendant"); active = -1; };
function suggest() {
  options = engine ? engine.suggester.find($("#q").value) : [];
  if (!options.length) return closeSuggest();
  $("#suggest").innerHTML = options.map((o, i) => `<li role="option" id="s${i}" data-i="${i}" aria-selected="${i === active}"><span>${esc(o.text)}</span><small>${o.kind === "film" ? o.year : "Actor"}</small></li>`).join("");
  $("#suggest").hidden = false; $("#q").setAttribute("aria-expanded", "true");
}
const choose = (o) => { closeSuggest(); if (o.kind === "film") openFilm(o.id); else go(o.text); };
$("#q").addEventListener("input", () => { active = -1; suggest(); });
$("#q").addEventListener("keydown", (e) => {
  if ($("#suggest").hidden) return;
  if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); active = (active + (e.key === "ArrowDown" ? 1 : -1) + options.length + 1) % (options.length + 1); if (active === options.length) active = -1; suggest(); active >= 0 && $("#q").setAttribute("aria-activedescendant", "s" + active); }
  else if (e.key === "Escape") closeSuggest();
  else if (e.key === "Enter" && active >= 0) { e.preventDefault(); choose(options[active]); }
});
$("#q").addEventListener("blur", () => setTimeout(closeSuggest, 150));
$("#suggest").addEventListener("mousedown", (e) => { const li = e.target.closest("li"); if (li) { e.preventDefault(); choose(options[li.dataset.i]); } });
$("#form").addEventListener("submit", (e) => { e.preventDefault(); const q = $("#q").value.trim(); if (q) go(q); });
$(".tries").addEventListener("click", (e) => { if (e.target.matches("button")) go(e.target.textContent); });

// Film page
async function openFilm(id) {
  const f = engine.films.get(id), d = $("#film"), on = (k) => me[k].includes(id);
  d.innerHTML = `<div class="inside"><div class="top"><h2 id="film-title">${esc(f.title)}</h2><button class="x" type="button" data-close aria-label="Close">×</button></div>
    <p class="facts">${f.year} · ${f.genres.map(esc).join(", ")}${f.open ? ` · ${f.open.minutes} min · ${esc(f.open.licence)}` : ""}</p>
    <div id="stage">${f.open ? '<button class="solid" type="button" data-play>Play film</button>' : ""}</div>
    <p class="story">${esc(f.plot)}</p>
    <p class="cast">With ${f.cast.map((c) => `<button type="button" data-actor="${esc(c)}">${esc(c)}</button>`).join(", ")}</p>
    <div class="row"><button class="ghost" type="button" data-list="later" aria-pressed="${on("later")}">Watch later</button><button class="ghost" type="button" data-list="favourite" aria-pressed="${on("favourite")}">Favourite</button>
      <span class="stars" role="group" aria-label="Your rating">${[1, 2, 3, 4, 5].map((n) => `<button type="button" data-star="${n}" class="${n <= (me.stars[id] || 0) ? "on" : ""}" aria-label="${n} star${n > 1 ? "s" : ""}">★</button>`).join("")}</span>
      <a href="https://en.wikipedia.org/wiki/${encodeURIComponent(f.wiki).replace(/%2F/g, "/")}" target="_blank" rel="noopener">Read on Wikipedia</a></div>
    <div id="similar"></div></div>`;
  d.dataset.id = id; if (!d.open) d.showModal(); d.scrollTop = 0;
  if (engine.semantic) $("#similar").innerHTML = shelf("Similar stories", engine.semantic.similar(id, 4).map(([i]) => engine.films.get(i)));
}
function play(f, height = plan().height, from = 0) {
  const name = f.open.file.split("/").pop(), src = `${COMMONS}${f.open.file.slice(0, -name.length)}${encodeURIComponent(name)}/${encodeURIComponent(name)}.${height}p.vp9.webm`;
  $("#stage").innerHTML = `<video controls autoplay playsinline src="${src}"></video><p class="quality"><span>Playing at ${height}p on the ${plan().name} plan.</span>${[240, 480, 1080].filter((h) => h <= plan().height && h !== height).map((h) => `<button class="ghost" type="button" data-height="${h}">${h}p</button>`).join("")}${me.plan !== "max" ? '<a href="#/plans" data-close>Get a sharper picture</a>' : ""}</p>`;
  const v = $("#stage video"); v.addEventListener("loadedmetadata", () => { v.currentTime = from; }, { once: true });
  v.addEventListener("error", () => { $(".quality").textContent = "The film could not load from Wikimedia Commons. Check your connection and press play again."; });
  me.history = [f.id, ...me.history.filter((x) => x !== f.id)].slice(0, 50); save();
}
$("#film").addEventListener("click", (e) => {
  const d = $("#film"), id = +d.dataset.id, f = engine.films.get(id), t = e.target;
  if (t === d || t.closest("[data-close]")) return d.close();
  if (t.dataset.play !== undefined) return play(f);
  if (t.dataset.height) return play(f, +t.dataset.height, $("#stage video").currentTime);
  if (t.dataset.actor) { d.close(); return go(t.dataset.actor); }
  if (t.dataset.star) { const n = +t.dataset.star; me.stars[id] = me.stars[id] === n ? 0 : n; save(); d.querySelectorAll("[data-star]").forEach((b) => b.classList.toggle("on", +b.dataset.star <= me.stars[id])); return; }
  const kind = t.dataset.list;
  if (kind) {
    const has = me[kind].includes(id);
    if (!has && me[kind].length >= plan().lists) return toast(`The ${plan().name} plan keeps ${plan().lists} films in a list. Remove one or move up a plan.`);
    me[kind] = has ? me[kind].filter((x) => x !== id) : [id, ...me[kind]]; save(); t.setAttribute("aria-pressed", String(!has));
    toast(has ? "Removed from your list." : kind === "later" ? "Saved to Watch later." : "Added to Favourites.");
  }
});
$("#film").addEventListener("close", () => { $("#stage")?.replaceChildren(); if (location.hash === "#/list") list(); });

// My list and plans
function list() {
  const get = (k) => me[k].map((id) => engine.films.get(id)).filter(Boolean);
  const html = shelf("Watch later", get("later")) + shelf("Favourites", get("favourite")) + shelf("Watched", get("history"));
  $("#view").innerHTML = html || '<div class="page"><h2>Your list is empty</h2><p>Open any film and press Watch later or Favourite. It will be kept here, in this browser.</p></div>';
}
function plans() {
  $("#view").innerHTML = `<div class="page"><h2>Plans</h2><p>This is a working demo in test mode. You can go through the whole checkout, and no card or money is involved.</p><div class="plans">${PLANS.map((p) => `
    <article class="plan ${p.key === me.plan ? "mine" : ""}"><h3>${p.name}</h3><p class="cost">${p.month ? `₹${p.month} a month` : "₹0"}</p><ul>${p.perks.map((x) => `<li>${x}</li>`).join("")}</ul>
    ${p.key === me.plan ? (p.month ? '<button class="ghost" type="button" data-cancel>Cancel plan</button>' : "<strong>Your plan</strong>") : p.month ? `<button class="solid" type="button" data-buy="${p.key}">Choose ${p.name}</button>` : ""}</article>`).join("")}</div></div>`;
}
const ask = (html) => { $("#ask").innerHTML = `<div class="inside">${html}</div>`; if (!$("#ask").open) $("#ask").showModal(); };
function checkout(key) {
  const p = PLANS.find((x) => x.key === key), order = "order_" + [...crypto.getRandomValues(new Uint8Array(6))].map((b) => b.toString(16).padStart(2, "0")).join("");
  ask(`<div class="top"><h2 id="ask-title">Test checkout</h2><button class="x" type="button" data-close aria-label="Close">×</button></div><p>${p.name}, one month: <strong>₹${p.month}</strong></p><p class="facts">${order}. Test mode: nothing is charged.</p><button class="solid" type="button" data-pay="${key}">Pay in test mode</button>`);
}
$("#view").addEventListener("click", (e) => {
  const film = e.target.closest("[data-film]"); if (film) return openFilm(+film.dataset.film);
  if (e.target.dataset.buy) return checkout(e.target.dataset.buy);
  if (e.target.dataset.cancel !== undefined) {
    const left = Math.max(0, new Date(me.ends) - Date.now()) / (30 * 864e5), back = Math.floor(plan().month * Math.min(1, left));
    me.plan = "free"; me.ends = null; save(); plans(); toast(`Plan cancelled. ₹${back} would be refunded for the unused days.`);
  }
});
$("#ask").addEventListener("click", (e) => {
  if (e.target === $("#ask") || e.target.closest("[data-close]")) return $("#ask").close();
  if (e.target.dataset.pay) { me.plan = e.target.dataset.pay; me.ends = new Date(Date.now() + 30 * 864e5).toISOString(); save(); $("#ask").close(); plans(); toast(`You are on ${plan().name} until ${new Date(me.ends).toLocaleDateString("en-IN", { day: "numeric", month: "long" })}.`); }
  if (e.target.dataset.out !== undefined) { me = { ...fresh, later: [], favourite: [], history: [], stars: {} }; save(); account(); $("#ask").close(); route(); toast("Signed out. This browser no longer keeps your list."); }
});
$("#ask").addEventListener("submit", (e) => { e.preventDefault(); const n = $("#name").value.trim(); if (!n) return; me.name = n; save(); account(); $("#ask").close(); toast(`Welcome, ${n}.`); });
const account = () => { $("#account").textContent = me.name || "Sign in"; };
$("#account").addEventListener("click", () => ask(`<div class="top"><h2 id="ask-title">${me.name ? esc(me.name) : "Sign in"}</h2><button class="x" type="button" data-close aria-label="Close">×</button></div>` + (me.name
  ? `<p>${plan().name} plan. ${me.later.length} to watch later, ${me.favourite.length} favourites.</p><button class="ghost" type="button" data-out>Sign out</button>`
  : `<form><p>This public demo needs only a name. Your list stays in this browser. The full service, with real accounts, is in the code.</p><label class="field">Your name<input id="name" maxlength="40" autocomplete="given-name" required></label><button class="solid">Continue</button></form>`)));

// Pages live in the address, so Back and shared links work.
const go = (q) => { location.hash = "#/search/" + encodeURIComponent(q); };
function route() {
  const [, page = "", rest = ""] = location.hash.split("/");
  document.querySelectorAll(".bar nav a").forEach((a) => a.toggleAttribute("aria-current", a.getAttribute("href") === (location.hash || "#/")));
  $("#find").classList.toggle("small", page !== ""); $("#find").hidden = page === "plans" || page === "list";
  if (page === "search") return search(decodeURIComponent(rest));
  run++; if (page === "plans") plans(); else if (page === "list") list(); else { $("#q").value = ""; home(); }
}
if (me.ends && new Date(me.ends) < new Date()) { me.plan = "free"; me.ends = null; save(); }
account();
try {
  const zipped = await fetch("data/films.json.gz");
  const raw = await new Response(zipped.body.pipeThrough(new DecompressionStream("gzip"))).json();
  films = raw.films.map(([id, title, year, g, cast, plot, wiki, open]) => ({ id, title, year, genres: g.map((n) => raw.genres[n]), cast, plot, wiki, open: open || null }));
  engine = new Engine(films);
  addEventListener("hashchange", () => { $("#film").open && $("#film").close(); route(); scrollTo(0, 0); }); route();
} catch (e) { console.error(e); $("#view").innerHTML = '<p class="count">The film list could not load. Refresh the page to try again.</p>'; }
