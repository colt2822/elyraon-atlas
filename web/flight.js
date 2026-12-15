const $ = (id) => document.getElementById(id),
  put = (id, v) => ($(id).textContent = v);
const form = $("setup"),
  canvas = $("space"),
  ctx = canvas.getContext("2d"),
  slider = $("timeline");
const names = {
  A: "α Centauri A",
  A21: "α Centauri A · Akeson 2021",
  B: "α Centauri B",
  P: "Proxima Centauri",
};
const starName = (k) =>
  names[k] ?? names[String(k ?? "").toUpperCase()] ?? String(k ?? "Unknown");
const fields = [
  ["speed", "Cruise · % c", 4.6, 0.2, 20],
  ["payload", "Payload · g", 1, 0.01, 100000],
  ["offset", "Entry offset · R★", 6, 0.1, 60],
  ["pitch", "Pitch · °", 20, -75, 75],
  ["exponent", "Steering exponent", 0, 0, 60],
  ["area", "Sail area · m²", 100000, 10, 1e6],
  ["density", "Sail · mg/m²", 0.85, 0.76, 100],
  ["absorption", "Absorbed · ppm", 100, 0, 10000],
  ["emissivity", "Emissivity", 0.8, 0.01, 1],
  ["limit", "Heat limit · K", 450, 100, 3000],
];
for (const [i, [name, label, value, min, max]] of fields.entries()) {
  const el = document.createElement("label"),
    input = document.createElement("input");
  el.textContent = label;
  Object.assign(input, {
    type: "number",
    name,
    defaultValue: value,
    step: "any",
    min,
    max,
    required: true,
  });
  el.append(input);
  $(i < 5 ? "inputs" : "materials").append(el);
}
let data,
  timer,
  cruise = false,
  sky;
function mode() {
  const coast = form.elements.drive.value === "coast";
  for (const [name] of fields.slice(3)) form.elements[name].disabled = coast;
  $("optimize").disabled = coast;
}
function read() {
  const p = {
    star: form.elements.star.value,
    drive: form.elements.drive.value,
  };
  for (const [k] of fields) p[k] = form.elements[k].valueAsNumber;
  return p;
}
const fmt = (v, d = 1) =>
  v.toLocaleString("en-US", { maximumFractionDigits: d });
function stop() {
  clearInterval(timer);
  timer = null;
  put("play", "▶");
}
const paintSky = Cosmos.sky;
function sun(x,y,r) { Cosmos.sun(ctx,x,y,r); }
Cosmos.init().then(()=>{ sky=null;draw() }).catch(console.warn);
function draw() {
  if (!data) return;
  const w = canvas.clientWidth,
    h = canvas.clientHeight,
    ratio = Math.min(devicePixelRatio, 1.5);
  if (
    canvas.width !== Math.round(w * ratio) ||
    canvas.height !== Math.round(h * ratio) ||
    !sky
  ) {
    canvas.width = Math.round(w * ratio);
    canvas.height = Math.round(h * ratio);
    sky = paintSky(w, h);
  }
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  ctx.drawImage(sky, 0, 0);
  const i = +slider.value,
    f = i / +slider.max,
    e = data.encounter,
    p = data.params;
  slider.style.setProperty("--fill", f * 100 + "%");
  function line(points, c, width = 1, dashes = []) {
    ctx.beginPath();
    for (const pt of points) ctx.lineTo(...pt);
    ctx.strokeStyle = c;
    ctx.lineWidth = width;
    ctx.setLineDash(dashes);
    ctx.stroke();
    ctx.setLineDash([]);
  }
  function label(x, y, s, col = "#c6d4e9") {
    ctx.font = "11px monospace";
    ctx.textAlign = "center";
    ctx.fillStyle = col;
    ctx.fillText(s, x, y);
  }
  function probe(x, y, a) {
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate(a);
    ctx.shadowColor = "#77ffee";
    ctx.shadowBlur = 13;
    if (data.radial && (cruise || i <= 150)) {
      ctx.fillStyle = "#96f8ea";
      ctx.beginPath();
      ctx.moveTo(0, -13);
      ctx.quadraticCurveTo(12, 0, 0, 13);
      ctx.lineTo(-3, 0);
      ctx.fill();
    }
    ctx.fillStyle = "white";
    ctx.beginPath();
    ctx.arc(0, 0, 3, 0, 2 * Math.PI);
    ctx.fill();
    ctx.restore();
  }
  let values;
  if (cruise) {
    const y = h * 0.52,
      x = w * (0.13 + f * 0.74);
    line(
      [
        [w * 0.13, y],
        [w * 0.87, y],
      ],
      "#adc4e3",
      1,
      [4, 5],
    );
    line(
      [
        [w * 0.13, y],
        [x, y],
      ],
      "#83efdb",
      2,
    );
    for (let j = 0; j <= 4; j++) {
      const z = w * (0.13 + (0.74 * j) / 4);
      line(
        [
          [z, y + 18],
          [z, y + 24],
        ],
        "#a1b9cf",
      );
      label(z, y + 41, fmt((data.distance * j) / 4, 2));
    }
    sun(w * 0.13, y, 13);
    sun(w * 0.87, y, 19);
    label(w * 0.13, y - 35, "SOL");
    label(w * 0.84, y - 35, starName(p.star).toUpperCase());
    label(w / 2, y + 73, "LIGHT YEARS");
    probe(x, y, 0);
    values = [
      ["Distance", fmt(f * data.distance, 3) + " ly"],
      ["Speed", fmt(data.speed, 0) + " km/s"],
      ["Ship clock", fmt(f * data.proper, 2) + " yr"],
      ["Remaining", fmt((1 - f) * data.years, 2) + " yr"],
    ];
    put("clock", fmt(f * data.years, 2) + " yr");
  } else {
    const [time, x, y, v, temp, acc] = e.path[i];
    const dist = Math.hypot(x, y),
      cx = w * 0.52,
      cy = h * 0.55;
    const scale =
      Math.min(w * 0.41, h * 0.36) /
      Math.max(
        7,
        e.fullOrbit ? e.apoapsis * 1.06 : e.closest * 1.35,
        dist * 1.08,
      );
    const xy = ([t, a, b]) => [cx + a * scale, cy - b * scale];
    for (const n of [5, 10, 25, 50, 100, 250, 500]) {
      const r = n * scale;
      if (r < 28 || r > Math.max(w, h)) continue;
      ctx.beginPath();
      ctx.arc(cx, cy, r, 0, Math.PI * 2);
      ctx.strokeStyle = n === 5 ? "#ffbd7566" : "#abcff42d";
      ctx.lineWidth = 1;
      ctx.setLineDash([3, 5]);
      ctx.stroke();
      ctx.setLineDash([]);
      if (cx + r < w - 32) label(cx + r + 12, cy + 8, n + "R");
    }
    const trail = e.path.slice(0, i + 1).map(xy);
    line(e.path.map(xy), "#bdcee6", 1.3, [4, 5]);
    line(trail, "#71ffe423", 7);
    line(trail, "#82f8df", 2);
    sun(cx, cy, Math.max(3, scale));
    const [px, py] = xy(e.path[i]);
    probe(
      px,
      py,
      -Math.atan2(y, x) -
        (p.pitch * Math.min(1, 5.01 / dist) ** (p.exponent || 0) * Math.PI) /
          180,
    );
    const tx = Math.min(w - 55, Math.max(56, px + 46)),
      ty = py < 100 ? py + 36 : py - 26;
    line(
      [
        [px, py],
        [tx, ty + 4],
      ],
      "#97efdd80",
    );
    label(tx, ty, "PROBE", "#a4ffee");
    label(68, h - 19, "AUTO SCALE");
    values = [
      ["Radius", fmt(dist, 2) + " R★"],
      ["Speed", fmt(v, 0) + " km/s"],
      ["Sail temp", data.radial && i <= 150 ? fmt(temp, 0) + " K" : "—"],
      ["Light accel.", fmt(acc, 1) + " m/s²"],
    ];
    put("clock", fmt((time - e.path[150][0]) / 60, 1) + " min");
  }
  $("numbers").replaceChildren(
    ...values.map(([k, v]) => {
      const s = document.createElement("span"),
        b = document.createElement("strong");
      s.textContent = k;
      b.textContent = v;
      s.append(b);
      return s;
    }),
  );
}
function view(isCruise) {
  stop();
  cruise = isCruise;
  slider.max = cruise ? 300 : data.encounter.path.length - 1;
  slider.value = 150;
  put("switch", cruise ? "Encounter view" : "Cruise view");
  put(
    "subtitle",
    cruise ? "Schematic · Earth clock" : "Stellar radii · t = 0 at handoff",
  );
  draw();
}
function exact(v, d = 3) {
  return v == null ? "—" : Number(v).toFixed(d);
}
function unitFor(key) {
  if (/_percent$|probability|probability_percent/.test(key)) return " %";
  if (/_pct$/.test(key)) return " % c";
  if (/_km_s$/.test(key)) return " km/s";
  if (/_s$/.test(key)) return " s";
  if (/_days?$/.test(key)) return " days";
  if (/_years?$/.test(key)) return " years";
  if (/_K$/.test(key)) return " K";
  if (/_R$|_sun$|radius/.test(key)) return " R★";
  if (/_AU$/.test(key)) return " AU";
  if (/_g$/.test(key)) return " g";
  if (/_m_s2$|acceleration/.test(key)) return " m/s²";
  return "";
}
function compactValue(key, value) {
  if (value == null) return "UNTESTED";
  if (Array.isArray(value)) {
    if (value.length === 2 && value.every((v) => typeof v === "number"))
      return value.map((v) => fmt(v, 6) + unitFor(key)).join(" to ");
    return value.map((v) => compactValue(key, v)).join(", ");
  }
  if (typeof value === "object") {
    return Object.entries(value)
      .filter(([, v]) => v != null)
      .map(([k, v]) => k.replace(/_/g, " ") + " " + compactValue(k, v))
      .join(" · ");
  }
  if (typeof value === "number")
    return fmt(value, Math.abs(value) < 1 ? 6 : 4) + unitFor(key);
  return String(value);
}
function windowText(value, historical) {
  if (historical || value == null) return "UNTESTED";
  return compactValue("window", value);
}
const axisNames = {
  numerical: "Numerical",
  model_validity: "Model validity",
  engineering: "Engineering",
  claim: "Claim",
};
function axesLine(verdicts, historical) {
  return Object.entries(axisNames)
    .map(
      ([key, name]) =>
        name + ": " + (historical ? "UNTESTED" : verdicts?.[key] || "UNTESTED"),
    )
    .join(" · ");
}
const M13_PARAMS = Object.freeze({
  star: "a",
  drive: "sail",
  area: 100000,
  density: 0.85,
  pitch: 40,
  exponent: 10,
  absorption: 100,
  emissivity: 0.8,
  limit: 450,
  payload: 1,
  speed: 4.365173083222335,
  offset: 1.0129121632256204,
});
// Tolerances mirror the saved UI rounding (six decimals for speed and offset).
function m13Number(value) {
  if (typeof value === "number") return value;
  if (typeof value !== "string") return NaN;
  const trimmed = value.trim();
  return trimmed === "" ? NaN : Number(trimmed);
}
function m13Text(params, key) {
  const value = params[key];
  return typeof value === "string" ? value.trim().toLowerCase() : "";
}
function m13Close(params, key) {
  const want = M13_PARAMS[key];
  const got = m13Number(params[key]);
  if (!Number.isFinite(got)) return false;
  const uiRounding = key === "speed" || key === "offset" ? 5e-7 : 5e-13;
  return Math.abs(got - want) <= Math.max(uiRounding, Math.abs(want) * 1e-12);
}
function mission13Params(params) {
  if (!params || typeof params !== "object") return false;
  const star = m13Text(params, "star");
  if (star !== "a" && star !== "alpha" && star !== "alpha centauri a") return false;
  const drive = m13Text(params, "drive") || m13Text(params, "propulsion");
  if (drive !== "sail") return false;
  return [
    "area",
    "density",
    "pitch",
    "exponent",
    "absorption",
    "emissivity",
    "limit",
    "payload",
    "speed",
    "offset",
  ].every((key) => m13Close(params, key));
}
function show(r) {
  data = r;
  const p = r.params,
    e = r.encounter,
    s = r.search,
    b = r.benchmark;
  form.elements.exponent.value = 0;
  const lab = r.research;
  const model = typeof r.model === "string" ? r.model : null;
  const tag = model ? model.trim().toLowerCase() : null;
  // legacy-v4 is a superseded snapshot and is always historical, never current.
  const legacy = tag === "legacy-v4";
  const historical = !tag || legacy;
  const bound = e.status === "bound energy" || e.status === "bound";
  // Mission 13 is identified by its model tag plus the complete saved parameter
  // set, never by a single output number such as an outbound speed.
  const current = tag === "relativistic-v1" && mission13Params(p);
  const verdicts = !historical && r.evidence?.verdicts ? r.evidence.verdicts : null;
  const window = windowText(!historical && r.evidence?.window, historical);
  const probability = windowText(
    !historical && (r.evidence?.probability ?? r.evidence?.capture_probability),
    historical,
  );
  if (p.star != null) {
    const hit = [...form.elements.star.options].find(
      (o) => o.value.toLowerCase() === String(p.star).trim().toLowerCase(),
    );
    if (hit) p.star = hit.value;
  }
  for (const k in p) form.elements[k].value = p[k];
  $("download").href = "/missions/" + r.id;
  put("target", starName(p.star) + "  /  " + String(r.id).padStart(3, "0"));
  put("years", fmt(r.years, 2) + " Earth years");
  put(
    "cruise",
    fmt(r.distance, 3) +
      " ly at " +
      fmt(p.speed, 6) +
      "% c. Ship time " +
      fmt(r.proper, 3) +
      " years. " +
      fmt(r.mass, 3) +
      " g total mass. Kinetic energy " +
      r.energy.toExponential(3) +
      " J.",
  );
  const minimum =
    e.energyRatio < 0 ? Math.min(e.closest, e.gravityPeriapsis) : e.closest;
  put(
    "verdict",
    historical && lab
      ? "Historical · UNTESTED"
      : current
        ? e.status
        : bound
          ? "Simulated only"
          : e.status,
  );
  put(
    "arrival",
    (!historical
      ? "Model " +
        (model ?? "unstated") +
        " · catalog " +
        (r.catalog == null ? "UNTESTED" : compactValue("catalog", r.catalog)) +
        ". "
      : "") +
      (historical ? "Preserved archive · untested. " : "") +
      "Encounter " +
      e.status +
      ". Closest approach " +
      fmt(minimum, 4) +
      " R★. " +
      (e.energyRatio < 0
        ? "Stow " + fmt(e.stow ?? e.closest, 4) + " R★. "
        : "") +
      (e.periodDays ? "Period " + fmt(e.periodDays, 4) + " days. " : "") +
      (r.radial ? "Peak " + fmt(e.temperature) + " K. " : "") +
      (e.exit !== null
        ? "Outbound speed at infinity " + exact(e.exit) + " km/s. "
        : "") +
      (current ? "The full simulated path, including the outbound flyby leg, is drawn. " : "") +
      (p.speed >= 5 ? "High speed makes Newtonian braking approximate." : ""),
  );
  $("apply").hidden =
    !s?.best || (s.best.energyRatio < 0 && s.best.gravityPeriapsis < 5);
  put(
    "score",
    s?.best
      ? s.best.exit === null
        ? "Bound energy"
        : fmt(s.best.exit) + " km/s"
      : s
        ? "No verified match"
        : current
          ? "Re-evaluated · simulated"
          : r.radial
            ? "Ready"
            : "Coast only",
  );
  put(
    "search",
    current
      ? "Live re-evaluation with relativistic light pressure. The result, path, capture window and probability are simulated only; no verification or 27/27 claim is made. The four evidence axes are shown separately below."
      : lab
        ? "Archived Mission 001 is historical. Its 27-case grid was not re-run and is not a current verification; all four evidence axes remain UNTESTED."
        : s?.best
          ? s.screened +
            " passed screening. Rechecked " +
            s.checked +
            " finalists. Selected offset " +
            fmt(s.best.offset, 3) +
            " R★ and pitch " +
            fmt(s.best.pitch, 3) +
            "°. " +
            (s.best.exit === null
              ? "Bound energy, no escape speed."
              : "Lowest verified exit speed among finalists.")
          : "Minimize outbound energy at fixed cruise speed and sail mass, staying at least 5 R★ away and within the heat limit.",
  );
  if (s?.best && $("apply").hidden) {
    put("score", "Archived failure");
    put(
      "search",
      "The saved orbit crosses the clearance limit. Rerun with the updated optimizer.",
    );
  }
  $("evidence").hidden = false;
  put(
    "evidenceTitle",
    current
      ? "Mission 13 re-evaluation · relativistic-v1"
      : historical && lab
        ? "Archived Mission 001 · historical · UNTESTED"
        : historical
          ? "Archived mission · historical · UNTESTED"
          : "Model assessment · simulated",
  );
  put(
    "pass",
    historical && lab
      ? "Historical record · UNTESTED"
      : current
        ? (e.status === "flyby" ? "Flyby" : e.status) + " · simulated"
        : bound
          ? "Bound · simulated only"
          : e.status + " · simulated",
  );
  put(
    "margin",
    (historical
      ? "Archived data are historical and have not been re-verified."
      : bound
        ? "Bound result is simulated only, not a verified capture."
        : "Result is a simulation, not a verification.") +
      " " +
      axesLine(verdicts, historical) +
      ". Capture window: " +
      window +
      ". Probability: " +
      probability +
      ".",
  );
  put(
    "window",
    "Window: " +
      window +
      " · Probability: " +
      probability +
      (historical
        ? " · historical data are UNTESTED and were not rewritten."
        : " · unavailable axes read UNTESTED, never a pass."),
  );
  put(
    "fast",
    current
      ? "Re-evaluation entered at " +
        fmt(p.speed, 6) +
        "% c with offset " +
        fmt(p.offset, 6) +
        " R★. The encounter is a " +
        (e.status || "simulated encounter") +
        " with outbound speed " +
        (e.exit != null ? exact(e.exit) : "unavailable") +
        " km/s; no root research block is attached."
      : historical && lab
        ? "Archived legacy stress cases are historical and UNTESTED. Any archived 27 / 27 count is not a current verification."
        : bound
          ? "A negative orbital energy alone does not establish a verified capture. Numerical, model-validity, engineering and claim remain separate axes."
          : "No capture is claimed by this view.",
  );
  put(
    "method",
    historical && lab
      ? "Archived data only. The stored grid varied offset, speed and pitch. It was not re-run for this view, and no 27 / 27 verification is claimed. All four axes above remain UNTESTED."
      : current
        ? "Live re-evaluation with special-relativistic radiation pressure and Newtonian gravity; heating includes absorbed starlight, stow is instantaneous and other stars are omitted. This is a simulation of the stated model, not an experimental validation. Numerical, model-validity, engineering and claim verdicts stay separate; the capture window and probability are not supplied here."
        : "This mission carries no current evidence assessment. Numerical, model-validity, engineering and claim all read UNTESTED.",
  );
  $("cases").replaceChildren(
    ...(lab?.cases
      ? lab.cases.map((c) => {
          const d = document.createElement("div");
          d.textContent =
            "Archived · " +
            c.params.speed.toFixed(6) +
            "% c · " +
            c.params.offset.toFixed(6) +
            " R★ · " +
            c.params.pitch.toFixed(1) +
            "° → " +
            c.closest.toFixed(5) +
            " R★ · UNTESTED";
          return d;
        })
      : []),
  );
  put(
    "baseline",
    "For 0.86 mg/m² at 5 stellar radii, ATLAS estimates " +
      fmt(b.speed, 0) +
      " km/s radially versus " +
      fmt(b.table, 0) +
      " km/s in Table 2 (" +
      fmt(b.percent, 2) +
      "% higher). The " +
      fmt(b.multi, 0) +
      " km/s route uses successive assists. This simulator handles one star." +
      (r.radial
        ? " Your sail at " +
          fmt(r.sigma, 4) +
          " mg/m² gives a radial estimate of " +
          fmt(r.radial, 0) +
          " km/s at the selected star."
        : ""),
  );
  view(false);
  if (current) put("subtitle", "Simulated encounter · outbound flyby path");
  if (historical) put("subtitle", "Historical archive · untested");
  put(
    "status",
    (historical ? "Archived locally · historical · #" : "Saved locally · #") + r.id,
  );
}
async function api(url, body) {
  const res = await fetch(
    url,
    body
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }
      : {},
  );
  const r = await res.json();
  if (!res.ok) throw Error(r);
  return r;
}
async function run(id, search = false, research = false) {
  stop();
  const controls = document.querySelectorAll("input,button,select");
  const p = read();
  controls.forEach((c) => (c.disabled = true));
  put(
    "status",
    research
      ? "Re-evaluating Mission 13 · relativistic…"
      : search
        ? "Screening trajectories…"
        : "Loading…",
  );
  try {
    const r = research
      ? await api("/capture", {})
      : id
        ? await api("/missions/" + id)
        : await api("/mission", { params: p, search });
    show(r);
    const list = await api("/missions");
    $("archive").replaceChildren(
      ...list.map(
        ([n, date, k]) =>
          new Option(
            "#" + n + " · " + (window.innerWidth < 600 ? k : starName(k)),
            n,
            false,
            n === r.id,
          ),
      ),
    );
  } catch (err) {
    put("status", err.message);
  } finally {
    controls.forEach((c) => (c.disabled = false));
    mode();
  }
}
form.oninput = () => {
  mode();
  put("status", "Edited · simulate to update");
  $("apply").hidden = true;
};
form.addEventListener(
  "invalid",
  () => (form.querySelector("details").open = true),
  true,
);
form.onsubmit = (e) => {
  e.preventDefault();
  run();
};
$("optimize").onclick = () => {
  if (!form.checkValidity()) form.querySelector("details").open = true;
  if (form.reportValidity()) run(null, true);
};
$("investigate").onclick = () => run(null, false, true);
$("apply").onclick = () => {
  form.elements.exponent.value = 0;
  for (const k of ["offset", "pitch"])
    form.elements[k].value = data.search.best[k];
  run();
};
$("reset").onclick = () => {
  form.reset();
  mode();
  run();
};
$("archive").onchange = (e) => run(e.target.value);
$("switch").onclick = () => view(!cruise);
$("play").onclick = () => {
  if (!data || timer) return stop();
  if (+slider.value === +slider.max) slider.value = 0;
  put("play", "Ⅱ");
  timer = setInterval(() => {
    slider.value = +slider.value + 1;
    draw();
    if (slider.value === slider.max || document.hidden) stop();
  }, 60);
};
slider.oninput = draw;
window.onresize = draw;
api("/missions")
  .then((list) => run(list[0]?.[0]))
  .catch((e) => put("status", e.message));
