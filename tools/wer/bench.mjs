// usage: node bench.mjs WORKDIR name=dir [name=dir ...]
// Same normalisation and "*" wildcard as nano/score.mjs, any number of engines.
// Each dir holds <stem>.md (transcrust --wav sidecar) or <stem>.txt (plain text).
// WORKDIR/audio/*.wav names the stems; WORKDIR/ref/<stem>.txt are the references.
// Name hits: per-name count in the output against the count in the references, for the
// names the son's dictionary exists for (a wrong name costs a ~6.5 s correction, case doesn't).
import { readFileSync, readdirSync, existsSync } from "node:fs";
import { join } from "node:path";
const [W, ...specs] = process.argv.slice(2);
const norm = (s) => s.toLowerCase().replace(/[’']/g, "'").replace(/[^a-z0-9'* ]+/g, " ").split(/\s+/).filter(Boolean);
const md = (f) => readFileSync(f, "utf8").replace(/^---[\s\S]*?---\n/, "").replace(/^# .*\n/m, "").trim();
function dist(ref, hyp) {
  const m = ref.length, n = hyp.length; let p = Array.from({ length: n + 1 }, (_, j) => j);
  for (let i = 1; i <= m; i++) { const c = [i];
    for (let j = 1; j <= n; j++) c[j] = Math.min(p[j] + 1, c[j - 1] + 1, p[j - 1] + (ref[i - 1] === "*" || ref[i - 1] === hyp[j - 1] ? 0 : 1));
    p = c; }
  return p[n];
}
const read = (dir, s) => existsSync(join(dir, s + ".md")) ? md(join(dir, s + ".md"))
  : existsSync(join(dir, s + ".txt")) ? readFileSync(join(dir, s + ".txt"), "utf8").trim() : null;
const engines = specs.map((x) => x.split("="));
const stems = readdirSync(join(W, "audio")).filter((f) => f.endsWith(".wav")).map((f) => f.slice(0, -4)).sort();
const refd = stems.filter((s) => existsSync(join(W, "ref", s + ".txt")));
const NAMES = ["gambol", "mater", "flo", "bluey", "bingo", "chilli", "bandit", "mcqueen", "shu", "todoroki", "nell", "transcrust"];
const count = (words, n) => words.filter((w) => w === n || (n === "chilli" && w === "chili")).length;

console.log("| file | ref | " + engines.map(([e]) => e).join(" | ") + " |\n|---|---|" + engines.map(() => "---|").join(""));
const pooled = Object.fromEntries(engines.map(([e]) => [e, [0, 0]]));
const hits = Object.fromEntries(engines.map(([e]) => [e, {}])), want = {};
for (const s of refd) {
  const ref = norm(readFileSync(join(W, "ref", s + ".txt"), "utf8"));
  const cells = engines.map(([e, d]) => {
    const t = read(d, s); if (t === null) return "missing";
    const h = norm(t), k = dist(ref, h); pooled[e][0] += k; pooled[e][1] += ref.length;
    // punctuation-commands has a script variant; names are counted on files with names only
    for (const n of NAMES) { hits[e][n] = (hits[e][n] ?? 0) + Math.min(count(h, n), count(ref, n)); }
    return (100 * k / ref.length).toFixed(1) + "%";
  });
  for (const n of NAMES) want[n] = (want[n] ?? 0) + count(ref, n);
  console.log(`| ${s} | ${ref.length} | ${cells.join(" | ")} |`);
}
console.log("| **pooled** | " + Object.values(pooled)[0][1] + " | " + engines.map(([e]) => `**${(100 * pooled[e][0] / pooled[e][1]).toFixed(2)}%** (${pooled[e][0]})`).join(" | ") + " |");
console.log("\n| name (ref count) | " + engines.map(([e]) => e).join(" | ") + " |\n|---|" + engines.map(() => "---|").join(""));
for (const n of NAMES.filter((n) => want[n])) console.log(`| ${n} (${want[n]}) | ` + engines.map(([e]) => hits[e][n]).join(" | ") + " |");
console.log("| **all names** (" + NAMES.reduce((a, n) => a + (want[n] ?? 0), 0) + ") | " + engines.map(([e]) => "**" + NAMES.reduce((a, n) => a + (hits[e][n] ?? 0), 0) + "**").join(" | ") + " |");
// no-reference files: word difference against the first engine
for (const s of stems.filter((x) => !refd.includes(x))) {
  const base = read(engines[0][1], s); if (base === null) continue; const b = norm(base);
  console.log(`\n${s}: words vs ${engines[0][0]} (${b.length} words): ` + engines.slice(1).map(([e, d]) => { const t = read(d, s); return t === null ? `${e} missing` : `${e} ${(100 * dist(b, norm(t)) / (b.length || 1)).toFixed(1)}%`; }).join(", "));
}
