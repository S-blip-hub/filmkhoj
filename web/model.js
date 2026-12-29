// Runs the all-MiniLM-L6-v2 sentence model inside the visitor's browser (ONNX Runtime Web).
const MODEL = "https://cdn.jsdelivr.net/npm/@clay-design-system/embeddings@0.24.1/model/";
const RUNTIME = "https://cdn.jsdelivr.net/npm/onnxruntime-web@1.20.1/dist/";

export class WordPiece {
  constructor(vocab) { this.ids = new Map(vocab.split(/\r?\n/).filter((w) => w !== "").map((w, i) => [w, i])); }
  encode(text, max = 192) {
    const clean = text.normalize("NFD").replace(/\p{Mn}/gu, "").toLowerCase().replace(/[\u0000\ufffd]|\p{Cc}(?<![\t\n\r])/gu, "");
    const out = [this.ids.get("[CLS]")];
    for (const word of clean.replace(/([\p{P}$+<=>^`|~])/gu, " $1 ").split(/\s+/)) {
      if (!word) continue;
      const pieces = []; let start = 0;
      while (start < word.length) {
        let end = word.length, id;
        for (; end > start; end--) { id = this.ids.get((start ? "##" : "") + word.slice(start, end)); if (id !== undefined) break; }
        if (id === undefined) { pieces.length = 0; pieces.push(this.ids.get("[UNK]")); break; }
        pieces.push(id); start = end;
      }
      out.push(...pieces);
    }
    return [...out.slice(0, max - 1), this.ids.get("[SEP]")];
  }
}

async function download(url, onBytes) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${url} answered ${res.status}`);
  const reader = res.body.getReader(), parts = [];
  for (;;) { const { done, value } = await reader.read(); if (done) break; parts.push(value); onBytes(value.length); }
  const out = new Uint8Array(parts.reduce((s, p) => s + p.length, 0)); let at = 0;
  for (const p of parts) { out.set(p, at); at += p.length; }
  return out;
}

export async function loadEncoder(onBytes, base = MODEL, runtime = RUNTIME) {
  const ort = await import(runtime + "ort.wasm.min.mjs");
  ort.env.wasm.wasmPaths = runtime; ort.env.wasm.numThreads = 1;
  const [weights, vocab] = await Promise.all([download(base + "all-MiniLM-L6-v2-q8.onnx", onBytes), fetch(base + "vocab.txt").then((r) => r.text())]);
  const session = await ort.InferenceSession.create(weights, { executionProviders: ["wasm"] });
  const tokens = new WordPiece(vocab);
  return async (text) => {
    const ids = tokens.encode(text), n = ids.length, big = (f) => new ort.Tensor("int64", BigInt64Array.from({ length: n }, f), [1, n]);
    const { last_hidden_state: h } = await session.run({ input_ids: big((_, i) => BigInt(ids[i])), attention_mask: big(() => 1n), token_type_ids: big(() => 0n) });
    const v = new Float32Array(384);
    for (let t = 0; t < n; t++) for (let j = 0; j < 384; j++) v[j] += h.data[t * 384 + j];
    const length = Math.hypot(...v);
    return v.map((x) => x / length);
  };
}
