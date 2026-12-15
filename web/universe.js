"use strict";
// Horizons Sun-centered AU, AU/day, J2000 ecliptic. Never extrapolate.
function sampleTrack(rows, jd) {
  if (jd < rows[0][0] || jd > rows.at(-1)[0]) return null;
  let lo = 0,
    hi = rows.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (rows[mid][0] <= jd) lo = mid;
    else hi = mid;
  }
  const a = rows[lo],
    b = rows[hi],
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

function createUniverse() {
  const target = $("target"),
    map = $("map"),
    active = () => $("scale").value === "universe";
  const origin = [0, 0, 0],
    dot = (a, b) => a.reduce((s, x, i) => s + x * b[i], 0),
    plus = (a, b, k = 1) => a.map((x, i) => x + b[i] * k),
    mul = (a, k) => a.map((x) => x * k),
    unit = (a) => mul(a, 1 / max(length(a), 1e-12));
  function world(p) {
    const r = length(p);
    // Extend the logarithmic map smoothly into the stellar neighborhood.
    return mul(unit(p), Math.log1p(7 * r) + r / 22000);
  }
  const moons = [
    ["Moon", 2, 27.322, 0.32],
    ["Phobos", 3, 0.319, 0.23],
    ["Deimos", 3, 1.263, 0.37],
    ["Io", 4, 1.769, 0.41],
    ["Europa", 4, 3.551, 0.58],
    ["Ganymede", 4, 7.155, 0.77],
    ["Callisto", 4, 16.689, 0.98],
    ["Enceladus", 5, 1.37, 0.57],
    ["Titan", 5, 15.945, 0.86],
    ["Titania", 6, 8.706, 0.48],
    ["Triton", 7, -5.877, 0.5],
    ["Charon", 8, 6.387, 0.25],
  ];
  // Rounded RA (hours), declination (degrees), distance (ly).
  const stars = [
    ["Proxima Centauri", 14.495, -62.68, 4.24],
    ["Alpha Centauri AB", 14.66, -60.83, 4.37],
    ["Barnard’s Star", 17.964, 4.69, 5.96],
    ["Sirius", 6.752, -16.72, 8.6],
    ["Epsilon Eridani", 3.55, -9.46, 10.5],
  ];
  const starObjects = stars.map(([name, h, d, ly]) => {
    const a = h * 15 * rad,
      b = d * rad,
      e = 23.439 * rad,
      y = sin(a) * cos(b),
      z = sin(b);
    return {
      name,
      ly,
      p: world(
        mul(
          [cos(a) * cos(b), y * cos(e) + z * sin(e), z * cos(e) - y * sin(e)],
          ly * 63241,
        ),
      ),
      r: 0.21,
    };
  });
  const tracks = {},
    paths = {};
  let fleet = { sites: [], routes: [], ships: [], byId: new Map() };
  const asList = (value) =>
    Array.isArray(value)
      ? value
      : value && typeof value === "object"
        ? Object.entries(value).map(([id, item]) => ({ id, ...item }))
        : [];
  const asPoint = (value) =>
    Array.isArray(value) &&
    value.length >= 3 &&
    value.slice(0, 3).every((v) => Number.isFinite(Number(v)))
      ? value.slice(0, 3).map(Number)
      : null;
  const planId = (value) =>
    value && typeof value === "object"
      ? String(value.id ?? value.siteId ?? value.name ?? "")
      : String(value ?? "");
  function planFrom(detail) {
    const source = detail && typeof detail === "object" ? detail : {};
    const sites = asList(source.sites)
      .filter((site) => site && typeof site === "object")
      .map((site, index) => {
        const id = String(site.id ?? site.siteId ?? site.name ?? index);
        const body = site.body && typeof site.body === "object"
          ? site.body.name ?? site.body.id
          : site.bodyId ?? site.bodyName ?? site.body;
        return {
          id,
          name: String(site.name ?? site.label ?? body ?? id),
          body: body == null ? null : String(body),
          point: asPoint(site.point) || asPoint(site.au),
        };
      });
    const byId = new Map(sites.map((site) => [site.id, site]));
    const routes = asList(source.routes)
      .filter((route) => route && typeof route === "object")
      .map((route, index) => ({
        id: String(route.id ?? index),
        from: planId(route.from),
        to: planId(route.to),
        name: typeof route.name === "string" ? route.name : "",
      }))
      .filter((route) => route.from && route.to);
    const ships = asList(source.ships)
      .filter((ship) => ship && typeof ship === "object")
      .map((ship, index) => {
        const count = Number(ship.count);
        return {
          id: String(ship.id ?? index),
          name: typeof ship.name === "string" ? ship.name : "",
          siteId: planId(ship.siteId ?? ship.site ?? ""),
          count: Number.isFinite(count) && count > 0 ? count : 1,
        };
      })
      .filter((ship) => ship.siteId);
    return { sites, routes, ships, byId };
  }
  let transit = null;
  window.addEventListener("atlas:transit", ({ detail }) => {
    transit = detail;
    if (active()) render();
  });
  function setPlan(detail) {
    fleet = planFrom(detail);
    render();
  }
  window.addEventListener("atlas:plan", (event) => setPlan(event.detail));
  window.addEventListener("atlas:request-plan", () => render());
  function group(title, names) {
    const g = document.createElement("optgroup");
    g.label = title;
    for (const name of names) g.append(new Option(name, name));
    target.append(g);
  }
  group("Overview", ["Solar system", "Nearby stars"]);
  group(
    "Planets & Pluto",
    info.map((row) => row[0]),
  );
  group(
    "Moons · illustrative",
    moons.map((row) => row[0]),
  );
  group(
    "Stars",
    stars.map((row) => row[0]),
  );
  fetch("/tracks.json")
    .then((r) => r.json())
    .then((data) => {
      Object.assign(tracks, data);
      for (const [name, rows] of Object.entries(data))
        paths[name] = rows.map((row) => world(row.slice(1, 4)));
      group("Horizons", Object.keys(data));
      render();
    })
    .catch(() => put("modeTitle", "Universe · extra tracks unavailable"));
  const rand = random(227),
    belt = Array.from({ length: 1300 }, (_, i) => {
      const a = turn * rand(),
        r = i < 850 ? 2.1 + rand() * 1.15 : 36 + rand() * 13;
      return world([r * cos(a), r * sin(a), r * (rand() - 0.5) * 0.13]);
    });
  let center = origin,
    range = 14,
    free = false,
    transition,
    frame,
    hits = [],
    objects = [],
    eye,
    right,
    up,
    back;
  function hints() {
    $("fly").setAttribute("aria-pressed", String(free));
    put("fly", free ? "Resume orbit" : "Free flight");
    put(
      "guidance",
      !active()
        ? "Drag to rotate · Bodies enlarged"
        : free
          ? "Drag to look · WASD + Q/E · ± fly"
          : "Drag to orbit · Compressed · Bodies enlarged",
    );
  }
  function cancel() {
    cancelAnimationFrame(frame);
    transition = null;
  }
  function reset() {
    cancel();
    free = false;
    target.selectedIndex = 0;
    center = origin;
    range = 14;
    yaw = 0.5;
    tilt = 0.87;
    $("navigation").hidden = !active();
    put("modeTitle", active() ? "Universe · 3D" : "Map · planetary positions");
    hints();
  }
  function track(name) {
    cancel();
    if (free) center = plus(eye, back, -range);
    free = false;
    target.value = name;
    hints();
    transition = { from: center, start: performance.now(), range, yaw, tilt };
    if (matchMedia("(prefers-reduced-motion: reduce)").matches)
      transition.start -= 1200;
    render();
  }
  $("overlay").onchange = render;
  target.onchange = () => {
    const i = info.findIndex((row) => row[0] === target.value);
    if (i >= 0) choose(i);
    else track(target.value);
  };
  function fly() {
    cancel();
    free = true;
    center = eye;
    hints();
    map.focus({ preventScroll: true });
  }
  $("fly").onclick = () => {
    if (free) track(target.value);
    else {
      fly();
      render();
    }
  };
  function move(n) {
    cancel();
    if (free) center = plus(center, back, -n * range * 0.12);
    else range = clamp(range * 1.32 ** -n, 0.35, 180);
    render();
  }
  map.onwheel = (e) => {
    if (active()) {
      e.preventDefault();
      move(-Math.sign(e.deltaY));
    }
  };
  map.onkeydown = (e) => {
    if (!active()) return;
    const key = e.key.toLowerCase();
    if (!["w", "a", "s", "d", "q", "e"].includes(key)) return;
    e.preventDefault();
    if (!free) fly();
    center = plus(
      center,
      { w: back, s: back, a: right, d: right, q: up, e: up }[key],
      ("waq".includes(key) ? -1 : 1) * range * 0.06,
    );
    render();
  };
  map.addEventListener("pointerdown", () => {
    if (active()) cancel();
  });
  function emitPick(detail) {
    window.dispatchEvent(new CustomEvent("atlas:pick", { detail }));
  }
  function unproject(x, y) {
    if (!eye || !right || !up || !back || !range) return null;
    const w = map.clientWidth,
      h = map.clientHeight,
      f = min(w * 0.91, h * 0.98);
    if (!(f > 0)) return null;
    const base = plus(eye, back, -range);
    const q = plus(
      plus(base, right, ((x - w / 2) * range) / f),
      up,
      ((h * 0.51 - y) * range) / f,
    );
    const s = length(q);
    if (!(s > 0)) return [0, 0, 0];
    let lo = 0,
      hi = 1;
    while (hi < s) hi *= 2;
    for (let n = 0; n < 64; n++) {
      const mid = (lo + hi) / 2;
      if (Math.log1p(7 * mid) + mid / 22000 < s) lo = mid;
      else hi = mid;
    }
    return mul(unit(q), (lo + hi) / 2);
  }
  function pick(e, rect) {
    const x = e.clientX - rect.left,
      y = e.clientY - rect.top;
    // A station often shares its center with a planet. Prefer the nearest
    // marker, including when the Earth and Moon hit areas overlap.
    const distanceTo = (o) => hypot(o.x - x, o.y - y);
    const hit = hits.filter((o) => distanceTo(o) <= max(10, o.size))
      .sort((a, b) => distanceTo(a) - distanceTo(b) ||
        Number(!!b.siteId) - Number(!!a.siteId))[0];
    if (hit) {
      if (hit.siteId != null) return emitPick({ siteId: hit.siteId });
      emitPick({ body: hit.sun ? "Sun" : hit.name });
      if (hit.i != null) choose(hit.i);
      else if (!hit.sun) track(hit.name);
      return;
    }
    const point = unproject(x, y);
    if (point && point.every(Number.isFinite)) emitPick({ point });
  }
  function camera(obj) {
    const neighborhood = target.value === "Nearby stars";
    const dest = obj?.p || origin;
    if (transition) {
      const t = transition,
        u = clamp((performance.now() - t.start) / 1050, 0, 1),
        s = u * u * (3 - 2 * u);
      center = plus(t.from, plus(dest, t.from, -1), s);
      const end = neighborhood
        ? 104
        : !obj
          ? 14
          : obj.moon
            ? 0.42
            : obj.i === 5
              ? 2.2
              : obj.ly
                ? 3
                : obj.i != null
                  ? 1.18
                  : 0.95;
      range =
        t.range * (end / t.range) ** s +
        distance(dest, t.from) * sin(PI * s) * 0.48;
      // Approach planets from the sunlit side.
      const heading = obj && !obj.ly ? atan2(dest[0], dest[1]) + 0.65 : 0.5;
      yaw = t.yaw + s * atan2(sin(heading - t.yaw), cos(heading - t.yaw));
      tilt = t.tilt + s * ((obj ? 1.16 : 0.87) - t.tilt);
      if (u === 1) transition = null;
      else {
        cancelAnimationFrame(frame);
        const previous = performance.now();
        function next(now) {
          if (now - previous < 1000 / 30) frame = requestAnimationFrame(next);
          else render();
        }
        frame = requestAnimationFrame(next);
      }
    } else if (!free) center = dest;
    right = [cos(yaw), -sin(yaw), 0];
    up = [sin(yaw) * cos(tilt), cos(yaw) * cos(tilt), sin(tilt)];
    back = [-sin(yaw) * sin(tilt), -cos(yaw) * sin(tilt), cos(tilt)];
    eye = free ? center : plus(center, back, range);
    zoom = 14 / range;
  }
  function draw(bodies) {
    const [g, w, h] = plane("map"),
      f = min(w * 0.91, h * 0.98);
    if (!sky || sky.width !== w || sky.height !== h) sky = background(w, h);
    // Pan the decorative backdrop with the camera. Catalog stars use perspective.
    g.drawImage(
      sky,
      -w * 0.12 * (1 + sin(yaw)),
      -h * 0.12 * (1 + sin(tilt)),
      w * 1.24,
      h * 1.24,
    );
    objects = bodies.map((v, i) => ({
      name: info[i][0],
      i,
      p: world(v),
      au: length(v),
      r: info[i][6] * 0.011,
    }));
    objects.push(...starObjects);
    for (const [name, rows] of Object.entries(tracks)) {
      const v = sampleTrack(rows, day),
        option = target.querySelector('option[value="' + name + '"]');
      option.disabled = !v;
      if (v)
        objects.push({
          name,
          p: world(v),
          au: length(v),
          r: 0.063,
          track: true,
        });
    }
    if (target.selectedOptions[0].disabled) reset();
    const circles = [];
    for (const [j, [name, i, period, r]] of moons.entries()) {
      const parent = objects[i],
        at = (a) =>
          plus(parent.p, [r * cos(a), r * sin(a), 0.16 * r * sin(a + j)]);
      objects.push({
        name,
        p: at((turn * (day - 2451545)) / period + j),
        r: 0.029,
        moon: parent.name,
      });
      circles.push([parent, at]);
    }
    const bodyAt = new Map(objects.map((o) => [o.name, o]));
    for (const site of fleet.sites) {
      let at = site.point ? world(site.point) : null;
      if (!at && site.body) at = bodyAt.get(site.body)?.p || null;
      if (!at && bodyAt.has(site.name)) at = bodyAt.get(site.name).p;
      site._p = at;
      if (!at) continue;
      const count = fleet.ships
        .filter((ship) => ship.siteId === site.id)
        .reduce((sum, ship) => sum + ship.count, 0);
      objects.push({
        name: site.name,
        label: site.name + (count ? " ×" + count : ""),
        siteId: site.id,
        p: at,
        r: 0.043,
        fleet: true,
        count,
      });
    }
    const focus = objects.find((o) => o.name === target.value);
    camera(focus);
    const project = (p) => {
      const v = plus(p, eye, -1),
        z = dot(v, back) * -1;
      if (z < 0.025) return null;
      return {
        x: w / 2 + (f * dot(v, right)) / z,
        y: h * 0.51 - (f * dot(v, up)) / z,
        z,
      };
    };
    function line(list, color, width = 1) {
      g.beginPath();
      let pen = false;
      for (const p of list) {
        const q = project(p);
        if (q) {
          if (pen) g.lineTo(q.x, q.y);
          else g.moveTo(q.x, q.y);
        }
        pen = !!q;
      }
      g.strokeStyle = color;
      g.lineWidth = width;
      g.stroke();
    }
    const ring = (fn, n = 120) =>
      Array.from({ length: n + 1 }, (_, i) => fn((turn * i) / n));
    const field = $("overlay").value;
    const reading = (r) =>
      field === "flux"
        ? (1361 / r ** 2).toPrecision(3) + " W/m²"
        : (0.00593 / r ** 2).toPrecision(3) + " m/s²";
    g.font = "11px monospace";
    g.textAlign = "center";
    let marker;
    for (const route of fleet.routes) {
      const from = fleet.byId.get(route.from),
        to = fleet.byId.get(route.to);
      if (!from?._p || !to?._p) continue;
      const a = project(from._p),
        b = project(to._p);
      if (!a || !b) continue;
      g.beginPath();
      if (transit?.routeId === route.id) {
        const t = transit.fraction;
        marker = project(from._p.map((v, i) => (1 - t) * v + t * to._p[i]));
      }
      g.moveTo(a.x, a.y);
      g.lineTo(b.x, b.y);
      g.setLineDash([5, 5]);
      g.strokeStyle = "#b7c5ff8f";
      g.lineWidth = 1.25;
      g.stroke();
      g.setLineDash([]);
      const q = project(mul(plus(from._p, to._p), 0.5));
      if (q) {
        const text = route.name || from.name + " -> " + to.name;
        g.lineWidth = 3;
        g.strokeStyle = "#020812";
        g.strokeText(text, q.x, q.y);
        g.fillStyle = "#c7d2ff";
        g.fillText(text, q.x, q.y);
      }
    }
    if (field)
      for (const r of [0.5, 1, 2, 5, 10, 30]) {
        const color = field === "flux" ? "#ffba64" : "#60ceff";
        line(
          ring((a) => world([r * cos(a), r * sin(a), 0])),
          color + "85",
        );
        const q = project(world([r, 0, 0]));
        if (q) {
          g.fillStyle = color;
          g.fillText(reading(r), q.x, q.y);
        }
      }
    put(
      "telemetry",
      (free ? "Free · " : "") +
        (focus?.moon
          ? focus.moon + " · schematic"
          : focus?.ly
            ? focus.ly + " ly"
            : focus?.au
              ? focus.au.toFixed(3) +
                " AU" +
                (field ? " · " + reading(focus.au) : "")
              : field
                ? "1 AU · " + reading(1)
                : target.value === "Nearby stars"
                  ? "Stellar neighborhood"
                  : "Sun · J2000"),
    );
    g.fillStyle = "#d8c0a666";
    for (const p of belt) {
      const q = project(p);
      if (q) g.fillRect(q.x, q.y, 1.2, 1.2);
    }
    for (let i = 0; i < 9; i++) {
      const at = i < 8 ? orbit(i, day).at : null;
      line(
        at
          ? ring((a) => world(at(a)))
          : db.pluto.map((row) => world(row.slice(1, 4))),
        i === selected ? "#83efdbab" : "#91afd74f",
      );
    }
    line([objects[source].p, objects[selected].p], "#83efdb77");
    for (const [parent, at] of circles)
      if (distance(eye, parent.p) < 5) line(ring(at, 56), "#bad6fa50");
    for (const o of objects.filter((o) => o.track)) {
      const path = paths[o.name];
      if (o.name === "Voyager 1")
        line(
          [
            ...path.slice(
              0,
              tracks[o.name].findIndex((row) => row[0] >= day),
            ),
            o.p,
          ],
          "#ffc374c9",
          1.4,
        );
      else if (focus === o) line(path, "#ffbc7388");
    }
    const visible = [];
    for (const o of [
      ...objects,
      { name: "Solar system", sun: true, p: origin, r: 0.27 },
    ]) {
      const q = project(o.p);
      if (!o.fleet && o.ly && !focus?.ly && length(eye) < 18) continue;
      if (!o.fleet && !o.ly && !o.sun && length(eye) > 52 && focus !== o)
        continue;
      if (!q || q.z < o.r * 0.5 || (o.moon && q.z > 5 && focus !== o)) continue;
      const size = clamp(
        (f * o.r) / q.z,
        o.fleet ? 5 : o.ly ? 4 : o.track ? 3 : o.moon ? 2 : 3,
        min(w, h) * 0.44,
      );
      if (
        q.x < -size * 2 ||
        q.x > w + size * 2 ||
        q.y < -size * 2 ||
        q.y > h + size * 2
      )
        continue;
      visible.push({ ...o, ...q, size });
    }
    hits = visible.sort((a, b) => a.z - b.z);
    for (const o of [...hits].reverse()) {
      const { x, y, size: r, i } = o;
      if (o.sun || o.ly) Cosmos.sun(g, x, y, r);
      else if (o.fleet) {
        g.save();
        g.translate(x, y);
        g.rotate(PI / 4);
        g.fillStyle = o.count ? "#86e8ff" : "#ffd38a";
        g.strokeStyle = "#061225";
        g.lineWidth = 1.5;
        g.fillRect(-r * 0.62, -r * 0.62, r * 1.24, r * 1.24);
        g.strokeRect(-r * 0.62, -r * 0.62, r * 1.24, r * 1.24);
        if (o.count) {
          g.fillStyle = "#061225";
          g.font = "bold " + max(7, min(11, r)) + "px monospace";
          g.textAlign = "center";
          g.textBaseline = "middle";
          g.fillText(String(o.count), 0, 0.5);
        }
        g.restore();
      } else if (i != null) {
        const light = unit(mul(o.p, -1)),
          sun = [dot(light, right), -dot(light, up), dot(light, back)];
        const d = r * (i === 5 ? 4.52 : 2.2);
        const image = surfaces[i]
          ? Cosmos.globe(
              i,
              surfaces[i],
              longitudes[i] + yaw,
              clamp(
                Math.ceil(d * 1.3),
                28,
                transition || drag || timer ? 164 : 540,
              ),
              0,
              sun,
            )
          : planet(i);
        g.drawImage(image, x - d / 2, y - d / 2, d, d);
      } else if (o.name === "Voyager 1") {
        g.strokeStyle = "#ffce86";
        g.lineWidth = 2;
        g.beginPath();
        g.arc(x, y, r, 0, turn);
        g.moveTo(x - r * 1.6, y);
        g.lineTo(x + r * 1.6, y);
        g.moveTo(x, y - r * 1.6);
        g.lineTo(x, y + r * 1.6);
        g.stroke();
      } else {
        const grad = g.createRadialGradient(
          x - 0.4 * r,
          y - 0.35 * r,
          0,
          x,
          y,
          r,
        );
        grad.addColorStop(0, o.moon ? "#e0dbd2" : "#ffc891");
        grad.addColorStop(1, "#292835");
        g.fillStyle = grad;
        g.beginPath();
        g.arc(x, y, r, 0, turn);
        g.fill();
      }
    }
    const boxes = hits.map((o) => [o.x, o.y, o.size, o.size]);
    for (const o of [...hits].sort(
      (a, b) =>
        Number(b.name === target.value) - Number(a.name === target.value),
    )) {
      const name = o.sun ? "Sun" : o.label || o.name,
        x = o.x,
        half = g.measureText(name).width / 2 + 5;
      if (x < half || x > w - half) continue;
      const y = [o.y + o.size + 16, o.y - o.size - 10, o.y + o.size + 32].find(
        (v) =>
          v >= 54 &&
          v <= h - 37 &&
          !boxes.some(
            ([a, b, c, r = 7]) => abs(v - b) < 8 + r && abs(x - a) < half + c,
          ),
      );
      if (y === undefined) continue;
      boxes.push([x, y, half]);
      g.lineWidth = 3;
      g.strokeStyle = "#020812";
      g.strokeText(name, x, y);
      g.fillStyle =
        o.name === target.value || o.i === selected
          ? "#83efdb"
          : o.fleet
            ? "#ffd38a"
            : o.track
              ? "#ffce86"
              : "#dae6f6";
      g.fillText(name, x, y);
    }
    // Paint last so site icons cannot cover the departure or arrival.
    if (marker) {
      g.beginPath();
      g.arc(marker.x, marker.y, 8, 0, turn);
      g.strokeStyle = "#081329";
      g.lineWidth = 6;
      g.stroke();
      g.strokeStyle = "#57ffda";
      g.lineWidth = 3;
      g.stroke();
      g.fillStyle = "#57ffda";
      g.fillText(Math.round(transit.fraction * 100) + "%", marker.x, marker.y - 14);
    }
  }
  reset();
  return { active, draw, move, pick, reset, setPlan, track };
}
