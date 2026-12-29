// The same search as filmkhoj/*.py, written for the browser. tests/test_parity.py checks
// that both give the same answers.

const STOP = new Set("a an and are as at be but by for from has he her his in into is it its of on or she so that the their them they this to was were when where which while who with film movie about".split(" "));
const FIELD_WEIGHT = { title: 4, cast: 2, genres: 2, plot: 1 };
const RRF_K = 30, MEANING_WEIGHT = 3, DIM = 384;

export function fold(text) {
  return text.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase()
    .replace(/&/g, " and ").replace(/['’]/g, "").replace(/[^a-z0-9]+/g, " ").trim();
}
const stem = (w) => {
  for (const [end, put] of [["ies", "y"], ["sses", "ss"], ["ing", ""], ["ed", ""], ["es", "e"], ["s", ""]])
    if (w.endsWith(end) && w.length - end.length >= 3 && !w.endsWith("ss")) return w.slice(0, -end.length) + put;
  return w;
};
export const terms = (text) => fold(text).split(" ").filter((w) => w && !STOP.has(w)).map(stem);
const byText = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

export class Suggester {
  constructor(films) {
    this.entries = [];
    const people = new Map();
    for (const f of films) {
      this.entries.push([f.title, "film", f.id, fold(f.title), f.year]);
      for (const name of f.cast) people.set(name, (people.get(name) || 0) + 1);
    }
    for (const [name, n] of people) if (n >= 2) this.entries.push([name, "actor", null, fold(name), n]);
    this.keys = [];
    this.entries.forEach((e, n) => { const w = e[3].split(" "); for (let i = 0; i < w.length; i++) this.keys.push([w.slice(i).join(" "), n]); });
    this.keys.sort((a, b) => byText(a[0], b[0]) || a[1] - b[1]);
  }
  find(typed, limit = 8) {
    const q = fold(typed);
    if (!q) return [];
    let lo = 0, hi = this.keys.length;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (this.keys[mid][0] < q) lo = mid + 1; else hi = mid; }
    const found = new Set();
    for (; lo < this.keys.length && this.keys[lo][0].startsWith(q); lo++) found.add(this.keys[lo][1]);
    const rank = (n) => {
      const [label, kind, , folded, weight] = this.entries[n];
      const bare = folded.startsWith("the ") ? folded.slice(4) : folded;
      return [+(folded !== q && bare !== q), +!(folded.startsWith(q) || bare.startsWith(q)), +(kind !== "film"), kind === "actor" ? -weight : folded.length, label];
    };
    const ranks = new Map([...found].map((n) => [n, rank(n)]));
    return [...found].sort((a, b) => {
      const x = ranks.get(a), y = ranks.get(b);
      for (let i = 0; i < 4; i++) if (x[i] !== y[i]) return x[i] - y[i];
      return byText(x[4], y[4]) || a - b;
    }).slice(0, limit).map((n) => { const [text, kind, id, , w] = this.entries[n]; return { text, kind, id, year: kind === "film" ? w : null }; });
  }
}

const trigrams = (t) => { const p = `  ${t} `, s = new Set(); for (let i = 0; i < p.length - 2; i++) s.add(p.slice(i, i + 3)); return s; };

export function distance(a, b, cap) {
  if (Math.abs(a.length - b.length) > cap) return cap + 1;
  let before = [], prev = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    const row = [i]; let least = i;
    for (let j = 1; j <= b.length; j++) {
      let v = Math.min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + (a[i - 1] !== b[j - 1] ? 1 : 0));
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) v = Math.min(v, before[j - 2] + 1);
      row.push(v); if (v < least) least = v;
    }
    if (least > cap) return cap + 1;
    before = prev; prev = row;
  }
  return prev[b.length];
}
const allowed = (n) => (n < 4 ? 0 : n < 6 ? 1 : n < 12 ? 2 : 3);

export class FuzzyNames {
  constructor(names) {
    this.names = names.map(([n, id]) => [fold(n), n, id]).filter((x) => x[0]);
    this.index = new Map(); this.size = [];
    this.names.forEach(([f], n) => { const g = trigrams(f); this.size.push(g.size); for (const t of g) { const l = this.index.get(t); l ? l.push(n) : this.index.set(t, [n]); } });
  }
  find(query, limit = 20) {
    const q = fold(query);
    if (!q) return [];
    const grams = trigrams(q), shared = new Map();
    for (const g of grams) for (const n of this.index.get(g) || []) shared.set(n, (shared.get(n) || 0) + 1);
    const close = (n) => (2 * shared.get(n)) / (grams.size + this.size[n]);
    const likely = [...shared.keys()].sort((a, b) => close(b) - close(a)).slice(0, 80);
    const best = new Map();
    for (const n of likely) {
      const [f, name, id] = this.names[n];
      const cap = allowed(Math.min(q.length, f.length));
      let d = distance(q, f, cap);
      if (f.startsWith("the ")) d = Math.min(d, distance(q, f.slice(4), cap));
      if (d > cap) continue;
      const score = 1 - d / Math.max(q.length, f.length);
      if (score > (best.get(id)?.[0] || 0)) best.set(id, [score, name]);
    }
    return [...best].map(([id, [s, n]]) => [id, s, n]).sort((a, b) => b[1] - a[1] || a[0] - b[0]).slice(0, limit);
  }
}

export class Bm25 {
  constructor(films, k1 = 1.2, b = 0.75) {
    const docs = films.map((f) => {
      const tf = new Map(); let length = 0;
      for (const field in FIELD_WEIGHT) for (const t of terms(Array.isArray(f[field]) ? f[field].join(" ") : f[field])) { tf.set(t, (tf.get(t) || 0) + FIELD_WEIGHT[field]); length += FIELD_WEIGHT[field]; }
      return [f.id, tf, length];
    });
    const average = docs.reduce((s, d) => s + d[2], 0) / docs.length;
    this.postings = new Map();
    for (const [id, tf, length] of docs) for (const [t, n] of tf) {
      const w = (n * (k1 + 1)) / (n + k1 * (1 - b + (b * length) / average));
      const l = this.postings.get(t); l ? l.push([id, w]) : this.postings.set(t, [[id, w]]);
    }
    this.total = docs.length;
  }
  find(query, limit = 50) {
    const scores = new Map();
    for (const t of new Set(terms(query))) {
      const list = this.postings.get(t); if (!list) continue;
      const idf = Math.log(1 + (this.total - list.length + 0.5) / (list.length + 0.5));
      for (const [id, w] of list) scores.set(id, (scores.get(id) || 0) + w * idf);
    }
    return [...scores].sort((a, b) => b[1] - a[1] || a[0] - b[0]).slice(0, limit);
  }
}

export class SemanticIndex {
  constructor(ids, stories, sentences, owners) {
    this.ids = ids; this.owners = owners;
    this.stories = SemanticIndex.unit(stories); this.sentences = SemanticIndex.unit(sentences);
    this.row = new Map(ids.map((id, n) => [id, n]));
  }
  static unit(int8) {
    const out = new Float32Array(int8.length);
    for (let i = 0; i < int8.length; i += DIM) {
      let s = 0; for (let j = i; j < i + DIM; j++) s += int8[j] * int8[j];
      const k = 1 / Math.sqrt(s); for (let j = i; j < i + DIM; j++) out[j] = int8[j] * k;
    }
    return out;
  }
  static dots(matrix, v) {
    const n = matrix.length / DIM, out = new Float32Array(n);
    for (let r = 0, i = 0; r < n; r++) { let s = 0; for (let j = 0; j < DIM; j++, i++) s += matrix[i] * v[j]; out[r] = s; }
    return out;
  }
  top(scores, limit) { return [...scores.keys()].sort((a, b) => scores[b] - scores[a]).slice(0, limit).map((n) => [this.ids[n], scores[n]]); }
  find(vector, limit = 50) {
    const whole = SemanticIndex.dots(this.stories, vector), parts = SemanticIndex.dots(this.sentences, vector);
    const best = new Float32Array(whole.length).fill(-1);
    this.owners.forEach((o, k) => { if (parts[k] > best[o]) best[o] = parts[k]; });
    return this.top(whole.map((w, n) => (w + (best[n] > -1 ? best[n] : w)) / 2), limit);
  }
  similar(id, limit = 6) {
    const n = this.row.get(id); if (n === undefined) return [];
    return this.top(SemanticIndex.dots(this.stories, this.stories.subarray(n * DIM, (n + 1) * DIM)), limit + 1).filter((x) => x[0] !== id).slice(0, limit);
  }
}

export class Engine {
  constructor(films) {
    this.films = new Map(films.map((f) => [f.id, f]));
    this.suggester = new Suggester(films);
    this.titles = new FuzzyNames(films.map((f) => [f.title, f.id]));
    this.people = new Map();
    for (const f of films) for (const c of f.cast) { const l = this.people.get(c); l ? l.push(f.id) : this.people.set(c, [f.id]); }
    this.actors = new FuzzyNames([...this.people.keys()].map((n, i) => [n, i]));
    this.words = new Bm25(films);
    this.semantic = null;      // filled in once the vectors have loaded
  }
  fuzzy(query, limit = 20) {
    const q = fold(query);
    const hits = this.titles.find(query, limit).map(([id, s, name]) => ({ id, score: s, why: s === 1 || fold(name) === q || fold(name) === "the " + q ? "title" : "typo", matched: name }));
    for (const [, s, name] of this.actors.find(query, 3)) {
      if (s < 0.8) continue;
      for (const id of [...this.people.get(name)].sort((a, b) => this.films.get(b).year - this.films.get(a).year)) hits.push({ id, score: s - 0.05, why: "cast", matched: name });
    }
    const seen = new Set();
    return hits.sort((a, b) => b.score - a.score).filter((h) => !seen.has(h.id) && seen.add(h.id)).slice(0, limit);
  }
  blended(query, vector, limit = 20) {
    const words = this.words.find(query, 50), meaning = vector && this.semantic ? this.semantic.find(vector, 50) : [];
    const score = new Map();
    for (const [list, w] of [[words, 1], [meaning, MEANING_WEIGHT]]) list.forEach(([id], n) => score.set(id, (score.get(id) || 0) + w / (RRF_K + n + 1)));
    const inWords = new Set(words.slice(0, 20).map((x) => x[0])), inMeaning = new Set(meaning.slice(0, 20).map((x) => x[0]));
    return [...score].sort((a, b) => b[1] - a[1] || a[0] - b[0]).slice(0, limit)
      .map(([id, s]) => ({ id, score: s, matched: null, why: inWords.has(id) && inMeaning.has(id) ? "both" : inMeaning.has(id) ? "meaning" : "words" }));
  }
  around(id, limit) {
    const name = fold(this.films.get(id).title).replace(/^the /, "");
    const series = [...this.films.values()].filter((f) => f.id !== id && (fold(f.title).replace(/^the /, "") + " ").startsWith(name + " ")).sort((a, b) => a.year - b.year).slice(0, 8);
    const out = series.map((f) => ({ id: f.id, score: 0.5, why: "series", matched: name })), known = new Set(out.map((h) => h.id));
    for (const [f, s] of this.semantic ? this.semantic.similar(id, limit) : []) if (!known.has(f)) out.push({ id: f, score: s, why: "similar", matched: null });
    return out.slice(0, limit);
  }
  // True when what was typed is a title or a name, so the language model is not needed.
  sure(query, limit = 20) { const least = terms(query).length <= 4 ? 0.75 : 0.9; return this.fuzzy(query, limit).filter((h) => h.score >= least); }
  search(query, vector = null, limit = 20) {
    if (!query.trim()) return [];
    const sure = this.sure(query, limit), first = sure[0];
    const rest = first && (first.why === "title" || first.why === "typo") && first.score >= 0.75 ? this.around(first.id, limit) : this.blended(query, vector, limit);
    const seen = new Set(sure.map((h) => h.id));
    return [...sure, ...rest.filter((h) => !seen.has(h.id))].slice(0, limit);
  }
}
