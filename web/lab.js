const KINDS = ["foundry", "settlement", "workflow", "orbit", "mars"];
const $ = (id) => document.getElementById(id);
let examples = {};
let kind = KINDS[0];
let checkpoint = null;

function say(text, bad) {
  $("status").textContent = text;
  $("status").style.color = bad ? "#ff8f8f" : "";
}

let generation = 0;

function invalidate() {
  generation++;
  checkpoint = null;
  $("run").disabled = $("step").disabled = false;
  say("Ready.");
}

function pick(next) {
  invalidate();
  kind = next;
  for (const b of $("kinds").querySelectorAll("button"))
    b.setAttribute("aria-pressed", String(b.dataset.kind === kind));
  $("settings").value = JSON.stringify(examples[kind] ?? {}, null, 2);
  $("step").hidden = kind !== "workflow";
  $("summary").textContent = "";
  $("rows").textContent = "";
  $("assumptions").textContent = "";
  $("extra").textContent = "";
}

function table(rows) {
  const t = $("rows");
  t.textContent = "";
  if (!Array.isArray(rows) || !rows.length) return;
  const keys = Object.keys(rows[0]);
  const head = t.insertRow();
  for (const k of keys) {
    const th = document.createElement("th");
    th.textContent = k;
    head.appendChild(th);
  }
  for (const row of rows.slice(0, 200)) {
    const tr = t.insertRow();
    for (const k of keys) {
      const v = row[k];
      tr.insertCell().textContent =
        typeof v === "object" && v !== null ? JSON.stringify(v) : String(v);
    }
  }
}

function show(result) {
  const box = $("summary");
  box.textContent = "";
  const add = (label, value) => {
    const span = document.createElement("span");
    const b = document.createElement("b");
    b.textContent = label + " ";
    span.append(b, String(value));
    box.appendChild(span);
  };
  add("Status", result.status);
  add("Rows", result.rows.length);
  if (result.job_id !== undefined) add("Job", result.job_id);
  if (result.done !== undefined) add("Done", result.done);
  for (const [k, v] of Object.entries(result.metrics || {})) add(k, v);
  table(result.rows);
  $("assumptions").textContent = "";
  for (const a of result.assumptions || []) {
    const li = document.createElement("li");
    li.textContent = a;
    $("assumptions").appendChild(li);
  }
  const { metrics, rows, assumptions, status, ...extra } = result;
  $("extra").textContent = JSON.stringify(extra, (k, v) => (k === "checkpoint" ? undefined : v), 2);
  checkpoint = result.checkpoint ?? null;
}

async function send(step) {
  let settings;
  try {
    settings = JSON.parse($("settings").value);
  } catch {
    return say("Settings must be valid JSON.", true);
  }
  const request = ++generation;
  const body = { kind, settings };
  if (!step && kind === "workflow") body.steps = 64;
  if (step) Object.assign(body, { steps: 1 }, checkpoint ? { checkpoint } : {});
  say(step ? "Stepping…" : "Running…");
  $("run").disabled = $("step").disabled = true;
  try {
    const res = await fetch("/lab/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const result = await (res.ok ? res.json() : res.text());
    if (request !== generation) return;
    if (!res.ok) return say(result || `HTTP ${res.status}`, true);
    show(result);
    $("step").disabled = !!result.done;
    say(result.done === false ? "Next node · " + checkpoint.phase :
      result.status === "ok" ? "Done." : result.status);
  } catch {
    if (request === generation) say("Could not reach the lab server.", true);
  } finally {
    if (request === generation) {
      $("run").disabled = false;
      $("step").disabled = !!checkpoint?.done;
    }
  }
}

async function boot() {
  try {
    const res = await fetch("/lab/examples");
    if (!res.ok) throw new Error();
    examples = await res.json();
  } catch {
    return say("Examples unavailable.", true);
  }
  for (const k of KINDS) {
    if (!(k in examples)) continue;
    const b = document.createElement("button");
    b.type = "button";
    b.dataset.kind = k;
    b.textContent = k;
    b.addEventListener("click", () => pick(k));
    $("kinds").appendChild(b);
  }
  const first = KINDS.find((k) => k in examples) || KINDS[0];
  if (first in examples) pick(first);
  else say("No studies available yet.");
  say("Ready.");
}

$("settings").addEventListener("input", invalidate);
$("reset").addEventListener("click", () => pick(kind));
$("run").addEventListener("click", () => send(false));
$("step").addEventListener("click", () => send(true));
boot();
