const $ = (id) => document.getElementById(id),
  put = (id, t) => ($(id).textContent = t);
const canvas = document.querySelector("canvas"),
  ctx = canvas.getContext("2d"),
  form = $("controls");
for (const i of form.querySelectorAll("input")) {
  i.step = "any";
  i.required = true;
}
let data,
  yaw = -0.43,
  pitch = 1.03,
  timer,
  drag;
async function api(path, body) {
  const response = await fetch(
    path,
    body
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }
      : {},
  );
  const result = await response.json();
  if (!response.ok) throw Error(result);
  return result;
}
async function providerInfo() {
  const response = await fetch("/provider");
  const info = await response.json();
  if (!response.ok) throw Error("Provider status unavailable");
  return info;
}
const localProviders = ["local", "offline"],
  cloudNeedsConsent = (info) =>
    !localProviders.includes(info.provider) && info.enabled !== false;
function providerLabel(info) {
  const name = info.provider || "unknown";
  const label = name.charAt(0).toUpperCase() + name.slice(1);
  return info.local ? label + " (loopback)" : label + " (cloud)";
}
function providerBudget(info) {
  const parts = [
    "Cloud budget: " +
      info.cloud_requests_remaining +
      " of " +
      info.cloud_requests_limit +
      " requests remaining.",
  ];
  if (typeof info.cost_cap === "number")
    parts.push("Estimated max cost cap: $" + info.cost_cap + ".");
  if (typeof info.max_usd === "number")
    parts.push("ATLAS_MAX_USD: $" + info.max_usd + ".");
  return parts.join("\n");
}
function showProvider(info) {
  const el = $("providerStatus");
  if (!el) return;
  el.textContent = info.enabled
    ? "Provider " +
      info.provider +
      (info.local
        ? " · local"
        : " · cloud budget " +
          info.cloud_requests_remaining +
          "/" +
          info.cloud_requests_limit) +
      " · max " +
      info.max_output_tokens +
      " output tokens"
    : "Provider offline. Nothing will be sent.";
}
providerInfo()
  .then(showProvider)
  .catch(() => showProvider({ enabled: false, provider: "offline" }));
function stop() {
  clearInterval(timer);
  timer = null;
  put("play", "▶");
}
let zoom = 1,
  background;
const sky = Cosmos.sky;
function star(x,y,r) { Cosmos.sun(ctx,x,y,r); }
Cosmos.init().then(()=>{ background=null;draw() }).catch(console.warn);
function draw() {
  if (!data) return;
  const rows = data.orbit.samples,
    index = +$("time").value,
    row = rows[index];
  const w = canvas.clientWidth,
    h = canvas.clientHeight - 130,
    dpr = Math.min(1.5, window.devicePixelRatio);
  if (
    canvas.width !== Math.round(w * dpr) ||
    canvas.height !== Math.round(canvas.clientHeight * dpr)
  ) {
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(canvas.clientHeight * dpr);
    background = null;
  }
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  if (!background) background = sky(w, h);
  ctx.drawImage(background, 0, 0);
  const { peri, apo } = data.orbit,
    p = data.params,
    inc = (p.tilt * Math.PI) / 180;
  const a = (peri + apo) / 2,
    b = Math.sqrt(peri * apo);
  const projectedHeight = Math.hypot(
    Math.sin(yaw) * Math.cos(pitch),
    Math.cos(yaw) * Math.cos(inc) * Math.cos(pitch) -
      Math.sin(inc) * Math.sin(pitch),
  );
  const scale =
    (Math.min(w * 0.39, h * 0.7, (h * 0.37) / Math.max(0.1, projectedHeight)) *
      zoom) /
    a;
  const center = p.radius - a;
  function project([t, x, y, z]) {
    x -= center;
    const q = x * Math.sin(yaw) + y * Math.cos(yaw);
    return [
      w / 2 + scale * (x * Math.cos(yaw) - y * Math.sin(yaw)),
      h * 0.49 - scale * (q * Math.cos(pitch) - z * Math.sin(pitch)),
    ];
  }
  function dot(x, y, r, c) {
    ctx.fillStyle = c;
    ctx.beginPath();
    ctx.arc(x, y, r, 0, Math.PI * 2);
    ctx.fill();
  }
  function path(points, color, width) {
    ctx.beginPath();
    for (const pt of points) ctx.lineTo(...project(pt));
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.stroke();
  }
  function ring(rx, ry, offset, tilt) {
    return Array.from({ length: 201 }, (_, j) => {
      const t = (j * Math.PI) / 100;
      return [
        0,
        offset + rx * Math.cos(t),
        ry * Math.sin(t) * Math.cos(tilt),
        ry * Math.sin(t) * Math.sin(tilt),
      ];
    });
  }
  for (let i = 1; i <= 8; i++)
    path(ring((i * a) / 4, (i * a) / 4, 0, 0), "#8cacdb29", 0.8);
  for (let i = 0; i < 12; i++) {
    const t = (i * Math.PI) / 6;
    path(
      [
        [0, 0, 0, 0],
        [0, 2 * a * Math.cos(t), 2 * a * Math.sin(t), 0],
      ],
      "#84acd51a",
      0.8,
    );
  }
  ctx.setLineDash([5, 5]);
  path(ring(a, b, p.radius - a, inc), "#ccddffb3", 1.25);
  ctx.setLineDash([]);
  const trail = rows.slice(0, index + 1);
  path(trail, "#62ffe726", 8);
  path(trail, "#80fff0", 2);
  const [sx, sy] = project([0, 0, 0, 0]),
    [x, y] = project(row);
  star(sx, sy, Math.min(w * 0.052, 26) * Math.sqrt(zoom));
  ctx.font = "11px monospace";
  ctx.fillStyle = "#ffdda9";
  ctx.textAlign = "center";
  ctx.fillText("STAR  /  " + p.mass + " M☉", sx, sy + 54);
  ctx.shadowColor = "#55ffef";
  ctx.shadowBlur = 15;
  dot(x, y, 6, "#8cfff3");
  dot(x, y, 3, "white");
  ctx.shadowBlur = 0;
  ctx.beginPath();
  ctx.arc(x, y, 12, 0, Math.PI * 2);
  ctx.strokeStyle = "#92ffea99";
  ctx.lineWidth = 1;
  ctx.stroke();
  const dir = x > w - 130 ? -1 : 1,
    v = y < 80 ? 1 : -1;
  ctx.beginPath();
  ctx.moveTo(x + 9 * dir, y + 9 * v);
  ctx.lineTo(x + 27 * dir, y + 27 * v);
  ctx.lineTo(x + 41 * dir, y + 27 * v);
  ctx.stroke();
  ctx.shadowColor = "black";
  ctx.shadowBlur = 5;
  ctx.fillStyle = "#b4fff6";
  ctx.textAlign = dir === 1 ? "left" : "right";
  ctx.fillText("PROBE 01", x + 47 * dir, y + 27 * v + 4);
  ctx.shadowBlur = 0;
  put("day", "T + " + (row[0] * 365.25).toFixed(1) + " DAYS");
  $("time").style.setProperty("--fill", index / 7.2 + "%");
  $("telemetry").innerHTML = [
    ["Radius", Math.hypot(...row.slice(1, 4)).toFixed(3), "AU"],
    ["Velocity", (Math.hypot(...row.slice(4, 7)) * 4.74047).toFixed(2), "km/s"],
    ["Energy / m", row[8].toFixed(3), "AU²/yr²"],
    ["Ang. mom / m", row[9].toFixed(3), "AU²/yr"],
  ]
    .map(
      ([k, n, u]) =>
        "<div>" + k + "<span>" + n + " <small>" + u + "</small></span></div>",
    )
    .join("");
}
$("home").onclick = () => {
  yaw = -0.43;
  pitch = 1.03;
  zoom = 1;
  draw();
};
$("plus").onclick = () => {
  zoom = Math.min(zoom * 1.2, 4);
  draw();
};
$("minus").onclick = () => {
  zoom = Math.max(zoom / 1.2, 0.3);
  draw();
};
const sync = [];
for (const i of form.querySelectorAll("input[type=number]")) {
  const slider = document.createElement("input");
  slider.type = "range";
  slider.min = i.min;
  slider.max = i.max;
  slider.step = "any";
  slider.setAttribute("aria-label", i.name + " slider");
  i.parentNode.append(slider);
  const update = () => {
    slider.value = i.value;
    slider.style.setProperty(
      "--fill",
      (100 * (slider.value - i.min)) / (i.max - i.min) + "%",
    );
  };
  sync.push(update);
  i.oninput = update;
  slider.oninput = () => {
    i.value = +Number(slider.value).toFixed(3);
    update();
  };
  update();
}
$("reset").onclick = () => {
  form.reset();
  sync.forEach((fn) => fn());
  put("status", "Edited · run to update");
};
canvas.onpointerdown = (e) => {
  drag = [e.clientX, e.clientY];
  canvas.setPointerCapture(e.pointerId);
};
canvas.onlostpointercapture = () => (drag = null);
canvas.onpointermove = (e) => {
  if (drag) {
    yaw += (e.clientX - drag[0]) / 110;
    pitch += (e.clientY - drag[1]) / 110;
    drag = [e.clientX, e.clientY];
    draw();
  }
};
window.onresize = draw;
$("play").onclick = () => {
  if (!data || timer) return stop();
  if (+$("time").value === 720) $("time").value = 0;
  put("play", "Ⅱ");
  timer = setInterval(() => {
    const t = $("time");
    t.value = +t.value + 2 * parseInt($("rate").value);
    draw();
    if (+t.value >= 720 || document.hidden) stop();
  }, 65);
};
$("time").oninput = draw;
async function load(id, params) {
  stop();
  put("status", "Loading…");
  const buttons = document.querySelectorAll("button,select");
  buttons.forEach((b) => (b.disabled = true));
  try {
    const history = await api("/history");
    if (!params && !id && history.length) id = history[0][0];
    data = id ? await api("/run/" + id) : await api("/run", params || {});
    const { orbit: o, law: l, search: s, params: p } = data;
    for (const k in p) form.elements[k].value = p[k];
    sync.forEach((fn) => fn());
    zoom = 1;
    $("time").value = 180;
    put("name", "Orbit  /  " + String(data.id).padStart(3, "0"));
    put("status", "Saved locally · #" + data.id);
    $("export").href = "/run/" + data.id;
    put(
      "fit",
      l.status === "ok"
        ? "a ≈ " + l.coefficient.toFixed(3) + " r"
        : "Too little radial change",
    );
    if (l.status === "ok") {
      const power = document.createElement("sup");
      power.textContent = l.exponent.toFixed(5);
      $("fit").append(power);
    }
    put(
      "detail",
      l.status === "ok"
        ? (l.split==="blocked"?"Final segment held out with no shared velocity samples. Relative RMSE ":"Legacy interleaved split with overlapping samples. Relative RMSE ") +
            l.error.toExponential(2) +
            "."
        : "Try a speed ratio of 1.1 to sample different distances.",
    );
    put("burn", "Δv₁ " + s.delta.toFixed(3) + " km/s");
    put(
      "transfer",
      "From circular at " +
        p.radius +
        " AU to " +
        p.target +
        " AU in " +
        s.days.toFixed(1) +
        " days. First burn only. " +
        s.iterations +
        " root iterations. Speed ratio " +
        s.speed.toFixed(6) +
        ".",
    );
    put("drift", "" + o.energyDrift.toExponential(2));
    put(
      "checks",
      "Peak relative drift in angular momentum magnitude " +
        o.momentumDrift.toExponential(2) +
        ". Transfer speed ratio disagreement with vis-viva " +
        s.check.toExponential(1) +
        ".",
    );
    put(
      "note",
      "Predicted radial range " +
        o.peri.toFixed(3) +
        "–" +
        o.apo.toFixed(3) +
        " AU. " +
        (p.speed === 1
          ? "A circle cannot identify the gravity exponent."
          : "Compare with speed ratio 1 for a circular control.") +
        (l.error > 0.01 ? " Large fit residual. Try a shorter duration." : ""),
    );
    put("answer", "");
    draw();
    $("historyMenu").replaceChildren(
      ...(await api("/history")).map(
        ([n, stamp]) =>
          new Option(
            "Run " +
              String(n).padStart(3, "0") +
              (window.innerWidth < 540 ? "" : "  ·  " + stamp.slice(11, 16)),
            n,
            false,
            n === data.id,
          ),
      ),
    );
  } catch (e) {
    put("status", e.message);
  } finally {
    buttons.forEach((b) => (b.disabled = false));
  }
}
form.oninput = () => put("status", "Edited · run to update");
form.onsubmit = (e) => {
  e.preventDefault();
  load(
    null,
    Object.fromEntries([...new FormData(form)].map(([k, v]) => [k, +v])),
  );
};
$("historyMenu").onchange = (e) => load(e.target.value);
$("apply").onclick = () => {
  if (!data) return;
  const { speed, days } = data.search;
  if (speed < 0.7 || speed > 1.35 || days / 365.25 > 6 || days / 365.25 < 0.2)
    return put(
      "transfer",
      "Transfer outside simulation limits. Choose a closer target or adjust star mass.",
    );
  load(null, { ...data.params, speed, years: days / 365.25 });
};
$("ask").onsubmit = async (e) => {
  e.preventDefault();
  if (!data) return;
  const id = data.id,
    q = $("question").value,
    payload = { id, q };
  let info;
  try {
    info = await providerInfo();
  } catch (err) {
    put("answer", "Provider status unavailable. Nothing sent.");
    return;
  }
  showProvider(info);
  if (!info.enabled) {
    put("answer", "Provider offline. Nothing sent.");
    return;
  }
  if (cloudNeedsConsent(info)) {
    const ok = confirm(
      "Send to " +
        providerLabel(info) +
        "?\n\nPayload: run #" +
        id +
        " numerical summary plus your question (" +
        q.length +
        " characters), up to " +
        info.max_output_tokens +
        " output tokens.\n" +
        providerBudget(info) +
        "\n\nOK to send · Cancel to stop.",
    );
    if (!ok) {
      put("answer", "Cancelled. Nothing sent.");
      return;
    }
    payload.cloud_consent = true;
  }
  put("answer", "Waiting for model…");
  try {
    const reply = await api("/ask", payload);
    if (data.id === id) put("answer", reply);
  } catch (err) {
    if (data.id === id) put("answer", err.message);
  }
};
load();
