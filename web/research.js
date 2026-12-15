const $ = (id) => document.getElementById(id),
  put = (id, t) => ($(id).textContent = t);
const fmt = (n, d = 2) =>
  n.toLocaleString("en-US", { maximumFractionDigits: d });
const targets = [5.01, 5.05, 5.1, 5.15, 5.2, 5.25, 5.3];
$("target").replaceChildren(
  ...targets.map((v) => new Option(v.toFixed(2) + " R★", v)),
);
let report,
  active = false;
async function api(path, body) {
  const r = await fetch(
    path,
    body
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }
      : {},
  );
  const data = await r.json();
  if (!r.ok) throw Error(data);
  return data;
}
function line(values, action) {
  const row = document.createElement(action ? "button" : "div");
  row.className = "lineup";
  for (const v of values) {
    const s = document.createElement("span");
    s.textContent = v;
    row.append(s);
  }
  if (action) row.onclick = action;
  return row;
}
function table(id, head, items, values, verdict) {
  $(id).replaceChildren(
    line(head),
    ...items.map((item) => {
      const row = line(
        values(item),
        id === "sweep"
          ? () => {
              if (active) return;
              $("target").value = String(targets[items.indexOf(item)]);
              put("status", "Queued · click Run validation");
              window.scrollTo(0, 0);
            }
          : null,
      );
      row.lastChild.className = verdict(item) === "bound" ? "ok" : "bad";
      if (id === "sweep" && Math.abs(item.stow - report.target) < 1e-5)
        row.classList.add("selected");
      return row;
    }),
  );
}
function evidenceUnit(key) {
  if (/_percent$|probability|fraction/.test(key)) return " %";
  if (/_pct$/.test(key)) return " % c";
  if (/_km_s$/.test(key)) return " km/s";
  if (/_s$/.test(key)) return " s";
  if (/_days?$/.test(key)) return " days";
  if (/_years?$/.test(key)) return " years";
  if (/_K$/.test(key)) return " K";
  if (/_R$|_sun$|radius/.test(key)) return " R★";
  if (/_AU$/.test(key)) return " AU";
  if (/light_scale/.test(key)) return " ×";
  if (/_g$/.test(key)) return " g";
  if (/_m_s2$|acceleration/.test(key)) return " m/s²";
  return "";
}
function compactEvidence(key, value) {
  if (value == null) return "UNTESTED";
  if (Array.isArray(value)) {
    if (value.length === 2 && value.every((v) => typeof v === "number"))
      return value.map((v) => fmt(v, 6) + evidenceUnit(key)).join(" to ");
    return value.map((v) => compactEvidence(key, v)).join(", ");
  }
  if (typeof value === "object") {
    return Object.entries(value)
      .filter(([, v]) => v != null)
      .map(([k, v]) => k.replace(/_/g, " ") + " " + compactEvidence(k, v))
      .join(" · ");
  }
  if (typeof value === "number")
    return fmt(value, Math.abs(value) < 1 ? 6 : 4) + evidenceUnit(key);
  return String(value);
}
function evidenceWindow(value, tested) {
  if (!tested || value == null) return "UNTESTED";
  return compactEvidence("window", value);
}
const evidenceAxes = [
  ["numerical", "Numerical"],
  ["model_validity", "Model validity"],
  ["engineering", "Engineering"],
  ["claim", "Claim"],
];
function showEvidence(r) {
  const verdicts = r.evidence?.verdicts ?? r.verdicts;
  const tested = !!verdicts;
  put(
    "evidenceState",
    tested
      ? "Current evidence · four separate axes · no single pass/fail"
      : "Historical report · UNTESTED",
  );
  $("axes").replaceChildren(
    ...evidenceAxes.map(([key, label], i) => {
      const span = document.createElement("span");
      span.dataset.axis = key;
      span.textContent =
        label +
        ": " +
        (tested ? verdicts[key] || "UNTESTED" : "UNTESTED") +
        (i < evidenceAxes.length - 1 ? " · " : "");
      return span;
    }),
  );
  const window = r.evidence?.window ?? r.window;
  const probability =
    r.evidence?.probability ??
    r.evidence?.capture_probability ??
    r.probability;
  put(
    "window",
    "Capture window: " +
      evidenceWindow(window, tested) +
      " · Probability: " +
      evidenceWindow(probability, tested) +
      (tested
        ? " · Unavailable fields read UNTESTED."
        : " · Historical reports were not rewritten."),
  );
}
function draw() {
  if (!report) return;
  const c = $("plot"),
    ctx = c.getContext("2d"),
    w = c.clientWidth,
    h = c.clientHeight;
  c.width = w * 2;
  c.height = h * 2;
  ctx.scale(2, 2);
  const j = +$("metric").value,
    t = +$("scrub").value;
  $("scrub").style.setProperty("--fill", (1 + t / 1200) * 100 + "%");
  const series = [report.original.path, report.tuned.path];
  function value(s, x) {
    const k = s.findIndex((r) => r[0] >= x);
    if (k <= 0) return (k === 0 ? s[0] : s.at(-1))[j];
    const a = s[k - 1],
      b = s[k];
    return a[j] + ((x - a[0]) / (b[0] - a[0])) * (b[j] - a[j]);
  }
  const data = series.map((s) =>
    Array.from({ length: 241 }, (_, i) => value(s, i * 5 - 1200)),
  );
  const high = Math.max(...data.flat()),
    low = Math.min(0, ...data.flat());
  const X = (x) => 56 + ((w - 72) * (x + 1200)) / 1200,
    Y = (y) => h - 28 - ((h - 44) * (y - low)) / (high - low || 1);
  ctx.font = "11px monospace";
  ctx.fillStyle = "#9cacc4";
  for (let i = 0; i <= 4; i++) {
    const v = low + ((high - low) * i) / 4,
      x = -1200 + i * 300;
    ctx.strokeStyle = "#293a4b";
    ctx.beginPath();
    ctx.moveTo(56, Y(v));
    ctx.lineTo(w - 16, Y(v));
    ctx.stroke();
    ctx.textAlign = "right";
    ctx.fillText(fmt(v, j === 6 ? 3 : 0), 50, Y(v) + 3);
    ctx.textAlign = "center";
    ctx.fillText(i === 4 ? "0" : x / 60 + "m", X(x), h - 7);
  }
  ctx.strokeStyle = "#c4e8ff77";
  ctx.beginPath();
  ctx.moveTo(X(t), 10);
  ctx.lineTo(X(t), h - 28);
  ctx.stroke();
  data.forEach((arr, k) => {
    ctx.strokeStyle = ctx.fillStyle = k ? "#83efdb" : "#ffb178";
    ctx.lineWidth = 2;
    ctx.beginPath();
    arr.forEach((v, i) => ctx.lineTo(X(i * 5 - 1200), Y(v)));
    ctx.stroke();
    ctx.beginPath();
    ctx.arc(X(t), Y(value(series[k], t)), 4, 0, Math.PI * 2);
    ctx.fill();
  });
  put("time", -t + " s before stow");
  put(
    "reading",
    "Original " +
      fmt(value(series[0], t), 4) +
      " · Retuned " +
      fmt(value(series[1], t), 4),
  );
}
$("plot").onpointermove = (e) => {
  const rect = e.target.getBoundingClientRect();
  $("scrub").value = Math.round(
    1200 * ((e.clientX - rect.left - 56) / (rect.width - 72) - 1),
  );
  draw();
};
$("scrub").oninput = $("metric").onchange = window.onresize = draw;
function show(r) {
  report = r;
  $("report").hidden = false;
  $("target").value = String(r.target);
  $("download").href = "/reports/" + r.id;
  put("original", r.original.status === "flyby" ? "Flyby" : r.original.status);
  put(
    "why",
    "At 4.36517% c the original aim leaves " +
      fmt(r.original.exit) +
      " km/s outbound. The classical model predicted capture.",
  );
  const t = r.tuned;
  put("years", fmt(t.years, 4) + " years");
  put(
    "aim",
    t.status +
      " · " +
      fmt(t.params.speed, 6) +
      "% c · offset " +
      fmt(t.params.offset, 6) +
      " R★. Orbital period " +
      fmt(t.periodDays, 4) +
      " days.",
  );
  put(
    "count",
    r.grid.filter((q) => q.status === "bound" && q.years < 100).length +
      " / 27",
  );
  put(
    "grid",
    "Sub-century captures with clearance. Smallest periapsis " +
      fmt(Math.min(...r.grid.map((q) => q.closest)), 5) +
      " R★. Material and delay tests are separate.",
  );
  table(
    "timing",
    ["Delay", "Minimum", "Outcome"],
    r.delays,
    (d) => [d.seconds + " s", fmt(d.closest, 4) + " R★", d.status],
    (d) => d.status,
  );
  table(
    "sweep",
    ["Stow", "Years", "+1s / +2s"],
    r.sweep,
    (d) => [
      d.stow.toFixed(2) + " R★",
      fmt(d.years, 4),
      d.combined.counts.join(" / "),
    ],
    (d) => (d.combined.counts[1] === 27 ? "bound" : "failed"),
  );
  table(
    "materials",
    ["Change", "Peak heat", "Outcome"],
    r.materials,
    (d) => [
      d.field === "density"
        ? d.value < 0.85
          ? "−1% mass/m²"
          : "+1% mass/m²"
        : d.field === "absorption"
          ? d.value + " ppm"
          : "ε = " + d.value,
      fmt(d.peak, 1) + " K",
      d.status,
    ],
    (d) => d.status,
  );
  put(
    "math",
    "Two force calculations agreed across " +
      r.checks.count +
      " cases. Worst scaled difference " +
      r.checks.worst.toExponential(2) +
      ". One orbit closed within " +
      fmt(t.closure, 2) +
      " m. The solvers share the physical assumptions.",
  );
  put(
    "load",
    "Peak sampled photon acceleration " +
      fmt(t.peakAcceleration / 9.80665, 0) +
      " g. The 1 g payload alone needs about " +
      fmt(t.peakAcceleration * 0.001, 1) +
      " N of support. Peak commanded rotation " +
      fmt(t.peakRate, 4) +
      "°/s. Strength and actuator limits are unverified.",
  );
  put(
    "motion",
    "Linear drift of the AB barycenter over this cruise is about " +
      fmt(r.motion.transverseAU, 0) +
      " AU across the sky and " +
      fmt(-r.motion.radialAU, 0) +
      " AU toward us. The simulated star is fixed. No moving-target interception is claimed.",
  );
  showEvidence(r);
  put("status", "#" + r.id + " · " + r.stamp + " UTC");
  draw();
}
async function refresh(id) {
  const rows = await api("/reports");
  $("history").replaceChildren(
    ...rows.map(
      ([n, stamp, d]) =>
        new Option("#" + n + " · " + d + " R★ · " + stamp, n, false, id === n),
    ),
  );
  if (rows.length) show(await api("/reports/" + (id || rows[0][0])));
  else put("status", "Choose a radius to begin");
}
async function work(fn) {
  active = true;
  for (const name of ["history", "target", "run"]) $(name).disabled = true;
  try {
    await fn();
  } catch (err) {
    put("status", err.message);
  } finally {
    active = false;
    for (const name of ["history", "target", "run"]) $(name).disabled = false;
  }
}
$("history").onchange = (e) => work(() => refresh(+e.target.value));
$("run").onclick = () =>
  work(async () => {
    const bar = document.querySelector("progress");
    bar.hidden = false;
    bar.value = 0;
    put("status", "Starting…");
    let done = false;
    const timer = setInterval(async () => {
      try {
        const [name, i] = await api("/progress");
        if (!done) {
          put("status", name + " · " + i + "/50");
          bar.value = i;
        }
      } catch {}
    }, 450);
    try {
      const id = await api("/validate", { target: +$("target").value });
      done = true;
      await refresh(id);
    } finally {
      done = true;
      clearInterval(timer);
      bar.hidden = true;
    }
  });
work(() => refresh());
