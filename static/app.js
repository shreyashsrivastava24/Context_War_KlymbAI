const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fine = matchMedia("(pointer: fine)").matches;
const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;

const state = { caseId: "custom", expected: null, view: "list", mode: "rules", last: null, aiAvailable: false };

/* ------------------------------------------------------------------ smooth scroll */
let lenis = null;
if (!reduce) {
  import("https://cdn.jsdelivr.net/npm/lenis@1.1.13/+esm")
    .then(({ default: Lenis }) => {
      lenis = new Lenis({ lerp: 0.09, smoothWheel: true });
      const raf = (t) => { lenis.raf(t); requestAnimationFrame(raf); };
      requestAnimationFrame(raf);
      // nested scroll areas keep their own wheel
      $$(".docs, .json, pre").forEach((el) => el.setAttribute("data-lenis-prevent", ""));
    })
    .catch(() => {});
}
document.addEventListener("click", (e) => {
  const a = e.target.closest('a[href^="#"]');
  if (!a) return;
  const t = $(a.getAttribute("href"));
  if (!t) return;
  e.preventDefault();
  lenis ? lenis.scrollTo(t, { offset: -20, duration: 1.4 }) : t.scrollIntoView({ behavior: "smooth" });
});

/* ------------------------------------------------------------------ hero intro */
$$(".split").forEach((el) => {
  el.innerHTML = [...el.textContent].map((c, i) => `<span class="char" style="transition-delay:${0.15 + i * 0.05}s">${c === " " ? "&nbsp;" : esc(c)}</span>`).join("");
});
requestAnimationFrame(() => setTimeout(() => document.documentElement.classList.add("loaded"), 60));

/* ------------------------------------------------------------------ reveal + counters */
const io = new IntersectionObserver((entries) => {
  for (const e of entries) {
    if (!e.isIntersecting) continue;
    e.target.classList.add("in");
    $$("[data-count]", e.target).forEach((el) => countUp(el));
    io.unobserve(e.target);
  }
}, { threshold: 0.15, rootMargin: "0px 0px -6% 0px" });
$$(".reveal").forEach((el) => io.observe(el));

function countUp(el, to = +el.dataset.count, dur = 1400) {
  const t0 = performance.now();
  const step = (t) => {
    const p = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - p, 4);
    el.textContent = Math.round(to * e);
    if (p < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

/* ------------------------------------------------------------------ cursor + magnetic + tilt */
if (fine && !reduce) {
  const cur = $(".cursor"), label = $(".cursor-label");
  let x = innerWidth / 2, y = innerHeight / 2, cx = x, cy = y;
  addEventListener("pointermove", (e) => { x = e.clientX; y = e.clientY; });
  (function loop() {
    cx += (x - cx) * 0.2; cy += (y - cy) * 0.2;
    cur.style.transform = `translate3d(${cx}px, ${cy}px, 0)`;
    requestAnimationFrame(loop);
  })();
  document.addEventListener("pointerover", (e) => {
    const t = e.target.closest("a, button, [data-cursor], .chip, .rec, .ev-chip");
    cur.classList.toggle("hover", !!t && !!t.dataset.cursor);
    label.textContent = t?.dataset.cursor || "";
    cur.style.transform += "";
    cur.style.opacity = t && !t.dataset.cursor ? ".45" : "";
  });
  $$(".magnetic").forEach((b) => {
    b.addEventListener("pointermove", (e) => {
      const r = b.getBoundingClientRect();
      b.style.transform = `translate(${(e.clientX - r.left - r.width / 2) * 0.25}px, ${(e.clientY - r.top - r.height / 2) * 0.35}px)`;
    });
    b.addEventListener("pointerleave", () => (b.style.transform = ""));
  });
  $$(".tilt").forEach((c) => {
    c.addEventListener("pointermove", (e) => {
      const r = c.getBoundingClientRect(), px = (e.clientX - r.left) / r.width - 0.5, py = (e.clientY - r.top) / r.height - 0.5;
      c.style.transform = `perspective(900px) rotateY(${px * 8}deg) rotateX(${-py * 8}deg) translateY(-4px)`;
    });
    c.addEventListener("pointerleave", () => (c.style.transform = ""));
  });
} else {
  $(".cursor")?.remove();
}

/* ------------------------------------------------------------------ nav + pipeline progress */
let lastY = 0;
const nav = $(".nav"), bar = $("#pipe-bar");
addEventListener("scroll", () => {
  const y = scrollY;
  nav.classList.toggle("scrolled", y > 40);
  nav.classList.toggle("hide", y > lastY && y > 400);
  lastY = y;
  const how = $("#how"), r = how.getBoundingClientRect();
  const p = Math.max(0, Math.min(1, (innerHeight * 0.5 - r.top) / r.height));
  bar.style.width = `${p * 100}%`;
  $$(".step").forEach((s) => {
    const sr = s.getBoundingClientRect();
    s.classList.toggle("active", sr.top < innerHeight * 0.55 && sr.bottom > innerHeight * 0.3);
  });
  const ids = ["rules", "how", "playground"];
  let cur = null;
  for (const id of ids) if ($("#" + id).getBoundingClientRect().top < innerHeight * 0.4) cur = id;
  $$(".nav-links a").forEach((a) => a.classList.toggle("active", a.getAttribute("href") === "#" + cur));
}, { passive: true });

/* ------------------------------------------------------------------ toast */
let toastT;
function toast(msg, err = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.toggle("err", err);
  t.classList.add("show");
  clearTimeout(toastT);
  toastT = setTimeout(() => t.classList.remove("show"), 2600);
}

/* ------------------------------------------------------------------ health */
fetch("/api/health").then((r) => r.json()).then((h) => {
  state.aiAvailable = !!h.ai?.available;
  state.aiName = h.ai?.provider === "gemini" ? "Gemini" : "Claude";
  const pill = $("#ai-pill");
  pill.classList.add(state.aiAvailable ? "on" : "off");
  pill.querySelector("b").textContent = state.aiAvailable ? `AI · ${h.ai.model}` : "AI off · rules + ML";
  pill.title = state.aiAvailable ? `${state.aiName} is available for hybrid / AI modes` : (h.ai?.error || "Set GEMINI_API_KEY in .env, or install anthropic and sign in");
  if (!state.aiAvailable) $$('.mode button:not([data-mode="rules"])').forEach((b) => { b.disabled = true; b.title += " (needs an AI key: GEMINI_API_KEY in .env)"; });
  if (state.aiAvailable) { const b = $('.mode button[data-mode="ai"]'); if (b) b.textContent = state.aiName; }
}).catch(() => {});

/* ------------------------------------------------------------------ editor */
const docsEl = $("#docs"), jsonEl = $("#json"), qEl = $("#question");

function autosize(t) { t.style.height = "auto"; t.style.height = t.scrollHeight + "px"; }
function docRow(d = { id: "", text: "" }, delay = 0) {
  const row = document.createElement("div");
  row.className = "doc-row";
  row.style.animationDelay = `${delay}s`;
  row.innerHTML = `<input type="text" value="${esc(d.id)}" aria-label="Record ID" placeholder="ID">
    <textarea rows="1" aria-label="Record text" placeholder="Record text…">${esc(d.text)}</textarea>
    <button class="del" title="Remove record" aria-label="Remove record">×</button>`;
  const ta = row.querySelector("textarea");
  ta.addEventListener("input", () => { autosize(ta); });
  row.querySelector(".del").addEventListener("click", () => { row.remove(); updateCount(); });
  requestAnimationFrame(() => autosize(ta));
  return row;
}
function setDocs(docs) {
  docsEl.innerHTML = "";
  docs.forEach((d, i) => docsEl.appendChild(docRow(d, Math.min(i * 0.025, 0.6))));
  updateCount();
}
function readDocs() {
  return $$(".doc-row", docsEl).map((r) => ({ id: r.querySelector("input").value.trim(), text: r.querySelector("textarea").value.trim() }))
    .filter((d) => d.id || d.text);
}
function updateCount() {
  const n = $$(".doc-row", docsEl).length;
  $("#doc-count").textContent = `${n} record${n === 1 ? "" : "s"}`;
}
$("#add-doc").addEventListener("click", () => {
  const ids = new Set(readDocs().map((d) => d.id));
  let k = ids.size + 1;
  while (ids.has("D" + k)) k++;
  const row = docRow({ id: "D" + k, text: "" });
  docsEl.appendChild(row);
  updateCount();
  row.querySelector("textarea").focus();
  docsEl.scrollTop = docsEl.scrollHeight;
});

/* ------------------------------------------------------------------ upload */
const upEl = $("#upload"), upInput = $("#upload-input"), upTitle = $("#upload-title");
async function uploadFiles(files) {
  files = [...files];
  if (!files.length) return;
  upEl.classList.add("busy");
  upTitle.textContent = files.length > 1 ? `Reading ${files.length} files…` : `Reading ${files[0].name}…`;
  const keep = $("#upload-keep").checked;
  const docs = keep ? readDocs() : [];
  let question = "", added = 0;
  const failed = [];
  for (const f of files) {
    try {
      const res = await fetch(`/api/upload?filename=${encodeURIComponent(f.name)}`, { method: "POST", body: f });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
      const used = new Set(docs.map((d) => d.id));
      for (const d of data.documents) {
        let id = d.id, k = 2;
        while (used.has(id)) id = `${d.id}-${k++}`;  // two files may both use D1
        used.add(id);
        docs.push({ id, text: d.text });
        added++;
      }
      question = question || data.question;
    } catch (e) {
      failed.push(`${f.name}: ${e.message}`);
    }
  }
  upEl.classList.remove("busy");
  upTitle.textContent = "Upload a document";
  upInput.value = "";
  if (added) {
    state.caseId = "upload";
    state.expected = null;
    $$(".chip").forEach((x) => x.classList.remove("on"));
    if (question) qEl.value = question;
    setDocs(docs);
    if (state.view === "json") jsonEl.value = JSON.stringify({ case_id: state.caseId, question: qEl.value.trim(), documents: docs }, null, 2);
    toast(`${added} record${added === 1 ? "" : "s"} loaded` + (question ? " + question" : "") + (failed.length ? ` · ${failed.length} file failed` : ""));
    if (!question && !qEl.value.trim()) qEl.focus();
  } else {
    toast(failed[0] || "No records found", true);
  }
}
upEl.addEventListener("click", () => upInput.click());
upEl.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); upInput.click(); } });
upInput.addEventListener("change", () => uploadFiles(upInput.files));
// a file dropped beside the panel must not make the browser leave the page to open it
addEventListener("dragover", (e) => { if (e.dataTransfer?.types?.includes("Files")) e.preventDefault(); });
addEventListener("drop", (e) => { if (e.dataTransfer?.types?.includes("Files")) e.preventDefault(); });
// drop anywhere on the case panel
const inPanel = $("#input-panel");
let dragDepth = 0;
inPanel.addEventListener("dragenter", (e) => { if (e.dataTransfer?.types?.includes("Files")) { e.preventDefault(); dragDepth++; upEl.classList.add("drag"); } });
inPanel.addEventListener("dragover", (e) => { if (e.dataTransfer?.types?.includes("Files")) e.preventDefault(); });
inPanel.addEventListener("dragleave", () => { if (--dragDepth <= 0) { dragDepth = 0; upEl.classList.remove("drag"); } });
inPanel.addEventListener("drop", (e) => {
  if (!e.dataTransfer?.files?.length) return;
  e.preventDefault();
  dragDepth = 0;
  upEl.classList.remove("drag");
  uploadFiles(e.dataTransfer.files);
});

/* ------------------------------------------------------------------ custom CGPA cutoff */
const ccOn = $("#cc-on"), ccOp = $("#cc-op"), ccVal = $("#cc-val"), ccRange = $("#cc-range");
ccOn.addEventListener("change", () => $("#cc").classList.toggle("on", ccOn.checked));
ccRange.addEventListener("input", () => { ccVal.value = (+ccRange.value).toFixed(1); });
ccVal.addEventListener("input", () => { if (ccVal.value !== "") ccRange.value = ccVal.value; });
function customCriteria() {
  const v = parseFloat(ccVal.value);
  if (!ccOn.checked || Number.isNaN(v)) return null;
  return { cgpa: { op: ccOp.value, value: v } };
}

function currentCase() {
  const cc = customCriteria();
  let c;
  if (state.view === "json") {
    const j = JSON.parse(jsonEl.value);
    c = { case_id: j.case_id || state.caseId, question: j.question || "", documents: j.documents || [] };
  } else {
    c = { case_id: state.caseId, question: qEl.value.trim(), documents: readDocs() };
  }
  if (cc) c.custom_criteria = cc;
  return c;
}

$$('.seg[role="tablist"] button').forEach((b) => b.addEventListener("click", () => {
  const v = b.dataset.view;
  if (v === state.view) return;
  try {
    if (v === "json") {
      jsonEl.value = JSON.stringify(currentCase(), null, 2);
    } else {
      const c = JSON.parse(jsonEl.value);
      qEl.value = c.question || "";
      setDocs(Array.isArray(c.documents) ? c.documents.map((d, i) => typeof d === "string" ? { id: `D${i + 1}`, text: d } : { id: d.id ?? `D${i + 1}`, text: d.text ?? d.content ?? "" }) : []);
    }
  } catch { toast("That JSON doesn't parse yet", true); return; }
  state.view = v;
  $$('.seg[role="tablist"] button').forEach((x) => { x.classList.toggle("on", x === b); x.setAttribute("aria-selected", x === b); });
  jsonEl.classList.toggle("hidden", v !== "json");
  docsEl.classList.toggle("hidden", v === "json");
  $(".docs-meta").classList.toggle("hidden", v === "json");
  qEl.closest(".field").classList.toggle("hidden", v === "json");
}));

$$(".mode button").forEach((b) => b.addEventListener("click", () => {
  state.mode = b.dataset.mode;
  $$(".mode button").forEach((x) => x.classList.toggle("on", x === b));
}));

/* ------------------------------------------------------------------ presets */
async function loadSample(name, chip) {
  try {
    const c = await fetch(`/api/samples/${name}`).then((r) => r.json());
    state.caseId = c.case_id;
    state.expected = c.expected || null;
    qEl.value = c.question;
    setDocs(c.documents);
    if (state.view === "json") jsonEl.value = JSON.stringify({ case_id: c.case_id, question: c.question, documents: c.documents }, null, 2);
    $$(".chip").forEach((x) => x.classList.toggle("on", x === chip));
    return c;
  } catch { toast("Couldn't load that sample", true); }
}
fetch("/api/samples").then((r) => r.json()).then(({ presets }) => {
  const box = $("#presets");
  const all = [...presets, { name: "random", title: "Random 30-record packet", blurb: "A fresh generated case with distractors." }];
  all.forEach((p, i) => {
    const b = document.createElement("button");
    b.className = "chip" + (p.name === "random" ? " random" : "");
    b.setAttribute("role", "listitem");
    b.title = p.blurb;
    b.innerHTML = `${esc(p.title)}<small>${esc(p.blurb)}</small>`;
    b.addEventListener("click", async () => { await loadSample(p.name, b); run(); });
    box.appendChild(b);
    if (i === 0) loadSample(p.name, b).then(run);
  });
});

/* ------------------------------------------------------------------ run */
const LABEL = { eligible: "Eligible", ineligible: "Ineligible", insufficient_info: "Insufficient info" };
async function run() {
  let body;
  try { body = currentCase(); } catch { toast("Fix the JSON first", true); return; }
  if (!body.documents.length) { toast("Add at least one record", true); return; }
  const btn = $("#run");
  btn.classList.add("loading");
  btn.querySelector("span").textContent = state.mode === "rules" ? "Running" : `Asking ${state.aiName || "AI"}`;
  try {
    const res = await fetch(`/api/context-war?mode=${state.mode}&explain=true`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const r = await res.json();
    state.last = r;
    let sc = null;
    if (state.expected && body.case_id === state.caseId) {
      sc = await fetch("/api/score", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ decision: r.decision, evidence: r.evidence, expected: state.expected }) }).then((x) => x.json());
    }
    render(r, body, sc);
    window.CW_SCENE?.setResult(r.documents, r.decision);
  } catch (e) {
    toast("Agent failed: " + e.message, true);
  } finally {
    btn.classList.remove("loading");
    btn.querySelector("span").textContent = "Run agent";
  }
}
$("#run").addEventListener("click", run);
document.addEventListener("keydown", (e) => { if ((e.ctrlKey || e.metaKey) && e.key === "Enter") { e.preventDefault(); run(); } });

function render(r, body, sc) {
  $("#empty").classList.add("hidden");
  const res = $("#result");
  res.classList.remove("hidden");
  res.style.animation = "none"; void res.offsetWidth; res.style.animation = "";

  const v = $("#verdict");
  v.className = "verdict " + r.decision;
  v.innerHTML = LABEL[r.decision].split(" ").map((w, i) => `<span class="w" style="animation-delay:${i * 0.08}s">${w}</span>`).join(" ");
  $("#reason").textContent = r.reason;

  const box = $("#score-box");
  if (sc) {
    box.classList.remove("hidden");
    countUp($("#score"), Math.round(sc.total), 1100);
    $("#score-detail").textContent = sc.valid ? `decision ${sc.decision} + evidence ${sc.evidence}` : "invalid response";
  } else {
    box.classList.add("hidden");
  }

  $("#ev").innerHTML = r.evidence.map((id, i) => `<span class="ev-chip" data-id="${esc(id)}" style="animation-delay:${0.2 + i * 0.08}s" title="Jump to ${esc(id)}">${esc(id)}</span>`).join("");
  $$(".ev-chip").forEach((c) => c.addEventListener("click", () => {
    const el = document.getElementById("rec-" + c.dataset.id);
    if (!el) return;
    lenis ? lenis.scrollTo(el, { offset: -160 }) : el.scrollIntoView({ behavior: "smooth", block: "center" });
    el.classList.remove("flash"); void el.offsetWidth; el.classList.add("flash");
  }));

  const tb = $("#crit tbody");
  tb.innerHTML = r.criteria.length ? r.criteria.map((c) => {
    const req = c.op === "in" ? `${c.label}: ${[].concat(c.required).join(", ")}` : `${c.label} ${c.op} ${c.required}`;
    const tag = c.custom ? `<span class="st custom-tag">custom</span>` : "";
    return `<tr><td>${esc(req)}${tag}</td><td>${esc(c.value ?? "—")}</td><td class="src">${esc([c.custom ? null : c.policy_id, ...(c.source || [])].filter(Boolean).filter((x, i, a) => a.indexOf(x) === i).join(", "))}</td><td><span class="st ${c.status}">${esc(c.status.replace("_", " "))}</span></td></tr>`;
  }).join("") : `<tr><td colspan="4" class="muted">No measurable criteria found for this drive.</td></tr>`;

  renderRecords(r, body);
}

function renderRecords(r, body) {
  const text = Object.fromEntries(body.documents.map((d, i) => [String(d.id ?? `D${i + 1}`), d.text ?? d.content ?? ""]));
  const showIrr = $("#show-irr").checked;
  const order = { cited: 0, policy: 1, record: 2, superseded: 3, unofficial: 4, irrelevant: 5 };
  const docs = [...r.documents].sort((a, b) => order[a.role] - order[b.role]);
  const hidden = docs.filter((d) => d.role === "irrelevant").length;
  $("#records").innerHTML = docs.filter((d) => showIrr || d.role !== "irrelevant").map((d, i) => {
    const facts = Object.entries(d.kind === "policy" ? d.criteria : d.facts).map(([k, v]) =>
      `<span>${esc(k)} ${Array.isArray(v) ? esc(v[0] + " " + [].concat(v[1]).join("/")) : esc(v)}</span>`).join("");
    const kind = d.kind === "policy" ? `${d.status} policy` : d.kind;
    return `<article class="rec ${d.role}" id="rec-${esc(d.id)}" style="animation-delay:${Math.min(i * 0.03, 0.6)}s">
      <div class="rec-top"><span class="rec-id">${esc(d.id)}</span><span class="rec-kind">${esc(kind)}</span></div>
      <p>${esc(text[d.id] || "")}</p>
      ${facts ? `<div class="facts">${facts}</div>` : ""}
      <div class="rec-note">${esc(d.note || d.role)}${d.supersedes?.length ? ` · replaces ${esc(d.supersedes.join(", "))}` : ""}</div>
      <div class="conf" title="classifier confidence ${Math.round(d.confidence * 100)}% · ${esc(d.classified_by)}"><i style="width:${Math.round(d.confidence * 100)}%"></i></div>
    </article>`;
  }).join("") + (!showIrr && hidden ? `<p class="muted" style="grid-column:1/-1;font-size:14px">${hidden} irrelevant record${hidden > 1 ? "s" : ""} hidden (other students, other drives, notices).</p>` : "");
}
$("#show-irr").addEventListener("change", () => { if (state.last) renderRecords(state.last, currentCase()); });
