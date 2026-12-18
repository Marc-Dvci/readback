// Compile a Kaitai Struct .ksy (YAML on stdin) to Python. Prints JSON: {"ok": true, "files": {...}} or an error.
import KaitaiStructCompiler from "kaitai-struct-compiler";
import yaml from "js-yaml";

const chunks = [];
for await (const c of process.stdin) chunks.push(c);
const text = Buffer.concat(chunks).toString("utf8");
const debug = process.argv.includes("--debug");
try {
  const ksy = yaml.load(text);
  if (!ksy || typeof ksy !== "object") throw new Error("the .ksy is not a YAML mapping");
  const compiler = typeof KaitaiStructCompiler === "function" ? new KaitaiStructCompiler() : KaitaiStructCompiler;
  const files = await compiler.compile("python", ksy, null, debug);
  process.stdout.write(JSON.stringify({ ok: true, files, version: compiler.version }));
} catch (e) {
  const msg = e && (e.message || (e.toString && e.toString())) || String(e);
  process.stdout.write(JSON.stringify({ ok: false, error: String(msg).slice(0, 3000) }));
}
