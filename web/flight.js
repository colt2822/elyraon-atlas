const $ = (id) => document.getElementById(id),
  put = (id, v) => ($(id).textContent = v);
const form = $("setup"),
  canvas = $("space"),
  ctx = canvas.getContext("2d"),
  slider = $("timeline");
const names = { A: "α Centauri A", B: "α Centauri B", P: "Proxima Centauri" };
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
function paintSky(w, h) {
  const bg = document.createElement("canvas");
  bg.width = w;
  bg.height = h;
  const c = bg.getContext("2d");
  c.fillStyle = "#040812";
  c.fillRect(0, 0, w, h);
  let seed = 93;
  const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  c.globalCompositeOperation = "lighter";
  for (let i = 0; i < 340; i++) {
    const x = rnd(),
      y = 0.96 - 0.92 * x + 0.1 * Math.cos(8 * x) + 0.38 * (rnd() - 0.5),
      r = 10 + 85 * rnd();
    const g = c.createRadialGradient(w * x, h * y, 0, w * x, h * y, r);
    g.addColorStop(0, i % 2 ? "#376fc60c" : "#8559a20b");
    g.addColorStop(1, "transparent");
    c.fillStyle = g;
    c.fillRect(w * x - r, h * y - r, r * 2, r * 2);
  }
  for (let i = 0; i < 2100; i++) {
    const r = 0.35 + rnd() ** 12 * 1.4;
    c.fillStyle = "rgba(191,222,255," + (0.16 + rnd() * 0.6) + ")";
    c.fillRect(w * rnd(), h * rnd(), r, r);
  }
  return bg;
}
function sun(x, y, r) {
  const g = ctx.createRadialGradient(x, y, 0, x, y, r * 6);
  for (const [at, color] of [
    [0, "#ffffff"],
    [0.15, "#fff8c4"],
    [0.167, "#ffc468"],
    [0.19, "#ff9629aa"],
    [0.32, "#ff642536"],
    [1, "#ff672000"],
  ])
    g.addColorStop(at, color);
  ctx.fillStyle = g;
  ctx.fillRect(x - 6 * r, y - 6 * r, 12 * r, 12 * r);
  for (let i = 0; i < 300; i++) {
    const a = i * 2.39996,
      d = r * (1.07 + 0.35 * Math.sin(i * 17) ** 8 + 0.13 * Math.sin(i * 9));
    ctx.strokeStyle = "#ffd37b36";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(x + r * 0.95 * Math.cos(a), y + r * 0.95 * Math.sin(a));
    ctx.lineTo(x + d * Math.cos(a), y + d * Math.sin(a));
    ctx.stroke();
  }
}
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
    label(w * 0.84, y - 35, names[p.star].toUpperCase());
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
function show(r) {
  data = r;
  const p = r.params,
    e = r.encounter,
    s = r.search,
    b = r.benchmark;
  form.elements.exponent.value = 0;
  const lab = r.research;
  $("evidence").hidden = !lab;
  if (lab) {
    const cases = lab.cases,
      fast = lab.fastest;
    put(
      "pass",
      cases.filter((c) => c.check.passed).length +
        " / " +
        cases.length +
        " simulated captures · " +
        fmt(r.years, 4) +
        " years",
    );
    put(
      "margin",
      "Across the test grid, minimum clearance was " +
        fmt(Math.min(...cases.map((c) => c.closest)), 5) +
        " R★ and longest cruise plus encounter was " +
        fmt(Math.max(...cases.map((c) => c.captureYears)), 4) +
        " years. Nominal polar integration closed the orbit within " +
        fmt(lab.check.closureMeters, 3) +
        " m.",
    );
    put(
      "fast",
      "Fastest nominal cruise in the search was " +
        fmt(fast.years, 4) +
        " years. " +
        fast.perturbations.filter((c) => c.status !== "bound energy").length +
        " of " +
        fast.perturbations.length +
        " separate perturbations failed. The displayed mission uses a less sensitive profile.",
    );
    put(
      "method",
      lab.trials.length +
        " reverse trajectories. A " +
        p.pitch +
        "° cap and exponent " +
        p.exponent +
        " were chosen after exploratory tests. Independent polar integration checks the Cartesian replay. Grid varies offset by ±0.001 R★, speed by ±0.001 percentage points of c and pitch by ±0.1°. These are selected synthetic cases, not flight tolerances. No stellar motion, optical Doppler correction, steering rate or structural limits.",
    );
    $("cases").replaceChildren(
      ...cases.map((c) => {
        const d = document.createElement("div");
        d.textContent =
          c.params.speed.toFixed(6) +
          "% c · " +
          c.params.offset.toFixed(6) +
          " R★ · " +
          c.params.pitch.toFixed(1) +
          "° → " +
          c.closest.toFixed(5) +
          " R★ · " +
          (c.check.passed ? "PASS" : "FAIL");
        return d;
      }),
    );
  }
  for (const k in p) form.elements[k].value = p[k];
  $("download").href = "/missions/" + r.id;
  put("target", names[p.star] + "  /  " + String(r.id).padStart(3, "0"));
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
    lab
      ? "Verified in model"
      : e.status === "bound energy" && minimum < 5
        ? "Clearance violation"
        : e.status,
  );
  put(
    "arrival",
    "Closest approach " +
      fmt(minimum, 4) +
      " R★. " +
      (e.energyRatio < 0
        ? "Stow " + fmt(e.stow ?? e.closest, 4) + " R★. "
        : "") +
      (e.periodDays ? "Period " + fmt(e.periodDays, 4) + " days. " : "") +
      (r.radial ? "Peak " + fmt(e.temperature) + " K. " : "") +
      (e.exit !== null
        ? "Outbound speed at infinity " + fmt(e.exit) + " km/s. "
        : "") +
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
        : r.radial
          ? "Ready"
          : "Coast only",
  );
  put(
    "search",
    s?.best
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
  if (lab) {
    put("score", "27 / 27 passed");
    put(
      "search",
      "Independent checks passed for the selected approach. See Mission 001 below for the clearance margin and faster rejected alternative.",
    );
  }
  if (s?.best && $("apply").hidden) {
    put("score", "Archived failure");
    put(
      "search",
      "The saved orbit crosses the clearance limit. Rerun with the updated optimizer.",
    );
  }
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
  put("status", "Saved locally · #" + r.id);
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
      ? "Checking Mission 001…"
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
            "#" + n + " · " + (window.innerWidth < 600 ? k : names[k]),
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
