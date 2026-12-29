// Reads queries as JSON on stdin and prints what the browser version of the search returns.
import { readFileSync } from "node:fs";
import { gunzipSync } from "node:zlib";
import { Engine, SemanticIndex } from "../web/engine.js";
import { WordPiece } from "../web/model.js";

const at = (p) => new URL("../" + p, import.meta.url);
const { genres, films } = JSON.parse(gunzipSync(readFileSync(at("web/data/films.json.gz"))));
const list = films.map(([id, title, year, g, cast, plot]) => ({ id, title, year, genres: g.map((n) => genres[n]), cast, plot }));
const bytes = (...names) => new Int8Array(Buffer.concat(names.map((n) => readFileSync(at("web/data/" + n)))));
const engine = new Engine(list), own = readFileSync(at("web/data/owners.bin"));
engine.semantic = new SemanticIndex(list.map((f) => f.id), bytes("stories.bin"), bytes("sentences-1.bin", "sentences-2.bin"), new Uint16Array(own.buffer.slice(own.byteOffset, own.byteOffset + own.length)));
const tokens = new WordPiece(readFileSync(at("model/vocab.txt"), "utf8"));
const input = JSON.parse(readFileSync(0, "utf8"));
console.log(JSON.stringify(input.map(({ q, vector }) => ({
  suggest: engine.suggester.find(q).map((s) => s.text), tokens: tokens.encode(q), words: engine.words.find(q, 10).map((x) => x[0]),
  search: engine.search(q, Float32Array.from(vector), 10).map((h) => h.id),
}))));
