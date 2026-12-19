// Readback web app: pick a file, list what you can still see, watch the agent decode it.
"use strict";

const $ = (id) => document.getElementById(id);
const fmt = new Intl.NumberFormat("en-US");
const state = {
  health: null,
  cases: [],
  caseId: null,
  file: null,
  checks: [],
  run: null,
  source: null,
};

// ---------------------------------------------------------------- setup

// A static copy of the app (scripts/build_static.py) has no server: each GET answer is a .json file and a saved
// run's events are played here, at their original pace.
function api(path) {
  return state.health && state.health.static ? `${path}.json` : path;
}

async function init() {
  const health = await fetch("api/health").then((r) => r.json());
  state.health = health;
  const [cases, runs] = await Promise.all([
    fetch(api("api/cases")).then((r) => r.json()),
    fetch(api("api/runs")).then((r) => r.json()),
  ]);
  if (health.static) $("photo-label").hidden = true;
  state.cases = cases;
  renderStatus();
  const sel = $("sample");
  for (const c of cases) {
    const o = document.createElement("option");
    o.value = c.id;
    o.textContent = `${c.title} (${c.name})`;
    sel.append(o);
  }
  renderSaved(runs);
  renderChecksEditor();
  updateGo();
  const params = new URLSearchParams(location.search);
  if (params.get("case")) pickCase(params.get("case"));
  if (params.get("run")) openRun(params.get("run"), { speed: Number(params.get("speed") || 2) });
  else if (runs.length && !params.get("case")) highlightSaved(null);
}

function renderStatus() {
  const h = state.health;
  $("server-status").innerHTML = h.live
    ? `<span class="dot on"></span>live · ${esc(h.model)}`
    : `<span class="dot"></span>saved runs · ${h.static ? "run it yourself to decode your own files" : "no model key on this server"}`;
}

function renderSaved(runs) {
  const ul = $("saved-list");
  ul.innerHTML = "";
  if (!runs.length) {
    ul.innerHTML = `<li class="help">No saved runs yet.</li>`;
    return;
  }
  runs.sort((a, b) => (b.verified === true) - (a.verified === true) || (a.seconds || 0) - (b.seconds || 0));
  for (const r of runs) {
    const li = document.createElement("li");
    const b = document.createElement("button");
    b.type = "button";
    b.dataset.run = r.id;
    const verdict = r.verified
      ? `<span class="ok">verified</span>`
      : `<span class="bad">cannot verify</span>`;
    const caseTitle = (state.cases.find((c) => c.id === r.case) || {}).title || r.file;
    b.innerHTML = `<span>${esc(caseTitle)}</span><span class="meta">${verdict} · ${r.matched}/${r.total} · ${Math.round(
      r.seconds || 0,
    )} s · ${r.attempts} readers</span>`;
    b.addEventListener("click", () => {
      history.replaceState(null, "", `?run=${r.id}`);
      openRun(r.id, { speed: 2 });
    });
    li.append(b);
    ul.append(li);
  }
}

function highlightSaved(id) {
  for (const b of document.querySelectorAll(".saved-list button")) b.classList.toggle("on", b.dataset.run === id);
}

// ---------------------------------------------------------------- input: file and checks

const drop = $("drop");
drop.addEventListener("dragover", (e) => {
  e.preventDefault();
  drop.classList.add("over");
});
drop.addEventListener("dragleave", () => drop.classList.remove("over"));
drop.addEventListener("drop", (e) => {
  e.preventDefault();
  drop.classList.remove("over");
  if (e.dataTransfer.files.length) setFile(e.dataTransfer.files[0]);
});
drop.addEventListener("keydown", (e) => {
  if (e.key === "Enter" || e.key === " ") $("file").click();
});
$("file").addEventListener("change", (e) => e.target.files.length && setFile(e.target.files[0]));
$("sample").addEventListener("change", (e) => (e.target.value ? pickCase(e.target.value) : clearInput()));

function setFile(f) {
  state.file = f;
  state.caseId = null;
  $("sample").value = "";
  $("drop-label").textContent = f.name;
  $("drop-sub").textContent = `${fmt.format(f.size)} bytes`;
  drawHexEmpty(f.size);
  updateGo();
}

function pickCase(id) {
  const c = state.cases.find((x) => x.id === id);
  if (!c) return;
  state.caseId = id;
  state.file = null;
  $("sample").value = id;
  $("drop-label").textContent = c.name;
  $("drop-sub").textContent = `${fmt.format(c.bytes)} bytes · ${c.format} · ${c.year}`;
  state.checks = c.checks.map((x) => ({ ...x }));
  $("hints").value = (c.hints || []).join("\n");
  renderChecksEditor();
  drawHexEmpty(c.bytes);
  updateGo();
}

function clearInput() {
  state.caseId = null;
  state.file = null;
  $("drop-label").textContent = "Drop a file no software opens";
  $("drop-sub").textContent = "or pick a sample below";
  updateGo();
}

for (const b of document.querySelectorAll("[data-add]")) {
  b.addEventListener("click", () => {
    const kind = b.dataset.add;
    const blank = { kind, note: "" };
    if (kind === "point") Object.assign(blank, { x: "", y: "" });
    else if (kind === "row") blank.values = [];
    else blank.value = "";
    state.checks.push(blank);
    renderChecksEditor();
    const inputs = $("checks-edit").querySelectorAll("li:last-child input");
    if (inputs.length) inputs[0].focus();
  });
}

function renderChecksEditor() {
  const ol = $("checks-edit");
  ol.innerHTML = "";
  state.checks.forEach((c, i) => {
    const li = document.createElement("li");
    const kind = document.createElement("span");
    kind.className = "kind";
    kind.textContent = c.kind;
    li.append(kind);
    const input = (val, ph, label, cls, onInput) => {
      const el = document.createElement("input");
      el.type = "text";
      el.value = val;
      el.placeholder = ph;
      el.className = `mono ${cls || ""}`;
      el.setAttribute("aria-label", label);
      el.addEventListener("input", () => {
        onInput(el.value);
        updateGo();
      });
      return el;
    };
    if (c.kind === "point") {
      li.append(input(c.x, "x, e.g. 6.049", "x value", "", (v) => (c.x = v)));
      li.append(input(c.y, "y, e.g. 820.383", "y value", "", (v) => (c.y = v)));
    } else if (c.kind === "row") {
      li.append(
        input((c.values || []).join(" | "), "Fiji | Oceania | 889953", "values in one row, separated by |", "wide", (v) => {
          c.values = v.split("|").map((s) => s.trim()).filter(Boolean);
        }),
      );
    } else {
      const ph = { text: "DD-ALK6B.M", number: "254", count: "177" }[c.kind];
      li.append(input(c.value, ph, `${c.kind} value`, "wide", (v) => (c.value = v)));
    }
    const del = document.createElement("button");
    del.type = "button";
    del.className = "del";
    del.textContent = "×";
    del.setAttribute("aria-label", "Remove this value");
    del.addEventListener("click", () => {
      state.checks.splice(i, 1);
      renderChecksEditor();
      updateGo();
    });
    li.append(del);
    const note = input(c.note || "", "where you saw it (optional)", "note", "note", (v) => (c.note = v));
    li.append(note);
    ol.append(li);
  });
}

function validChecks() {
  return state.checks.filter((c) =>
    c.kind === "point" ? c.x.trim() && c.y.trim() : c.kind === "row" ? (c.values || []).length >= 2 : (c.value || "").trim(),
  );
}

function updateGo() {
  const go = $("go");
  const help = $("go-help");
  const hasFile = state.file || state.caseId;
  const n = validChecks().length;
  if (!state.health || !state.health.live) {
    go.disabled = true;
    help.textContent = "This server has no model key: open a saved run, or run Readback locally with your own key.";
    return;
  }
  go.disabled = !(hasFile && n);
  help.textContent = !hasFile ? "Choose a file first." : !n ? "Add at least one value you can still see." : `${n} values to reproduce.`;
}

$("go").addEventListener("click", async () => {
  const fd = new FormData();
  fd.append("checks", JSON.stringify(validChecks()));
  fd.append("hints", JSON.stringify($("hints").value.split("\n").map((s) => s.trim()).filter(Boolean)));
  fd.append("budget", document.querySelector("input[name=budget]:checked").value);
  if (state.caseId) fd.append("case_id", state.caseId);
  else fd.append("file", state.file);
  for (const f of $("extra").files) fd.append("extra", f);
  $("go").disabled = true;
  const r = await fetch("api/runs", { method: "POST", body: fd });
  const body = await r.json();
  if (!r.ok) {
    $("go-help").textContent = body.detail || "The decode could not start.";
    updateGo();
    return;
  }
  history.replaceState(null, "", `?run=${body.id}`);
  openRun(body.id, { speed: 0 });
});

$("photo").addEventListener("change", async (e) => {
  const f = e.target.files[0];
  if (!f) return;
  const status = $("photo-status");
  status.textContent = "Reading the photo…";
  const fd = new FormData();
  fd.append("photo", f);
  const r = await fetch("api/extract", { method: "POST", body: fd });
  const body = await r.json();
  e.target.value = "";
  if (!r.ok) {
    status.textContent = body.detail || "The photo could not be read.";
    return;
  }
  for (const c of body.checks) state.checks.push({ ...c, note: `from the photo${c.note ? ": " + c.note : ""}` });
  if (body.hints && body.hints.length) {
    const h = $("hints");
    h.value = [h.value.trim(), ...body.hints].filter(Boolean).join("\n");
  }
  renderChecksEditor();
  updateGo();
  status.textContent = `${body.checks.length} values read in ${body.seconds} s by ${shortModel(body.model)}. Check each one before decoding.`;
});
$("photo-label").addEventListener("keydown", (e) => {
  if (e.key === "Enter" || e.key === " ") $("photo").click();
});

// ---------------------------------------------------------------- a run

function resetRun() {
  if (state.source) state.source.close();
  state.run = {
    turns: {},
    size: 0,
    budget: 180,
    checks: [],
    hex: null,
    t: 0,
    done: false,
    saved: false,
    startedAt: performance.now(),
    timer: null,
  };
  $("log").innerHTML = "";
  $("run-note").hidden = true;
  $("checks-live").innerHTML = "";
  $("outputs").hidden = true;
  $("batch").hidden = true;
  $("batch-result").innerHTML = "";
  $("chart-wrap").hidden = true;
  setVerdict("running", "Starting", 0);
  $("v-stats").innerHTML = "";
}

async function openRun(id, opts) {
  resetRun();
  highlightSaved(id);
  const info = await fetch(api(`api/runs/${id}`)).then((r) => r.json());
  const run = state.run;
  run.id = id;
  run.saved = info.saved;
  run.caseId = info.meta.case;
  run.speed = info.done ? opts.speed || 0 : 0;
  if (info.saved) {
    const when = info.meta.created ? new Date(info.meta.created).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" }) : "";
    const took = info.verdict ? `${Math.round(info.verdict.seconds)} s` : "";
    const note = $("run-note");
    note.hidden = false;
    note.innerHTML = `Saved run from ${esc(when)} · it took ${took}${run.speed ? ` · playing at ${run.speed}×` : ""} · <a href="?run=${id}&speed=0">show it all now</a>`;
  }
  if (state.health.static) {
    state.source = playSaved(id, run.speed);
    return;
  }
  const src = new EventSource(`api/runs/${id}/events?speed=${run.speed}`);
  state.source = src;
  src.onmessage = (m) => handle(JSON.parse(m.data));
  src.addEventListener("end", () => {
    src.close();
    stopTimer();
  });
  src.onerror = () => {
    if (state.run && state.run.done) src.close();
  };
}

function playSaved(id, speed) {
  const ctl = { closed: false, close() { this.closed = true; } };
  fetch(`api/runs/${id}/events.jsonl`)
    .then((r) => r.text())
    .then(async (text) => {
      let last = 0;
      for (const line of text.split("\n")) {
        if (!line.trim()) continue;
        const ev = JSON.parse(line);
        if (speed > 0 && typeof ev.t === "number") {
          const gap = Math.min(Math.max(0, ev.t - last) / speed, 2.0);
          last = ev.t;
          if (gap > 0) await new Promise((res) => setTimeout(res, gap * 1000));
        }
        if (ctl.closed) return;
        handle(ev);
      }
      stopTimer();
    });
  return ctl;
}

function handle(ev) {
  const run = state.run;
  if (typeof ev.t === "number") run.t = ev.t;
  const fn = handlers[ev.type];
  if (fn) fn(ev, run);
}

const handlers = {
  start(ev, run) {
    run.size = ev.file.size;
    run.budget = ev.budget_s;
    run.lanes = ev.lanes || 1;
    run.heldIdx = ev.held_out || [];
    run.checks = ev.checks;
    run.model = ev.model;
    $("hex-title").textContent = `${ev.file.name} · ${fmt.format(ev.file.size)} bytes`;
    $("drop-label").textContent = ev.file.name;
    $("drop-sub").textContent = `${fmt.format(ev.file.size)} bytes`;
    state.checks = ev.checks.map((x) => ({ ...x }));
    $("hints").value = (ev.hints || []).join("\n");
    renderChecksEditor();
    updateGo();
    renderLiveChecks(ev.checks, null);
    setupHex(ev.file.size);
    startTimer();
  },
  scan(ev, run) {
    for (const [start, end, label] of ev.regions) if (label === "text") markHex(start, end, "text");
    for (const [off, enc, text] of ev.strings) markHex(off, off + text.length * (enc === "utf16le" ? 2 : 1), "text", text);
    for (const [label, hits] of Object.entries(ev.located || {})) {
      for (const h of hits) {
        const m = /0x([0-9a-f]+)/i.exec(h);
        if (m) markHex(parseInt(m[1], 16), parseInt(m[1], 16) + 4, "found", label);
      }
    }
    drawHex();
  },
  turn(ev, run) {
    const div = document.createElement("div");
    div.className = "turn live";
    const lane = run.lanes > 1 && ev.phase !== "ksy" ? `Attempt ${String.fromCharCode(65 + (ev.lane || 0))} · ` : "";
    const title = ev.phase === "ksy" ? "Kaitai spec" : `${lane}turn ${ev.n}`;
    div.innerHTML = `<div class="turn-head"><span><b>${title}</b> <span class="who">writing…</span></span><span class="speed"></span></div><pre class="stream" tabindex="0"></pre>`;
    $("log").prepend(div);
    run.turns[tk(ev)] = div;
    if (!run.verdict) setVerdict("running", run.lanes > 1 ? `${run.lanes} attempts racing` : `Turn ${ev.n}`, null);
  },
  token(ev, run) {
    const div = run.turns[tk(ev)];
    if (!div) return;
    const pre = div.querySelector(".stream");
    pre.textContent += ev.text;
    pre.scrollTop = pre.scrollHeight;
  },
  model(ev, run) {
    const div = run.turns[tk(ev)];
    if (!div) return;
    const thought = ev.thought_tokens ? ` · thought about ${fmt.format(ev.thought_tokens)} tokens` : "";
    div.querySelector(".who").textContent = `${shortModel(ev.served_model)} · ${fmt.format(ev.completion_tokens)} tokens${thought} · ${ev.seconds.toFixed(1)} s`;
    div.querySelector(".speed").textContent = ev.tps ? `${fmt.format(Math.round(ev.tps))} tok/s` : "";
    run.tokens = (run.tokens || 0) + ev.completion_tokens;
    run.modelSeconds = (run.modelSeconds || 0) + ev.seconds;
    run.lastTps = ev.tps;
    if (ev.tps) (run.tpsList = run.tpsList || []).push(ev.tps);
    if (!run.verdict) statsRunning();
  },
  probe(ev, run) {
    const div = run.turns[tk(ev)];
    if (!div) return;
    const p = document.createElement("div");
    p.className = "attempt-line warn";
    const parts = [];
    for (const [k, v] of Object.entries(ev.request)) parts.push(`${k} ${JSON.stringify(v)}`);
    p.textContent = `Looked at the bytes: ${parts.join(" · ")}`.slice(0, 220);
    div.append(p);
  },
  solver(ev, run) {
    const div = run.turns[tk(ev)];
    if (!div) return;
    const d = document.createElement("details");
    d.className = "attempt-line";
    d.innerHTML = `<summary>Code found the axis and the scale the header stores</summary><pre class="stream" tabindex="0">${esc(ev.text)}</pre>`;
    div.append(d);
  },
  script(ev, run) {
    const div = run.turns[tk(ev)];
    if (!div) return;
    const d = document.createElement("details");
    d.className = "attempt-line";
    const head = ev.ok ? `Ran a script on the bytes (${ev.seconds.toFixed(2)} s)` : "A script failed";
    d.innerHTML = `<summary class="${ev.ok ? "" : "bad"}">${head}</summary><pre class="stream" tabindex="0">${esc(ev.ok ? ev.output || "(nothing printed)" : ev.error)}</pre>`;
    div.append(d);
  },
  empty(ev, run) {
    const div = run.turns[tk(ev)];
    if (!div) return;
    const p = document.createElement("div");
    p.className = "attempt-line warn";
    p.textContent = "No answer this turn: the model only reasoned. Asked again.";
    div.append(p);
    div.classList.remove("live");
  },
  attempt(ev, run) {
    const div = run.turns[tk(ev)];
    const line = document.createElement("div");
    line.className = "attempt-line";
    if (ev.copied && ev.copied.length) {
      line.innerHTML = `<span class="bad">Reader ${ev.k} refused: it writes ${esc(ev.copied.join(", "))} into the code</span>`;
    } else if (!ev.ok) {
      line.innerHTML = `<span class="bad">Reader ${ev.k} failed</span><span class="err">${esc((ev.error || "").split("\n").slice(-3).join("\n"))}</span>`;
    } else {
      const r = ev.report;
      const read = ev.coverage.reduce((s, [a, b]) => s + (b - a), 0);
      const pct = run.size ? ((100 * read) / run.size).toFixed(0) : "?";
      const cls = r.verified ? "ok" : r.matched ? "warn" : "bad";
      const h = ev.held || {};
      const heldNote = h.ok === true ? " · and the value kept back" : h.ok === false ? " · <span class='bad'>but not the value kept back</span>" : "";
      const cls2 = r.verified && h.ok === false ? "warn" : cls;
      line.innerHTML = `<span class="${cls2}">Reader ${ev.k}: ${r.matched} of ${r.total} shown values reproduced</span>${heldNote} · read ${pct} % of the bytes · ran in ${ev.seconds.toFixed(2)} s`;
      renderLiveChecks(run.checks, r, ev.held);
      setCoverage(ev.coverage, ev.spans);
    }
    if (div) {
      div.append(line);
      div.classList.remove("live");
    }
    run.attempts = ev.k;
  },
  ksy(ev, run) {
    const div = run.turns[tk(ev)];
    const line = document.createElement("div");
    line.className = "attempt-line";
    if (ev.ok) {
      line.innerHTML = `<span class="ok">.ksy ${ev.k}: compiled · parsed the whole file · describes ${Math.round(ev.agreement * 100)} % of the bytes the reader reads</span>`;
      const h = run.hex;
      if (h) {
        for (const [a, b, label] of ev.spans) markHex(a, Math.min(b, a + h.bpc * 2), "label", `.ksy: ${label}`);
      }
    } else {
      const what = { compile: "the Kaitai compiler refused it", parse: "the compiled parser failed on the file", coverage: "it misses bytes the reader reads" }[ev.stage];
      line.innerHTML = `<span class="bad">.ksy ${ev.k}: ${what}</span><span class="err">${esc((ev.error || "").split("\n").slice(0, 3).join("\n"))}</span>`;
    }
    if (div) {
      div.append(line);
      div.classList.remove("live");
    }
  },
  verdict(ev, run) {
    run.done = true;
    run.verdict = ev;
    stopTimer();
    for (const d of Object.values(run.turns)) d.classList.remove("live");
    const label = ev.verified ? "VERIFIED" : "CANNOT VERIFY";
    setVerdict(ev.verified ? "verified" : "failed", label, 1);
    const served = Object.entries(ev.served_models || {})
      .map(([m, n]) => `${shortModel(m)} ×${n}`)
      .join(", ");
    const tl = (run.tpsList || []).slice().sort((a, b) => a - b);
    const avgTps = tl.length ? tl[Math.floor(tl.length / 2)] : 0;
    stats([
      ["Values reproduced", `${ev.matched} of ${ev.total}`],
      ["Time", `${ev.seconds.toFixed(0)} s`],
      ["Readers written", ev.attempts],
      ["Model turns", ev.turns],
      ["Output tokens", fmt.format(ev.completion_tokens)],
      ["Median turn speed", `${fmt.format(Math.round(avgTps))} tok/s`],
      ["Served by", served || "-", true],
      ...(ev.lanes > 1 ? [["Racing attempts", ev.verified ? `${ev.lanes}, attempt ${String.fromCharCode(65 + (ev.winner_lane || 0))} verified first` : `${ev.lanes}`, true]] : []),
      ["Why", ev.reason, true],
    ]);
  },
  outputs(ev, run) {
    $("outputs").hidden = false;
    const ul = $("files");
    ul.innerHTML = "";
    for (const f of ev.files) {
      const li = document.createElement("li");
      const sub =
        f === "reader.py"
          ? "standard-library Python, runs on any file of this format"
          : f.endsWith(".ksy")
            ? "Kaitai Struct spec: compiles to a parser in a dozen languages"
            : f.endsWith(".zip")
              ? "everything in one file"
              : "";
      li.innerHTML = `<a href="api/runs/${run.id}/files/${encodeURIComponent(f)}" download>${esc(f)}</a>${sub ? `<span class="sub">${sub}</span>` : ""}`;
      ul.append(li);
    }
    const dl = $("fields");
    dl.innerHTML = "";
    for (const [k, v] of Object.entries(ev.fields || {})) {
      dl.insertAdjacentHTML("beforeend", `<dt>${esc(k)}</dt><dd>${esc(String(v))}</dd>`);
    }
    if (ev.chart) drawChart(ev.chart);
    if (ev.verified) {
      $("batch").hidden = !!state.health.static;
      const c = state.cases.find((x) => x.id === run.caseId);
      $("batch-sample").hidden = !(c && c.has_sibling);
    }
  },
  error(ev) {
    const p = document.createElement("p");
    p.className = "bad";
    p.textContent = ev.message;
    $("log").prepend(p);
  },
};

function checkKey(c) {
  return JSON.stringify([c.kind, c.value || "", c.x || "", c.y || "", (c.values || []).join("|")]);
}

function renderLiveChecks(checks, report, held) {
  const ul = $("checks-live");
  ul.innerHTML = "";
  const byKey = new Map(((report && report.results) || []).map((r) => [checkKey(r.check), r]));
  const heldIdx = new Set(state.run && state.run.heldIdx ? state.run.heldIdx : []);
  checks.forEach((c, i) => {
    const li = document.createElement("li");
    const what = c.kind === "point" ? `(${c.x}, ${c.y})` : c.kind === "row" ? c.values.join(" | ") : c.value;
    let cls = "pending";
    let mark = "·";
    let detail = "";
    if (heldIdx.has(i)) {
      const ok = held ? held.ok : null;
      cls = ok === true ? "matched" : ok === false ? "missed" : "pending";
      mark = ok === true ? "✓" : ok === false ? "✗" : "·";
      detail =
        ok === true
          ? "kept back from the model: the reader reproduces it too"
          : ok === false
            ? "kept back from the model: the reader does not reproduce it"
            : "kept back from the model, checked once every other value matches";
    } else {
      const r = byKey.get(checkKey(c));
      if (r) {
        cls = r.matched ? "matched" : "missed";
        mark = r.matched ? "✓" : "✗";
        detail = r.matched ? r.where : r.hint;
      }
    }
    li.className = cls;
    li.innerHTML = `<span class="mark">${mark}</span><span><span class="what">${esc(what)}</span><span class="note">${esc(c.kind)}${c.note ? ` · ${esc(c.note)}` : ""}</span>${detail ? `<span class="hint">${esc(clip(detail, 260))}</span>` : ""}</span>`;
    ul.append(li);
  });
}

// ---------------------------------------------------------------- verdict and timer

function setVerdict(cls, label, frac) {
  const v = $("verdict");
  v.className = `verdict ${cls}`;
  $("v-label").textContent = label;
  if (frac !== null) $("v-progress").style.width = `${Math.min(100, frac * 100)}%`;
}

function stats(rows) {
  $("v-stats").innerHTML = rows
    .map(([k, v, wide]) => `<div${wide ? ' style="grid-column:1/3"' : ""}><dt>${esc(k)}</dt><dd>${esc(String(v))}</dd></div>`)
    .join("");
}

function statsRunning() {
  const run = state.run;
  stats([
    ["Elapsed", `${run.t.toFixed(0)} s of ${run.budget}`],
    ["Readers written", run.attempts || 0],
    ["Output tokens", fmt.format(run.tokens || 0)],
    ["Last turn speed", run.lastTps ? `${fmt.format(Math.round(run.lastTps))} tok/s` : "-"],
  ]);
}

function startTimer() {
  stopTimer();
  const run = state.run;
  const t0 = performance.now() - run.t * 1000;
  run.timer = setInterval(() => {
    if (run.done) return stopTimer();
    if (!run.saved) run.t = (performance.now() - t0) / 1000;
    $("v-progress").style.width = `${Math.min(100, (100 * run.t) / run.budget)}%`;
    statsRunning();
  }, 250);
}

function stopTimer() {
  if (state.run && state.run.timer) clearInterval(state.run.timer);
}

// ---------------------------------------------------------------- hex map

const hexCanvas = $("hex");
const COLS = 128;

function setupHex(size) {
  const bpc = Math.max(1, Math.ceil(size / (COLS * 36)));
  const cells = Math.ceil(size / bpc);
  state.run.hex = {
    size,
    bpc,
    cells,
    rows: Math.ceil(cells / COLS),
    text: new Uint8Array(cells),
    read: new Float32Array(cells),
    found: new Uint8Array(cells),
    labels: new Map(),
    spans: [],
  };
  drawHex();
}

function drawHexEmpty(size) {
  if (state.run && state.run.id && !state.run.done) return;
  state.run = { size, t: 0, done: true };
  setupHex(size);
}

function markHex(start, end, kind, label) {
  const h = state.run && state.run.hex;
  if (!h) return;
  const a = Math.floor(start / h.bpc);
  const b = Math.min(h.cells, Math.ceil(Math.max(end, start + 1) / h.bpc));
  for (let i = a; i < b; i++) {
    if (kind === "text") h.text[i] = 1;
    if (kind === "found") h.found[i] = 1;
  }
  if (label) {
    const key = a;
    const prev = h.labels.get(key);
    h.labels.set(key, prev ? `${prev}\n${label}` : label);
  }
}

function setCoverage(coverage, spans) {
  const h = state.run.hex;
  if (!h) return;
  h.read.fill(0);
  for (const [a, b] of coverage) {
    for (let off = a; off < b; ) {
      const cell = Math.floor(off / h.bpc);
      const cellEnd = (cell + 1) * h.bpc;
      const take = Math.min(b, cellEnd) - off;
      h.read[cell] = Math.min(1, h.read[cell] + take / h.bpc);
      off += take;
    }
  }
  h.spans = spans || [];
  drawHex();
}

function drawHex() {
  const h = state.run && state.run.hex;
  if (!h) return;
  const dpr = window.devicePixelRatio || 1;
  const width = hexCanvas.clientWidth || 900;
  const cell = width / COLS;
  const height = Math.max(40, Math.ceil(h.rows * cell));
  hexCanvas.width = Math.round(width * dpr);
  hexCanvas.height = Math.round(height * dpr);
  hexCanvas.style.height = `${height}px`;
  const ctx = hexCanvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.fillStyle = "#0d1117";
  ctx.fillRect(0, 0, width, height);
  const gap = cell > 5 ? 1 : 0;
  for (let i = 0; i < h.cells; i++) {
    const x = (i % COLS) * cell;
    const y = Math.floor(i / COLS) * cell;
    let color = "#1b2330";
    if (h.text[i]) color = "#2f5b86";
    const r = h.read[i];
    if (r > 0) color = h.text[i] ? mix("#2f5b86", "#9ef5c4", 0.35 + 0.65 * r) : mix("#1f6b45", "#3ddc84", r);
    ctx.fillStyle = color;
    ctx.fillRect(x, y, cell - gap, cell - gap);
    if (h.found[i]) {
      ctx.strokeStyle = "#f5b942";
      ctx.lineWidth = Math.max(1, cell / 5);
      ctx.strokeRect(x + 0.5, y + 0.5, cell - gap - 1, cell - gap - 1);
    }
  }
}

function mix(a, b, t) {
  const pa = parseInt(a.slice(1), 16);
  const pb = parseInt(b.slice(1), 16);
  const ch = (s) => Math.round((((pa >> s) & 255) * (1 - t)) + (((pb >> s) & 255) * t));
  return `rgb(${ch(16)},${ch(8)},${ch(0)})`;
}

hexCanvas.addEventListener("mousemove", (e) => {
  const h = state.run && state.run.hex;
  const tip = $("hex-tip");
  if (!h) return;
  const rect = hexCanvas.getBoundingClientRect();
  const cell = rect.width / COLS;
  const col = Math.floor((e.clientX - rect.left) / cell);
  const row = Math.floor((e.clientY - rect.top) / cell);
  const i = row * COLS + col;
  if (i < 0 || i >= h.cells) {
    tip.hidden = true;
    return;
  }
  const a = i * h.bpc;
  const b = Math.min(h.size, a + h.bpc);
  const lines = [`0x${a.toString(16)}–0x${(b - 1).toString(16)}`];
  if (h.read[i]) lines.push(`read by the reader (${Math.round(h.read[i] * 100)} %)`);
  for (const [s, t, label] of h.spans) if (label && s < b && t > a) lines.push(`reader: ${label}`);
  if (h.labels.get(i)) lines.push(...h.labels.get(i).split("\n").slice(0, 3));
  tip.textContent = lines.join("\n");
  tip.hidden = false;
  tip.style.left = `${Math.min(rect.width - 220, e.clientX - rect.left + 12)}px`;
  tip.style.top = `${e.clientY - rect.top + 14}px`;
});
hexCanvas.addEventListener("mouseleave", () => ($("hex-tip").hidden = true));
window.addEventListener("resize", () => drawHex());

// ---------------------------------------------------------------- chart

function drawChart(chart) {
  $("chart-wrap").hidden = false;
  $("chart-title").textContent = `Decoded: ${chart.y_name} against ${chart.x_name}, ${fmt.format(chart.rows)} rows · rings are the values you saw`;
  const cv = $("chart");
  const dpr = window.devicePixelRatio || 1;
  const width = cv.clientWidth || 900;
  const height = 240;
  cv.width = width * dpr;
  cv.height = height * dpr;
  cv.style.height = `${height}px`;
  const ctx = cv.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);
  const pad = { l: 64, r: 14, t: 10, b: 28 };
  const xs = chart.x;
  const ys = chart.y;
  if (!xs.length) return;
  let x0 = Math.min(...xs);
  let x1 = Math.max(...xs);
  let y0 = Math.min(...ys);
  let y1 = Math.max(...ys);
  for (const [px, py] of chart.points) {
    x0 = Math.min(x0, px);
    x1 = Math.max(x1, px);
    y0 = Math.min(y0, py);
    y1 = Math.max(y1, py);
  }
  if (x1 === x0) x1 = x0 + 1;
  if (y1 === y0) y1 = y0 + 1;
  const yPad = (y1 - y0) * 0.06;
  y0 -= yPad;
  y1 += yPad;
  const X = (v) => pad.l + ((v - x0) / (x1 - x0)) * (width - pad.l - pad.r);
  const Y = (v) => height - pad.b - ((v - y0) / (y1 - y0)) * (height - pad.t - pad.b);
  ctx.strokeStyle = "#222b37";
  ctx.fillStyle = "#9aa7b4";
  ctx.font = "11px ui-monospace, Consolas, monospace";
  ctx.lineWidth = 1;
  for (let k = 0; k <= 4; k++) {
    const yv = y0 + ((y1 - y0) * k) / 4;
    ctx.beginPath();
    ctx.moveTo(pad.l, Y(yv));
    ctx.lineTo(width - pad.r, Y(yv));
    ctx.stroke();
    ctx.fillText(short(yv), 4, Y(yv) + 4);
    const xv = x0 + ((x1 - x0) * k) / 4;
    ctx.fillText(short(xv), X(xv) - (k === 4 ? 40 : k ? 16 : 0), height - 8);
  }
  ctx.strokeStyle = "#3ddc84";
  ctx.lineWidth = 1.3;
  ctx.beginPath();
  xs.forEach((x, i) => (i ? ctx.lineTo(X(x), Y(ys[i])) : ctx.moveTo(X(x), Y(ys[i]))));
  ctx.stroke();
  for (const [px, py, ok] of chart.points) {
    ctx.strokeStyle = ok ? "#f5b942" : "#ff6b6b";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.arc(X(px), Y(py), 6, 0, Math.PI * 2);
    ctx.stroke();
  }
}

function short(v) {
  const a = Math.abs(v);
  if (a >= 1e5 || (a > 0 && a < 1e-3)) return v.toExponential(1);
  return a >= 100 ? v.toFixed(0) : a >= 1 ? v.toFixed(2) : v.toFixed(3);
}

// ---------------------------------------------------------------- batch

const bdrop = $("batch-drop");
bdrop.addEventListener("dragover", (e) => {
  e.preventDefault();
  bdrop.classList.add("over");
});
bdrop.addEventListener("dragleave", () => bdrop.classList.remove("over"));
bdrop.addEventListener("drop", (e) => {
  e.preventDefault();
  bdrop.classList.remove("over");
  runBatch(e.dataTransfer.files);
});
$("batch-files").addEventListener("change", (e) => runBatch(e.target.files));
$("batch-sample").addEventListener("click", async () => {
  $("batch-result").innerHTML = `<p class="help">Decoding…</p>`;
  const r = await fetch(`api/runs/${state.run.id}/batch-sample`, { method: "POST" });
  showBatch(await r.json(), r.ok);
});

async function runBatch(files) {
  if (!files.length) return;
  const fd = new FormData();
  for (const f of files) fd.append("files", f);
  $("batch-result").innerHTML = `<p class="help">Decoding ${files.length} files…</p>`;
  const r = await fetch(`api/runs/${state.run.id}/batch`, { method: "POST", body: fd });
  showBatch(await r.json(), r.ok);
}

function showBatch(res, ok) {
  if (!ok) {
    $("batch-result").innerHTML = `<p class="bad">${esc(res.detail || "Batch failed")}</p>`;
    return;
  }
  const rows = res.files
    .slice(0, 60)
    .map((f) => `<tr><td>${esc(f.file)}</td><td class="${f.ok ? "ok" : "bad"}">${f.ok ? `${fmt.format(f.values ?? f.rows)} values` : "failed"}</td></tr>`)
    .join("");
  const more = res.files.length > 60 ? `<p class="help">and ${res.files.length - 60} more</p>` : "";
  const mb = res.bytes ? ` · ${(res.bytes / 1e6).toFixed(1)} MB` : "";
  const zip = res.zip
    ? `<p><a class="ok" href="api/runs/${state.run.id}/files/${encodeURIComponent(res.zip)}" download>${esc(res.zip)}</a> <span class="help">CSV and fields for every file</span></p>`
    : `<p class="help">Too many values for one download: run reader.py on the folder to write the CSVs.</p>`;
  $("batch-result").innerHTML = `<div class="batch-head"><b>${res.decoded} of ${res.total}</b> files decoded in ${res.seconds} s</div>
    <p class="help">${fmt.format(res.values || 0)} values${mb} · no model call</p>
    <table class="batch"><tbody>${rows}</tbody></table>${more}${zip}`;
}

// ---------------------------------------------------------------- helpers

function tk(ev) {
  return `${ev.lane || 0}:${ev.n}`;
}

function shortModel(m) {
  if (!m) return "model";
  return m.replace(/^accounts\/fireworks\/(models|routers)\//, "");
}

// Shorten to whole sentences, or whole words with an ellipsis, never mid-word.
function clip(s, n) {
  s = String(s ?? "");
  if (s.length <= n) return s;
  const cut = s.slice(0, n);
  const end = cut.lastIndexOf(". ");
  if (end > n / 2) return cut.slice(0, end + 1);
  return cut.slice(0, cut.lastIndexOf(" ")) + "…";
}

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

init();
