"use strict";
const $ = (id) => document.getElementById(id),
  put = (id, text) => ($(id).textContent = text);
const { sin, cos, PI, hypot, atan2, sqrt, min, max, abs, floor, exp } = Math;
const turn = 2 * PI,
  rad = PI / 180,
  au = 149597870.7,
  dayMs = 86400000,
  epoch = 2440588;
const dayOf = (s) => Date.parse(s + "T00:00Z") / dayMs + epoch;
const dateOf = (day) =>
  new Date((day - epoch) * dayMs).toISOString().slice(0, 10);
const first = dayOf("1800-01-01"),
  last = dayOf("2050-12-31");
const clamp = (v, a, b) => max(a, min(b, v)),
  length = (v) => hypot(...v),
  distance = (a, b) => length(a.map((x, i) => x - b[i]));
const info = [
  ["Mercury", "Rocky planet", 2439.4, 3.7, 0.2408467, 4.25, 5, "#cabfb5"],
  ["Venus", "Rocky planet", 6051.8, 8.87, 0.61519726, 10.36, 7, "#f3ce90"],
  ["Earth", "Rocky planet", 6371.0084, 9.8, 1.0000174, 11.19, 8, "#65baff"],
  ["Mars", "Rocky planet", 3389.5, 3.71, 1.8808476, 5.03, 7, "#fc9062"],
  ["Jupiter", "Gas giant", 69911, 24.79, 11.862615, 60.2, 17, "#efbd96"],
  ["Saturn", "Gas giant", 58232, 10.44, 29.447498, 36.09, 14, "#f6d699"],
  ["Uranus", "Ice giant", 25362, 8.87, 84.016846, 21.38, 11, "#96ebe8"],
  ["Neptune", "Ice giant", 24622, 11.15, 164.79132, 23.56, 11, "#779eff"],
  ["Pluto", "Dwarf planet", 1188.3, 0.62, 247.92065, 1.21, 5, "#dfc6b6"],
];
let db,
  day,
  selected = 5,
  source = 2,
  yaw = 0.5,
  tilt = 0.87,
  zoom = 1,
  timer,
  nearDay,
  points = [],
  drag,
  sky;
function pluto(jd) {
  const i = clamp(Number(dateOf(jd + 0.5).slice(0, 4)) - 1800, 0, 250);
  const a = db.pluto[i],
    b = db.pluto[i + 1],
    dt = b[0] - a[0],
    t = (jd - a[0]) / dt;
  return [1, 2, 3].map(
    (k) =>
      (1 + 2 * t) * (1 - t) ** 2 * a[k] +
      t * (1 - t) ** 2 * dt * a[k + 3] +
      t * t * (3 - 2 * t) * b[k] +
      t * t * (t - 1) * dt * b[k + 3],
  );
}
function orbit(i, jd) {
  const el = db.elements[i],
    T = (jd - 2451545) / 36525;
  const [a, e, I, L, peri, node] = el
    .slice(0, 6)
    .map((x, j) => (x + T * el[j + 6]) * (j < 2 ? 1 : rad));
  const w = peri - node,
    p = cos(w),
    q = sin(w),
    A = cos(node),
    B = sin(node),
    ci = cos(I),
    si = sin(I);
  const at = (E) => {
    const x = a * (cos(E) - e),
      y = a * sqrt(1 - e * e) * sin(E);
    const u = p * x - q * y,
      v = q * x + p * y;
    return [A * u - B * ci * v, B * u + A * ci * v, si * v];
  };
  const M = (L - peri) % turn;
  let E = M;
  for (let n = 0; n < 7; n++) E -= (E - e * sin(E) - M) / (1 - e * cos(E));
  return { at, pos: at(E), ecc: e };
}
function pos(i, jd) {
  return i === 8 ? pluto(jd) : orbit(i, jd).pos;
}
function light(jd) {
  return (distance(pos(source, jd), pos(selected, jd)) * au) / 299792.458;
}
function random(seed) {
  return () => (seed = (seed * 16807) % 2147483647) / 2147483647;
}
function layer(w, h) {
  const c = document.createElement("canvas");
  c.width = w;
  c.height = h;
  return c;
}
function plane(id) {
  const el = $(id),
    w = el.clientWidth,
    h = el.clientHeight,
    s = min(1.6, devicePixelRatio);
  if (el.width !== Math.round(w * s) || el.height !== Math.round(h * s)) {
    el.width = Math.round(w * s);
    el.height = Math.round(h * s);
  }
  const ctx = el.getContext("2d");
  ctx.setTransform(s, 0, 0, s, 0, 0);
  ctx.clearRect(0, 0, w, h);
  return [ctx, w, h];
}
const surfaces = [],
  textures = [],
  longitudes = Array(9).fill(0);
function planet(i) {
  if (textures[i]) return textures[i];
  const c = layer(72, 72),
    ctx = c.getContext("2d");
  ctx.fillStyle = info[i][7];
  ctx.beginPath();
  ctx.arc(36, 36, 30, 0, turn);
  ctx.fill();
  return (textures[i] = c);
}
function projectGlobe(i, quick = false) {
  if (!surfaces[i]) return;
  textures[i] = Cosmos.globe(i, surfaces[i], longitudes[i], quick ? 220 : 460);
  const canvas = $("bodies").children[i].querySelector("canvas");
  const g = canvas.getContext("2d");
  g.clearRect(0, 0, 72, 72);
  g.drawImage(textures[i], 0, 0, 72, 72);
}
async function upgrade() {
  const canvas = $("portrait");
  canvas.style.pointerEvents = "auto";
  canvas.style.cursor = "grab";
  canvas.style.touchAction = "pan-y";
  canvas.title = "Click to inspect · Drag to rotate";
  const modal = $("detail"),
    close = $("closeGlobe"),
    angle = $("lightAngle");
  let offset = null,
    frame = 0,
    bg;
  function detail(quick = false) {
    if (!modal.open) return;
    const [g, w, h] = plane("closeGlobe");
    if (!bg || bg.width !== w || bg.height !== h) bg = background(w, h);
    g.drawImage(bg, 0, 0);
    const side = min(w, h * (selected === 5 ? 1.75 : 1));
    const globe = Cosmos.globe(
      selected,
      surfaces[selected],
      longitudes[selected],
      quick ? 300 : min(960, Math.ceil(side * 1.45)),
      +angle.value,
    );
    g.drawImage(globe, (w - side) / 2, (h - side) / 2, side, side);
  }
  function preview() {
    if (!frame)
      frame = requestAnimationFrame(() => {
        frame = 0;
        detail(true);
      });
  }
  function finish() {
    cancelAnimationFrame(frame);
    frame = 0;
    offset = null;
    detail();
  }
  function inspect() {
    if (!surfaces[selected] || modal.open) return;
    stop();
    $("closeName").textContent = info[selected][0];
    angle.value = 56;
    $("angleValue").textContent = "56°";
    modal.showModal();
    close.focus();
    detail();
  }
  $("exitDetail").onclick = () => modal.close();
  modal.onclose = () => {
    finish();
    bg = null;
    projectGlobe(selected);
    portrait();
    render();
  };
  close.onpointerdown = (e) => {
    offset = e.clientX;
    close.setPointerCapture(e.pointerId);
  };
  close.onpointermove = (e) => {
    if (offset === null) return;
    longitudes[selected] -=
      ((e.clientX - offset) * 3) / min(close.clientHeight, close.clientWidth);
    offset = e.clientX;
    preview();
  };
  close.onlostpointercapture = finish;
  close.onkeydown = (e) => {
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
      e.preventDefault();
      longitudes[selected] += e.key === "ArrowLeft" ? 0.15 : -0.15;
      detail();
    }
  };
  angle.oninput = () => {
    $("angleValue").textContent = angle.value + "°";
    preview();
  };
  angle.onchange = finish;
  window.addEventListener("resize", () => {
    if (modal.open) finish();
  });
  canvas.onkeydown = (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      inspect();
    }
  };
  let origin = 0;
  canvas.onpointerup = (e) => {
    if (Math.abs(e.clientX - origin) < 5) inspect();
  };
  let start = null,
    task = null;
  canvas.onpointerdown = (e) => {
    start = origin = e.clientX;
    canvas.setPointerCapture(e.pointerId);
  };
  canvas.onpointermove = (e) => {
    if (start === null) return;
    longitudes[selected] -= (e.clientX - start) * 0.013;
    start = e.clientX;
    if (!task)
      task = requestAnimationFrame(() => {
        task = null;
        projectGlobe(selected, true);
        portrait();
      });
  };
  canvas.onlostpointercapture = () => {
    start = null;
    cancelAnimationFrame(task);
    task = null;
    projectGlobe(selected);
    portrait();
    render();
  };
  await Cosmos.init();
  sky = null;
  const initial = selected;
  for (const i of [
    initial,
    ...info.map((_, i) => i).filter((i) => i !== initial),
  ]) {
    try {
      surfaces[i] = await Cosmos.load(i);
      projectGlobe(i);
    } catch (err) {
      console.warn(err);
    }
    if (i === selected) {
      portrait();
      render();
    }
    await new Promise((done) => setTimeout(done, 18));
  }
  render();
  canvas.dataset.loaded = surfaces.filter(Boolean).length;
}
const background = Cosmos.sky;
function velocity(i, jd) {
  const lo = max(jd - 0.25, first),
    hi = min(jd + 0.25, last),
    a = pos(i, lo),
    b = pos(i, hi);
  return b.map((v, k) => (v - a[k]) / (hi - lo));
}
function exportVectors() {
  const rows = ["body,jd_tdb,x_au,y_au,z_au,vx_au_d,vy_au_d,vz_au_d"];
  info.forEach(([name], i) => {
    const target =
      i === 2 ? "Earth-Moon barycenter" : i === 8 ? "Pluto barycenter" : name;
    rows.push([target, day, ...pos(i, day), ...velocity(i, day)].join(","));
  });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(
    new Blob([rows.join("\n") + "\n"], { type: "text/csv" }),
  );
  link.download = "atlas-heliocentric-j2000-" + dateOf(day) + ".csv";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 5000);
}
let universe;
function render() {
  const bodies = info.map((_, i) => pos(i, day));
  if (universe.active()) universe.draw(bodies);
  else drawMap(bodies);
  updateTelemetry(bodies);
}
function drawMap(bodies) {
  const [ctx, w, h] = plane("map");
  if (!sky || sky.width !== w || sky.height !== h) sky = background(w, h);
  ctx.drawImage(sky, 0, 0);
  const scale = $("scale").value,
    compress = scale === "compressed";
  const unit = compress ? Math.log1p(50 * 7) : scale === "inner" ? 1.96 : 51;
  const k = (min(0.44 * w, (0.4 * h) / max(0.6, cos(tilt))) * zoom) / unit;
  const project = ([x, y, z]) => {
    const r = hypot(x, y, z),
      factor = k * (compress ? Math.log1p(7 * r) / r : 1);
    return [
      w * 0.5 + factor * (x * cos(yaw) - y * sin(yaw)),
      h * 0.51 -
        factor * ((x * sin(yaw) + y * cos(yaw)) * cos(tilt) - z * sin(tilt)),
    ];
  };
  const point = (x, y, r, color) => {
    ctx.beginPath();
    ctx.arc(x, y, r, 0, turn);
    ctx.fillStyle = color;
    ctx.fill();
  };
  const arc = (i) => {
    const curve =
      i === 8
        ? db.pluto.map((r) => r.slice(1, 4))
        : Array.from({ length: 151 }, (_, j) => orbits[i].at((turn * j) / 150));
    ctx.beginPath();
    for (const pt of curve) ctx.lineTo(...project(pt));
    ctx.strokeStyle = i === selected ? "#80f9dbbb" : "#748da868";
    ctx.lineWidth = i === selected ? 1.5 : 0.8;
    ctx.setLineDash(i === 8 ? [4, 6] : []);
    ctx.stroke();
    ctx.setLineDash([]);
  };
  const orbits = info.slice(0, 8).map((_, i) => orbit(i, day));
  for (let i = 0; i < 9; i++) if (i !== selected) arc(i);
  arc(selected);
  const rnd = random(281);
  ctx.fillStyle = "#d7bbc444";
  for (let i = 0; i < 840; i++) {
    const a = rnd() * turn,
      d = 2.12 + rnd() * 1.05;
    ctx.fillRect(
      ...project([cos(a) * d, sin(a) * d, 0.21 * (rnd() - 0.5)]),
      1,
      1,
    );
  }
  const [sx, sy] = project(bodies[source]),
    [tx, ty] = project(bodies[selected]);
  ctx.beginPath();
  ctx.moveTo(sx, sy);
  ctx.lineTo(tx, ty);
  ctx.setLineDash([4, 6]);
  ctx.strokeStyle = "#ffd29299";
  ctx.lineWidth = 1;
  ctx.stroke();
  ctx.setLineDash([]);
  const sr = w < 530 ? 8 : 13;
  Cosmos.sun(ctx, w / 2, h * 0.51, sr * 1.23);
  const sz = w < 530 ? 0.73 : 1.13;
  points = bodies.map((p, i) => {
    const [x, y] = project(p);
    return { x, y, i, r: info[i][6] * sz };
  });
  const order = [...points].sort((a, b) =>
    a.i === selected ? 1 : b.i === selected ? -1 : b.i - a.i,
  );
  for (const { x, y, i, r } of order) {
    const diam = r * (i === 5 ? 4.5 : 2.18);

    ctx.drawImage(planet(i), x - diam / 2, y - diam / 2, diam, diam);
    if (i === selected) {
      ctx.beginPath();
      ctx.arc(x, y, r * (i === 5 ? 2.25 : 1) + 6, 0, turn);
      ctx.strokeStyle = "#84ffe3";
      ctx.stroke();
    }
  }
  ctx.font = "11px monospace";
  ctx.textAlign = "center";
  const occupied = points.map(({ x, y, r }) => [x - r, y - r, x + r, y + r]);
  occupied.push([0, 0, 218, 57], [w - 95, 0, w, 58], [0, h - 34, 230, h]);
  for (const { x, y, i, r } of order.reverse()) {
    if (x < 0 || x > w || y < 0 || y > h) continue;
    const label = info[i][0],
      half = ctx.measureText(label).width / 2 + 4,
      gap = r * (i === 5 ? 2.25 : 1) + 14;
    for (const [a, b] of [
      [x, y + gap],
      [x, y - gap],
      [x + gap + half, y],
      [x - gap - half, y],
      [x + half, y - gap * 1.5],
    ]) {
      if (
        a - half < 0 ||
        a + half > w ||
        b < 10 ||
        b > h - 10 ||
        occupied.some(
          ([l, t, r, h]) =>
            a + half >= l && a - half <= r && b + 8 >= t && b - 8 <= h,
        )
      )
        continue;
      occupied.push([a - half, b - 8, a + half, b + 8]);
      ctx.strokeStyle = "#040813";
      ctx.lineWidth = 3;
      ctx.strokeText(label, a, b + 4);
      ctx.fillStyle = i === selected ? "#83efdb" : "#d4e2f5";
      ctx.fillText(label, a, b + 4);
      break;
    }
  }
}
function updateTelemetry(bodies) {
  const p = bodies[selected];
  const speed = (length(velocity(selected, day)) * au) / 86400;
  const km = distance(p, bodies[source]) * au;
  put("radius", length(p).toFixed(4) + " AU");
  put("speed", speed.toFixed(2) + " km/s");
  put("light", duration(km / 299792.458));
  put("km", Math.round(km).toLocaleString("en-US") + " km");
  put("status", dateOf(day) + " · " + zoom.toFixed(2) + "×");
  $("year").value = day;
  $("year").style.setProperty(
    "--fill",
    (100 * (day - first)) / (last - first) + "%",
  );
  $("date").value = dateOf(day);
}
function duration(s) {
  return (
    floor(s / 3600) + "h " + floor((s % 3600) / 60) + "m " + floor(s % 60) + "s"
  );
}
function chart() {
  const [ctx, w, h] = plane("curve"),
    n = min(365, last - day);
  const series = Array.from({ length: n + 1 }, (_, k) => light(day + k));
  const low = min(...series),
    high = max(...series),
    idx = series.indexOf(low);
  nearDay = day + idx;
  const X = (i) => 4 + ((w - 8) * i) / max(1, n),
    Y = (v) => h - 9 - ((h - 18) * (v - low)) / max(1e-9, high - low);
  for (let i = 1; i < 5; i++) {
    ctx.fillStyle = "#2e4054";
    ctx.fillRect(0, (h * i) / 5, w, 1);
  }
  ctx.beginPath();
  series.forEach((v, i) => ctx.lineTo(X(i), Y(v)));
  ctx.lineWidth = 2;
  ctx.strokeStyle = "#89f4da";
  ctx.stroke();
  ctx.lineTo(X(n), h);
  ctx.lineTo(X(0), h);
  ctx.closePath();
  const grad = ctx.createLinearGradient(0, 0, 0, h);
  grad.addColorStop(0, "#83efdb42");
  grad.addColorStop(1, "#83efdb03");
  ctx.fillStyle = grad;
  ctx.fill();
  ctx.beginPath();
  ctx.arc(X(idx), Y(low), 4, 0, turn);
  ctx.fillStyle = "#ffd19f";
  ctx.fill();
  put("windowTitle", "Next " + n + " days");
  put(
    "range",
    "Minimum " +
      duration(low) +
      " on " +
      dateOf(nearDay) +
      " · Maximum " +
      duration(high),
  );
}
function portrait() {
  const [ctx, w, h] = plane("portrait");
  const r = min(w, h * 1.68),
    side = selected === 5 ? r : min(w * 0.86, h * 1.01);
  const glow = ctx.createRadialGradient(
    w / 2,
    h * 0.5,
    0,
    w / 2,
    h * 0.5,
    side * 0.65,
  );
  glow.addColorStop(0, info[selected][7] + "33");
  glow.addColorStop(1, info[selected][7] + "00");
  ctx.fillStyle = glow;
  ctx.fillRect(0, 0, w, h);
  const dots = random(482);
  ctx.fillStyle = "#849bb94d";
  for (let j = 0; j < 90; j++) ctx.fillRect(w * dots(), h * dots(), 1, 1);
  ctx.drawImage(planet(selected), (w - side) / 2, (h - side) / 2, side, side);
}
function readings() {
  portrait();
  const [name, type, radius, g, period, escape] = info[selected];
  put("name", name);
  put("type", type);
  put("destination", name);
  $("facts").replaceChildren(
    ...[
      ["Mean radius", Math.round(radius).toLocaleString("en-US") + " km"],
      ["Orbital period", period.toFixed(3) + " yr"],
      ["Equatorial gravity", g.toFixed(2) + " m/s²"],
      ["Escape speed", escape.toFixed(2) + " km/s"],
    ].map(([s, v]) => {
      const el = document.createElement("div"),
        k = document.createElement("small"),
        out = document.createElement("output");
      k.textContent = s;
      out.textContent = v;
      el.append(k, out);
      return el;
    }),
  );
  for (const [i, button] of [...$("bodies").children].entries()) {
    button.setAttribute("aria-pressed", String(selected === i));
    $("source").options[i].disabled = i === selected;
  }
  $("source").value = source;
  render();
  chart();
}
function choose(i) {
  if (i === source) source = selected;
  selected = i;
  if (universe.active()) universe.track(info[i][0]);
  if ($("scale").value === "inner" && i > 3) $("scale").value = "compressed";
  if (!universe.active()) zoom = 1;
  readings();
}
function stop() {
  clearInterval(timer);
  timer = null;
  put("play", "▶");
}
function setDay(d) {
  if (!Number.isFinite(d)) return;
  day = clamp(Math.round(d), first, last);
  if (day === last) stop();
  render();
  chart();
}
function start(data) {
  universe = createUniverse();
  db = data;
  const map = $("map");
  info.forEach(([name], i) => {
    const b = document.createElement("button"),
      pic = layer(72, 72);
    pic.getContext("2d").drawImage(planet(i), 0, 0, 72, 72);
    b.append(pic, name);
    b.onclick = () => choose(i);
    $("bodies").append(b);
    $("source").add(new Option(name, i));
  });
  $("year").min = first;
  $("year").max = last;
  $("year").oninput = (e) => {
    stop();
    setDay(+e.target.value);
  };
  $("date").onchange = (e) => {
    stop();
    if (!e.target.value) return render();
    setDay(dayOf(e.target.value));
  };
  $("today").onclick = () => {
    stop();
    setDay(dayOf(new Date().toISOString().slice(0, 10)));
  };
  $("play").onclick = () => {
    if (timer) return stop();
    if (day === last) setDay(first);
    put("play", "Ⅱ");
    let fraction = 0;
    timer = setInterval(() => {
      if (document.hidden) return stop();
      fraction += +$("rate").value / 10;
      if (fraction >= 1) {
        setDay(day + floor(fraction));
        fraction %= 1;
      }
    }, 100);
  };
  $("download").onclick = exportVectors;
  $("source").onchange = (e) => {
    source = +e.target.value;
    render();
    chart();
  };
  $("jump").onclick = () => {
    stop();
    setDay(nearDay);
  };
  $("curve").onclick = (e) => {
    stop();
    setDay(
      day +
        min(last - day, 365) *
          clamp((e.offsetX - 4) / ($("curve").clientWidth - 8), 0, 1),
    );
  };
  $("reset").onclick = () => {
    universe.reset();
    zoom = 1;
    yaw = 0.5;
    tilt = 0.87;
    render();
  };
  $("plus").onclick = () => {
    if (universe.active()) return universe.move(1);
    zoom = min(12, zoom * 1.35);
    render();
  };
  $("minus").onclick = () => {
    if (universe.active()) return universe.move(-1);
    zoom = max(0.5, zoom / 1.35);
    render();
  };
  $("scale").onchange = () => {
    universe.reset();
    if ($("scale").value === "inner" && selected > 3) choose(3);
    zoom = 1;
    render();
  };
  map.onpointerdown = (e) => {
    map.setPointerCapture(e.pointerId);
    drag = [e.clientX, e.clientY, yaw, tilt];
  };
  map.onpointermove = (e) => {
    if (!drag) return;
    if (hypot(e.clientX - drag[0], e.clientY - drag[1]) >= 5) drag.moved = true;
    yaw = drag[2] + (e.clientX - drag[0]) / 140;
    tilt = clamp(
      drag[3] + (e.clientY - drag[1]) / 160,
      universe.active() ? -1.54 : 0,
      universe.active() ? 1.54 : 1.46,
    );
    render();
  };
  map.onpointerup = (e) => {
    if (drag && !drag.moved && hypot(e.clientX - drag[0], e.clientY - drag[1]) < 5) {
      const rect = map.getBoundingClientRect(),
        d = (p) =>
          hypot(p.x + rect.left - e.clientX, p.y + rect.top - e.clientY);
      if (universe.active()) {
        drag = null;
        return universe.pick(e, rect);
      }
      const p = [...points].sort((a, b) => d(a) - d(b))[0];
      if (p && d(p) < max(20, p.r * 1.8)) {
        window.dispatchEvent(
          new CustomEvent("atlas:pick", {
            detail: { body: info[p.i][0] },
          }),
        );
        choose(p.i);
      }
    }
    drag = null;
  };
  map.onlostpointercapture = () => {
    drag = null;
    if (universe.active()) render();
  };
  window.addEventListener("resize", readings);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) stop();
  });
  day = clamp(dayOf(new Date().toISOString().slice(0, 10)), first, last);
  readings();
  window.dispatchEvent(new CustomEvent("atlas:request-plan"));
  upgrade().catch(console.warn);
}
fetch("/planets.json")
  .then((r) => r.json())
  .then(start)
  .catch((err) => {
    put("status", "Orbital data unavailable");
    console.error(err);
  });
;(() => {
  "use strict";
  const NM = typeof NetworkModel !== "undefined" ? NetworkModel : window.NetworkModel;
  if (!NM) return;
  const KEY = NM.storageKey;
  const REV_KEY = KEY + ".rev";
  const $ = (s, r = document) => r.querySelector(s);
  const emptyPlan = () => ({ version: 1, sites: [], routes: [], chain: [], ships: [] });
  let plan = emptyPlan();
  let revision = 0, savedText;
  let draft = null;
  let activeSiteId = null;

  const h = (tag, attrs, ...kids) => {
    const n = document.createElement(tag);
    if (attrs) for (const [k, v] of Object.entries(attrs)) {
      if (k === "text") n.textContent = v;
      else if (k === "value") n.value = v;
      else if (k === "hidden") n.hidden = !!v;
      else if (k === "readonly") n.readOnly = !!v;
      else if (k === "className" || k === "class") n.className = v;
      else if (k.startsWith("on") && typeof v === "function") n[k] = v;
      else if (v !== undefined && v !== null) n.setAttribute(k, v);
    }
    for (const c of kids) if (c != null) n.append(c.nodeType ? c : document.createTextNode(String(c)));
    return n;
  };
  const newId = (p) => p + "_" + Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
  const readRevision = () => {
    try {
      return NM.readRevision(localStorage);
    } catch { return 0; }
  };
  const readStore = () => {
    try {
      const text = localStorage.getItem(KEY);
      const o = JSON.parse(text ?? "{}");
      if (text !== null && (o.version !== 1 || ![o.sites, o.routes, o.chain, o.ships ?? []].every(Array.isArray)))
        throw new Error("Unsupported fleet plan");
      savedText = text;
      return {
        version: 1,
        sites: Array.isArray(o.sites) ? o.sites : [],
        routes: Array.isArray(o.routes) ? o.routes : [],
        chain: Array.isArray(o.chain) ? o.chain : [],
        ships: Array.isArray(o.ships) ? o.ships : [],
      };
    } catch { savedText = undefined; return emptyPlan(); }
  };
  const emitPlan = () => window.dispatchEvent(new CustomEvent("atlas:plan", {
    detail: { version: 1, sites: plan.sites, routes: plan.routes, chain: plan.chain, ships: plan.ships, revision },
  }));
  // The fleet API always stores the legacy v1 shape, even when a verified v2
  // bundle was unpacked. A revision token lets the workbench refuse to write a
  // stale snapshot over newer data from another tab.
  const savePlan = (next, expectedRevision, bundle) => {
    if (savedText === undefined) throw new Error("Cannot overwrite unreadable fleet data.");
    const cur = plan;
    const merged = {
      version: 1,
      sites: Array.isArray(next?.sites) ? next.sites : cur.sites,
      routes: Array.isArray(next?.routes) ? next.routes : cur.routes,
      chain: Array.isArray(next?.chain) ? next.chain : cur.chain,
      ships: Array.isArray(next?.ships) ? next.ships : cur.ships,
    };
    const context = bundle === undefined
      ? window.AtlasScenarios?.draftFor(window.AtlasFleetTools?.getSource(), merged)
      : bundle;
    revision = NM.commitPlan(localStorage, merged, expectedRevision ?? revision, savedText, context);
    savedText = JSON.stringify(merged);
    plan = merged;
    emitPlan();
    return plan;
  };
  const defaultSite = (over = {}) => {
    const body = over.body || "Earth", p = NM.profiles.Human;
    return {
      id: over.id || newId("site"),
      name: over.name || (body === "Custom" ? (over.custom || "Fixed Point") : body + " Station"),
      kind: over.kind || "Station",
      body,
      custom: over.custom || "",
      point: over.point ? over.point.slice() : undefined,
      alt: over.alt ?? (body === "Custom" ? 1 : 200),
      dry: over.dry ?? 1000,
      days: over.days ?? 30,
      profile: over.profile || "Human",
      count: over.count ?? 1,
      unit: over.unit ?? p.unit,
      support: over.support ?? p.support,
      daily: over.daily ?? p.daily,
    };
  };
  const siteErr = (s) => {
    if (!s || typeof s.name !== "string" || !s.name.trim()) return "Site name required.";
    if (!["Station", "Base"].includes(s.kind)) return "Choose Station or Base.";
    if (!NM.profiles[s.profile]) return "Choose a profile.";
    if (!NM.manifest(s, s.days)) return "Check count, dry mass, days and mass fields.";
    if (s.body === "Custom") {
      if (!s.custom || !s.custom.trim()) return "Custom body name required.";
      if (!Array.isArray(s.point) || s.point.length !== 3 || !s.point.every(Number.isFinite)) return "Point must be [x,y,z] AU.";
      return "";
    }
    return NM.siteError(s);
  };

  function ensurePanel() {
    let panel = document.getElementById("fleetPanel");
    if (!panel) { panel = h("div", { id: "fleetPanel", hidden: true }); document.body.append(panel); }
    panel.style.overflowY = "auto";
    panel.style.webkitOverflowScrolling = "touch";
    panel.style.maxHeight = "100vh";
    if (!panel.childElementCount) {
      panel.append(
        h("div", { className: "fleet-head" },
          h("strong", { id: "fleetTitle", text: "Fleet" }),
          h("button", { type: "button", id: "fleetClose", text: "×" })
        ),
        h("label", { className: "fleet-field" }, h("span", { text: "Saved site" }), h("select", { id: "fleetSaved" })),
        h("div", { id: "fleetForm" }),
        h("div", { id: "fleetShips" }),
        h("div", { id: "fleetTotal" }),
        h("div", { id: "fleetRoutesWrap" })
      );
      $("#fleetSaved").addEventListener("change", (e) => { if (e.target.value) showSite(e.target.value); });
    }
    return panel;
  }
  let infoWasHidden = null;
  const openPanel = () => {
    const p = ensurePanel();
    const info = document.getElementById("info");
    if (info) {
      if (infoWasHidden === null) infoWasHidden = !!info.hidden;
      info.hidden = true;
    }
    p.hidden = false;
  };
  const closePanel = () => {
    const p = document.getElementById("fleetPanel");
    if (p) p.hidden = true;
    const info = document.getElementById("info");
    if (info) info.hidden = infoWasHidden === true;
    infoWasHidden = null;
  };

  function renderForm(form) {
    form.replaceChildren();
    if (!draft) return;
    const grid = h("div", { className: "fleet-grid" });
    const add = (key, label, type, opts) => {
      let inp;
      if (type === "select") {
        inp = h("select", { "data-name": key });
        (opts || []).forEach(o => inp.append(h("option", { value: o, text: o })));
        inp.value = draft[key] ?? "";
      } else {
        inp = h("input", { type, "data-name": key });
        if (type === "number") inp.step = "any";
        inp.value = draft[key] ?? "";
      }
      grid.append(h("label", { className: "fleet-field" }, h("span", { text: label }), inp));
      return inp;
    };
    add("name", "Name", "text");
    add("kind", "Kind", "select", ["Station", "Base"]);
    if (draft.body === "Custom") {
      add("custom", "Custom body", "text");
      const pt = draft.point || [0, 0, 0];
      ["x", "y", "z"].forEach((k, i) => {
        const inp = h("input", { type: "number", step: "any", "data-name": "point." + k });
        inp.value = pt[i];
        grid.append(h("label", { className: "fleet-field" }, h("span", { text: k.toUpperCase() + " AU" }), inp));
      });
    } else {
      grid.append(h("label", { className: "fleet-field" }, h("span", { text: "Body" }), h("input", { type: "text", readonly: true, value: draft.body })));
    }
    add("alt", "Altitude km", "number");
    add("dry", "Dry mass kg", "number");
    add("days", "Days", "number");
    add("profile", "Profile", "select", Object.keys(NM.profiles));
    add("count", "Count", "number");
    add("unit", "Unit kg", "number");
    add("support", "Support kg", "number");
    add("daily", "Daily kg", "number");
    const profileSel = form.querySelector('[data-name="profile"]');
    if (profileSel) profileSel.addEventListener("change", () => {
      const p = NM.profiles[profileSel.value];
      if (!p) return;
      ["unit", "support", "daily"].forEach((k) => {
        const inp = form.querySelector(`[data-name="${k}"]`);
        if (!inp) return;
        const v = Number(p[k]);
        inp.value = Number.isFinite(v) ? v : 0;
        draft[k] = Number(inp.value);
      });
    });
    const kindSel = form.querySelector('[data-name="kind"]');
    const altInp = form.querySelector('[data-name="alt"]');
    if (kindSel && altInp) kindSel.addEventListener("change", () => {
      if (kindSel.value === "Base") altInp.value = 0;
      else if (Number(altInp.value) === 0) altInp.value = 400;
    });
    form.append(grid, h("button", { type: "button", text: activeSiteId ? "Update site" : "Add site", onclick: saveDraft }));
  }
  function readSiteForm() {
    const form = document.getElementById("fleetForm");
    const val = (n) => form.querySelector(`[data-name="${n}"]`)?.value;
    const num = (n) => parseFloat(val(n));
    const s = {
      ...draft,
      name: (val("name") || "").trim(),
      kind: val("kind"),
      dry: num("dry"),
      days: num("days"),
      profile: val("profile"),
      count: parseInt(val("count"), 10),
      unit: num("unit"),
      support: num("support"),
      daily: num("daily"),
    };
    if (draft.body === "Custom") {
      s.body = "Custom";
      s.custom = (val("custom") || "").trim();
      s.point = [num("point.x"), num("point.y"), num("point.z")];
      s.alt = num("alt") || 1;
    } else {
      s.body = draft.body;
      s.custom = "";
      delete s.point;
      s.alt = num("alt");
    }
    if (s.kind === "Base") s.alt = 0;
    if (!s.id) s.id = newId("site");
    return s;
  }
  // The tab can receive a newer plan while this editor is open.
  let draftRevision;
  function commitDraft(change) {
    try {
      savePlan({ ...plan, ...change }, draftRevision);
      draftRevision = revision;
      return true;
    } catch (error) {
      alert("Save failed. " + error.message);
      return false;
    }
  }
  function saveDraft() {
    const s = readSiteForm();
    const err = siteErr(s);
    if (err) return alert(err);
    const i = plan.sites.findIndex(x => x.id === s.id);
    const sites = plan.sites.slice();
    if (i >= 0) sites[i] = s; else sites.push(s);
    if (!commitDraft({ sites })) return;
    activeSiteId = s.id;
    draft = { ...s };
    renderPanel();
  }

  function renderShips(box) {
    box.replaceChildren();
    if (!activeSiteId) { box.append(h("div", { text: "Save the site before adding ships." })); return; }
    const list = plan.ships.filter(s => s.siteId === activeSiteId);
    if (list.length) {
      box.append(h("strong", { text: "Ships" }));
      list.forEach(sh => {
        box.append(h("div", { className: "fleet-ship" },
          h("span", { text: `${sh.name} × ${sh.count} (${sh.profile}) dry ${sh.dry} kg, crew ${sh.crew ?? 0}` }),
          h("button", { type: "button", text: "Remove", onclick: () => {
            if (!commitDraft({ ships: plan.ships.filter(x => x.id !== sh.id) })) return;
            renderPanel();
          } })
        ));
      });
    }
    const name = h("input", { type: "text", placeholder: "Ship group name" });
    const count = h("input", { type: "number", min: "0", step: "1", value: "1" });
    const dry = h("input", { type: "number", min: "0", step: "any", value: "1000" });
    const crew = h("input", { type: "number", min: "0", step: "1", value: "1" });
    const profile = h("select");
    Object.keys(NM.profiles).forEach(p => profile.append(h("option", { value: p, text: p })));
    box.append(h("div", { className: "fleet-ship-form" },
      h("label", { text: "Name" }), name,
      h("label", { text: "Qty" }), count,
      h("label", { text: "Dry kg" }), dry,
      h("label", { text: "Crew" }), crew,
      h("label", { text: "Profile" }), profile,
      h("button", { type: "button", text: "Add ship", onclick: () => {
        const sh = {
          id: newId("ship"), siteId: activeSiteId,
          name: (name.value || "").trim() || "Ship",
          count: parseInt(count.value, 10),
          dry: parseFloat(dry.value),
          profile: profile.value,
          crew: parseInt(crew.value, 10),
        };
        if (!Number.isSafeInteger(sh.count) || sh.count < 0 || !Number.isFinite(sh.dry) || sh.dry < 0 || !Number.isSafeInteger(sh.crew) || sh.crew < 0) return alert("Check ship count, crew and dry mass.");
        if (!commitDraft({ ships: [...plan.ships, sh] })) return;
        renderPanel();
      } })
    ));
  }

  function renderTotal(box) {
    if (!activeSiteId) { box.textContent = ""; return; }
    const site = plan.sites.find(x => x.id === activeSiteId);
    if (!site) { box.textContent = ""; return; }
    const m = NM.manifest(site, site.days);
    const shipMass = plan.ships.filter(s => s.siteId === site.id).reduce((a, s) => {
      const prof = NM.profiles[s.profile] || {};
      const count = Number(s.count);
      const dry = Number(s.dry);
      const crew = Number(s.crew ?? 0);
      const unit = Number(prof.unit ?? 0);
      const support = Number(prof.support ?? 0);
      if (![count, dry, crew, unit, support].every(Number.isFinite) || count < 0 || dry < 0 || crew < 0 || unit < 0 || support < 0) return a;
      return a + (dry + crew * (unit + support)) * count;
    }, 0);
    const base = m ? Number(m.total) : 0;
    const total = (Number.isFinite(base) ? base : 0) + shipMass;
    box.textContent = "Total mass at site: " + (Number.isFinite(total) ? total.toLocaleString() : "?") + " kg";
  }

  function renderPanel() {
    const panel = ensurePanel();
    if (!panel || !draft) return;
    const saved = $("#fleetSaved");
    saved.replaceChildren(h("option", { value: "", text: "New site..." }));
    plan.sites.forEach(s => saved.append(h("option", { value: s.id, text: s.name + " (" + (s.body === "Custom" ? s.custom : s.body) + ")" })));
    saved.value = activeSiteId || "";
    $("#fleetTitle").textContent = (activeSiteId ? "Edit " : "New ") + draft.name;
    renderForm($("#fleetForm"));
    renderShips($("#fleetShips"));
    renderTotal($("#fleetTotal"));
    const wrap = $("#fleetRoutesWrap");
    wrap.replaceChildren();
    if (activeSiteId && plan.ships.some(s => s.siteId === activeSiteId)) {
      wrap.append(h("div", { id: "fleetRoutes", className: "fleet-routes" }));
      queueMicrotask(() => window.dispatchEvent(new CustomEvent("atlas:routes", { detail: { siteId: activeSiteId, revision: draftRevision } })));
    }
    openPanel();
  }

  function openForBody(body) {
    activeSiteId = null;
    draftRevision = revision;
    draft = defaultSite({ body });
    renderPanel();
  }
  function openForPoint(point) {
    if (!Array.isArray(point) || point.length !== 3) return;
    const pt = point.map(Number);
    if (!pt.every(Number.isFinite)) return;
    activeSiteId = null;
    draftRevision = revision;
    draft = defaultSite({ body: "Custom", kind: "Station", custom: "Waypoint", name: "Waypoint", point: pt, alt: 1 });
    renderPanel();
  }
  function showSite(siteId) {
    const s = plan.sites.find(x => x.id === siteId);
    if (!s) return;
    activeSiteId = s.id;
    draftRevision = revision;
    draft = { ...s };
    renderPanel();
  }

  window.addEventListener("atlas:pick", (e) => {
    const d = e.detail || {};
    if (d.siteId) return showSite(d.siteId);
    if (d.body) return openForBody(d.body);
    if (Array.isArray(d.point) && d.point.length === 3) return openForPoint(d.point);
  });
  document.addEventListener("click", (e) => {
    if (e.target.closest("#fleetOpen")) {
      if (draft) return renderPanel();
      const target = document.getElementById("target")?.value?.trim();
      if (target) {
        const site = plan.sites.find(s => s.name === target || s.id === target);
        if (site) return showSite(site.id);
        if (NM.bodies[target]) return openForBody(target);
      }
      return openForBody("Earth");
    }
    if (e.target.closest("#fleetClose")) closePanel();
  });
  window.addEventListener("atlas:request-plan", emitPlan);
  const handleHash = () => {
    if (location.hash !== "#fleet") return;
    if (draft) return renderPanel();
    const target = document.getElementById("target")?.value?.trim();
    if (target && NM.bodies[target]) return openForBody(target);
    if (plan.sites.length) return showSite(plan.sites[0].id);
    openForBody("Earth");
  };
  window.addEventListener("hashchange", handleHash);
  window.addEventListener("storage", (event) => {
    if (event.key !== null && event.key !== KEY && event.key !== REV_KEY) return;
    plan = readStore();
    revision = readRevision();
    emitPlan();
  });

  plan = readStore();
  revision = readRevision();
  ensurePanel();
  window.atlasFleet = {
    getPlan: () => plan,
    save: (next) => savePlan(next),
    saveChecked: (next, expectedRevision, bundle) => savePlan(next, expectedRevision, bundle),
    getRevision: () => revision,
    show: (siteId) => showSite(siteId),
  };
  queueMicrotask(() => { emitPlan(); handleHash(); });
})();
;(() => {
"use strict";
const NM = window.NetworkModel || (typeof NetworkModel !== 'undefined' ? NetworkModel : null);
if (!NM) return;
const fleet = window.atlasFleet;
if (!fleet || typeof fleet.getPlan !== 'function') return;

function h(tag, props, ...kids) {
  const n = document.createElement(tag);
  if (props) for (const [k, v] of Object.entries(props)) {
    if (k === 'text') n.textContent = v;
    else if (k === 'className') n.className = v;
    else if (k === 'value') n.value = v;
    else if (k === 'on') for (const [ev, fn] of Object.entries(v)) n.addEventListener(ev, fn);
    else n.setAttribute(k, v);
  }
  for (const c of kids) if (c != null) n.append(c.nodeType ? c : document.createTextNode(String(c)));
  return n;
}

function render(siteId, expectedRevision) {
  const container = document.getElementById('fleetRoutes');
  if (!container) return;
  const plan = fleet.getPlan();
  if (!plan || !Array.isArray(plan.sites)) return;
  const site = plan.sites.find(s => s && s.id === siteId);
  container.textContent = '';
  if (!site) { container.append(h('p', { text: 'Unknown site.' })); return; }
  container.append(h('h3', { text: `Plan flight from ${site.name || site.id}` }));

  const ships = (plan.ships || []).filter(s => s && s.siteId === siteId && s.count > 0);
  const dests = plan.sites.filter(s => s && s.id !== siteId);
  if (!ships.length) { container.append(h('p', { text: 'No ships stationed here.' })); return; }
  if (!dests.length) { container.append(h('p', { text: 'No destinations available.' })); return; }

  const shipSel = h('select');
  ships.forEach(s => shipSel.append(h('option', { value: s.id, text: `${s.name || s.id} (${s.count} available)` })));
  const destSel = h('select');
  dests.forEach(s => destSel.append(h('option', { value: s.id, text: s.name || s.id })));
  const cargo = h('input', { type: 'number', min: '0', step: '1', value: '0' });
  const isp = h('input', { type: 'number', min: '1', step: '1', value: '450' });
  const mode = h('select');
  mode.append(h('option', { value: 'Auto', text: 'Auto' }), h('option', { value: 'Manual', text: 'Manual' }));
  const dv = h('input', { type: 'number', min: '0', step: '0.001', value: '0' });
  const days = h('input', { type: 'number', min: '0.001', step: '0.1', value: '1' });
  const est = h('div', { className: 'atlas-estimate' });
  const err = h('div', { className: 'atlas-error', style: 'color:red' });
  const save = h('button', { type: 'button', text: 'Save flight' });

  function lbl(text, ctl) { const l = h('label'); l.append(document.createTextNode(text + ' '), ctl); return l; }

  const form = h('div', { className: 'atlas-route-form' });
  form.append(
    lbl('Ship', shipSel), lbl('Destination', destSel), lbl('Cargo (kg)', cargo),
    lbl('ISP (s)', isp), lbl('Mode', mode), lbl('Delta-v (km/s)', dv),
    lbl('Days', days), est, err, save
  );
  container.append(form);

  const existing = (plan.routes || []).filter(r => r && r.from === siteId);
  const sec = h('section');
  sec.append(h('h4', { text: `Existing routes from ${site.name || site.id}` }));
  if (existing.length) {
    const ul = h('ul');
    existing.forEach(r => {
      const to = plan.sites.find(s => s && s.id === r.to);
      ul.append(h('li', { text: `${r.name || r.id} → ${to ? (to.name || to.id) : r.to} (${r.mode}, ${Number(r.days).toFixed(1)} d, ${Number(r.dv).toFixed(2)} km/s)` }));
    });
    sec.append(ul);
  } else sec.append(h('p', { text: 'No saved routes from this site.' }));
  container.append(sec);

  function buildRoute() {
    const ship = plan.ships.find(s => s && s.id === shipSel.value);
    const dest = plan.sites.find(s => s && s.id === destSel.value);
    if (!ship || !dest) return null;
    const prof = NM.profiles[ship.profile] || { unit: 0, support: 0, daily: 0 };
    return {
      id: 'route-' + Date.now() + '-' + Math.random().toString(36).slice(2, 8),
      name: `${ship.name || ship.id} → ${dest.name || dest.id}`,
      from: siteId, to: dest.id,
      mode: mode.value, days: Number(days.value), dv: Number(dv.value),
      isp: Number(isp.value), cargo: Number(cargo.value), share: 0,
      dry: Number(ship.dry) || 0, profile: ship.profile,
      count: Number(ship.crew) || 0, unit: prof.unit, support: prof.support, daily: prof.daily
    };
  }

  function updateEstimate() {
    const route = buildRoute();
    if (!route) { est.textContent = ''; err.textContent = 'Select a ship and destination.'; save.disabled = true; return; }
    const res = NM.budget(route, plan.sites);
    if (!res || typeof res === 'string') {
      est.textContent = '';
      err.textContent = typeof res === 'string' ? res : (NM.routeError(route, plan.sites) || 'Check the route inputs.');
      save.disabled = true;
    }
    else {
      err.textContent = '';
      est.textContent = `Time: ${res.days.toFixed(2)} days | Propellant: ${res.fuel.toFixed(1)} kg | Departure mass: ${res.wet.toFixed(1)} kg | Delta-v: ${res.dv.toFixed(3)} km/s`;
      save.disabled = false;
    }
  }

  function updateAuto() {
    const auto = mode.value === 'Auto';
    dv.disabled = auto; days.disabled = auto;
    if (auto) {
      const ship = plan.ships.find(s => s && s.id === shipSel.value);
      const dest = plan.sites.find(s => s && s.id === destSel.value);
      if (ship && dest && site) {
        const e = NM.estimate(site, dest);
        if (e) { dv.value = e.dv.toFixed(3); days.value = e.days.toFixed(3); }
        else { dv.value = '0'; days.value = '1'; }
      }
    }
    updateEstimate();
  }

  shipSel.addEventListener('change', updateAuto);
  destSel.addEventListener('change', updateAuto);
  mode.addEventListener('change', updateAuto);
  [cargo, isp, dv, days].forEach(i => i.addEventListener('input', updateEstimate));

  save.addEventListener('click', () => {
    const route = buildRoute();
    if (!route) return;
    const e = NM.routeError(route, plan.sites);
    if (e) { err.textContent = e; return; }
    const nextPlan = { ...plan, routes: [...(plan.routes || []), route] };
    try {
      fleet.saveChecked(nextPlan, expectedRevision);
      fleet.show(siteId);
    } catch (error) {
      err.textContent = 'Save failed: ' + error.message;
    }
  });

  updateAuto();
}

window.addEventListener('atlas:routes', e => {
  const siteId = e && e.detail && e.detail.siteId;
  if (siteId) render(siteId, e.detail.revision);
});
})();
