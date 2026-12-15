/* Shared graphics for the three flight views. All textures are local. */
window.Cosmos = (() => {
  const { sin, cos, PI, sqrt, pow, abs, min, max, atan2 } = Math,
    tau = 2 * PI;
  const names = [
    "mercury",
    "venus_atmosphere",
    "earth_daymap",
    "mars",
    "jupiter",
    "saturn",
    "uranus",
    "neptune",
    "pluto",
  ];
  const maps = new Map();
  function surface(w, h = w) {
    const c = document.createElement("canvas");
    c.width = w;
    c.height = h;
    return c;
  }
  function random(seed) {
    return () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  }
  async function asset(name) {
    if (maps.has(name)) return maps.get(name);
    const task = (async () => {
      const im = new Image();
      im.src =
        "/textures/" + name + (name === "saturn_ring_alpha" ? ".png" : ".jpg");
      await im.decode();
      const w =
        name === "saturn_ring_alpha"
          ? 2048
          : name === "stars_milky_way"
            ? 2048
            : 1024;
      const c = surface(w, name === "saturn_ring_alpha" ? 1 : w / 2);
      const ctx = c.getContext("2d");
      ctx.drawImage(im, 0, 0, c.width, c.height);
      return name === "stars_milky_way" || name === "sun"
        ? c
        : ctx.getImageData(0, 0, c.width, c.height).data;
    })();
    maps.set(name, task);
    return task;
  }
  let galaxy, star;
  function sky(w, h) {
    const c = surface(w, h),
      g = c.getContext("2d"),
      rand = random(1717);
    g.fillStyle = "#01030a";
    g.fillRect(0, 0, w, h);
    if (galaxy) {
      const l = Math.hypot(w, h);
      g.save();
      g.translate(w * 0.5, h * 0.5);
      g.rotate(-Math.atan2(h, w) * 0.7);
      g.globalCompositeOperation = "lighter";
      g.globalAlpha = 0.76;
      for (let i = 0; i < 3; i++)
        g.drawImage(galaxy, -l * 0.63, -l * 0.31, l * 1.25, l * 0.625);
      g.restore();
    }
    g.globalCompositeOperation = "lighter";
    for (let k = 0; k < 90; k++) {
      const t = rand(),
        x = w * t,
        y = h * (0.87 - 0.74 * t + 0.23 * (rand() - 0.5)),
        s = (0.04 + 0.22 * rand()) * h;
      const cloud = g.createRadialGradient(x, y, 0, x, y, s);
      cloud.addColorStop(0, k % 5 ? "#2447830d" : "#99638b11");
      cloud.addColorStop(1, "transparent");
      g.fillStyle = cloud;
      g.fillRect(x - s, y - s, 2 * s, 2 * s);
    }
    for (let i = 0; i < (w * h) / 190; i++) {
      const x = w * rand(),
        y = h * rand(),
        r = 0.4 + 1.25 * rand() ** 15;
      g.globalAlpha = 0.15 + 0.6 * rand();
      g.fillStyle = i % 9 === 0 ? "#ffcb9c" : i % 4 ? "#dcedff" : "#7baeff";
      if (r > 1.5) {
        g.shadowBlur = 6;
        g.shadowColor = g.fillStyle;
      }
      g.fillRect(x, y, r, r);
      if (i % 407 === 0) {
        g.fillRect(x - 4, y, 9, 0.6);
        g.fillRect(x, y - 4, 0.6, 9);
      }
      g.shadowBlur = 0;
    }
    return c;
  }
  function photosphere(im) {
    const c = surface(840),
      g = c.getContext("2d"),
      rng = random(963);
    g.translate(420, 420);
    const corona = g.createRadialGradient(0, 0, 48, 0, 0, 420);
    for (const [a, b] of [
      [0, "#ffdf7c"],
      [0.048, "#ff9436bc"],
      [0.12, "#fe66146c"],
      [0.32, "#ff60121a"],
      [1, "#f4490000"],
    ])
      corona.addColorStop(a, b);
    g.fillStyle = corona;
    g.fillRect(-420, -420, 840, 840);
    g.globalCompositeOperation = "lighter";
    for (let i = 0; i < 1300; i++) {
      const a = rng() * tau,
        r = 65 + (20 + 40 * cos(a * 2) ** 6) * rng() ** 4;
      g.strokeStyle = "rgba(255,98,26," + (0.04 + 0.11 * rng()) + ")";
      g.lineWidth = rng() * 1.2;
      g.beginPath();
      g.moveTo(cos(a) * 59, sin(a) * 59);
      g.quadraticCurveTo(
        cos(a + 0.07) * 70,
        sin(a + 0.07) * 70,
        r * cos(a),
        r * sin(a),
      );
      g.stroke();
    }
    for (let i = 0; i < 21; i++) {
      g.rotate(rng() * tau);
      g.beginPath();
      g.moveTo(59, -6);
      g.bezierCurveTo(72 + rng() * 18, -18, 70 + rng() * 22, 10, 60, 7);
      g.strokeStyle = "#ff9f42a6";
      g.lineWidth = 0.85;
      g.stroke();
    }
    g.globalCompositeOperation = "source-over";
    g.beginPath();
    g.arc(0, 0, 64, 0, tau);
    g.clip();
    if (im) g.drawImage(im, 300, 80, 315, 315, -64, -64, 128, 128);
    const hot = g.createRadialGradient(-8, -8, 0, 0, 0, 64);
    hot.addColorStop(0, "#fffcd9dc");
    hot.addColorStop(0.77, "#ffe77866");
    hot.addColorStop(0.97, "#ff7e2355");
    hot.addColorStop(1, "#fffac0");
    g.fillStyle = hot;
    g.fillRect(-65, -65, 130, 130);
    return c;
  }
  function sun(ctx, x, y, r) {
    if (!star) star = photosphere(null);
    const w = (r * 840) / 64;
    ctx.drawImage(star, x - w / 2, y - w / 2, w, w);
  }
  async function init() {
    const [bg, im] = await Promise.all([
      asset("stars_milky_way"),
      asset("sun"),
    ]);
    galaxy = bg;
    star = photosphere(im);
  }
  async function load(i) {
    const map = await asset(names[i]);
    const night = i === 2 ? await asset("earth_nightmap") : null;
    const clouds = i === 2 ? await asset("earth_clouds") : null;
    const rings = i === 5 ? await asset("saturn_ring_alpha") : null;
    return { map, night, clouds, rings };
  }
  function globe(i, assets, lon = 0, size = 460, angle = 56, sunlight = null) {
    const { map, night, clouds, rings } = assets;
    const c = surface(size),
      ctx = c.getContext("2d"),
      pixels = ctx.createImageData(size, size),
      out = pixels.data;
    const sat = i === 5,
      earth = i === 2;
    const radius = size * (sat ? 0.221 : 0.455),
      tilt = [0.08, 0.035, 0.31, 0.29, 0.08, 0.35, 1.38, 0.32, 0.19][i];
    const ca = cos(tilt),
      sa = sin(tilt),
      obl = i === 4 ? 0.938 : sat ? 0.917 : 1;
    const elevation = sat ? 0.39 : i === 8 ? 0.63 : 0.14,
      ce = cos(elevation),
      se = sin(elevation);
    const center =
      [0.31, 0.4, 0.553, 0.267, 0.493, 0.35, 0.6, 0.5, 0.47][i] + lon / tau;
    const phase = (angle * PI) / 180,
      left = sunlight?.[0] ?? -cos(0.31) * sin(phase),
      up = sunlight?.[1] ?? -sin(0.31) * sin(phase),
      front = sunlight?.[2] ?? cos(phase);
    // Approximate Rayleigh angular dependence, normalized over solid angle.
    const scattering = sunlight ? 0.75 * (1 + front * front) : 1;
    const lx = ca * left - sa * up,
      ly = sa * left + ca * up,
      lz = front;
    const air = earth
      ? [0.25, 0.57, 1]
      : i === 3
        ? [0.98, 0.47, 0.21]
        : i === 7
          ? [0.21, 0.52, 1]
          : i === 6
            ? [0.41, 0.95, 1]
            : [1, 0.84, 0.62];
    for (let j = 0; j < size; j++)
      for (let k = 0; k < size; k++) {
        const U = (k + 0.5 - size / 2) / radius,
          V = (j + 0.5 - size / 2) / radius;
        const x = ca * U - sa * V,
          y = sa * U + ca * V,
          sy = y / obl,
          rs = x * x + sy * sy;
        const off = 4 * (j * size + k);
        if (rs < 1) {
          const z = sqrt(1 - rs);
          const u = center + atan2(x, sy * se + z * ce) / tau;
          const v = 0.5 + Math.asin(max(-1, min(1, sy * ce - z * se))) / PI;
          const index =
            (min(511, (v * 512) | 0) * 1024 +
              (((u * 1024 + 8192) | 0) & 1023)) *
            4;
          const light = lx * x + ly * sy + lz * z,
            lit = max(0, light);
          let shade = 0.045 + 1.1 * lit ** 0.57;
          const rim =
            (1 - z) ** 3 *
            (0.11 + lit) *
            (earth ? 160 : i === 0 || i === 8 ? 14 : 54);
          const cloud = earth ? min(1, clouds[index] / 220) : 0;
          const city = earth
            ? max(0, min(1, -light * 5)) * (1 - cloud * 0.9)
            : 0;
          const ocean = earth
            ? max(0, min(1, (map[index + 2] - map[index]) / 40))
            : 0;
          const spec = earth
            ? 130 * ocean * (1 - cloud) * max(0, 2 * z * light - lz) ** 28
            : 0;
          if (sat) {
            const t = (y * ce - z * se) / (lz * se - ly * ce);
            if (t > 0) {
              const d = Math.hypot(x + t * lx, (y + t * ly) / se);
              if (d > 1.21 && d < 2.19)
                shade *= 1 - (0.71 * rings[floorIndex(d) * 4 + 3]) / 255;
            }
          }
          for (let q = 0; q < 3; q++) {
            const raw = map[index + q] * (1 - cloud) + cloud * 250;
            out[off + q] =
              raw * shade +
              rim * air[q] * scattering +
              spec +
              (earth ? night[index + q] * city : 0);
          }
          out[off + 3] = 255;
        } else if (rs < 1.075 && i !== 0 && i !== 8) {
          const glow =
            (1 - (rs - 1) / 0.075) ** 3 * max(0.05, lx * x + ly * sy);
          for (let q = 0; q < 3; q++) out[off + q] = air[q] * 255;
          out[off + 3] = glow * scattering * (earth ? 190 : 70);
        }
        if (!sat) continue;
        const d = Math.hypot(x, y / se);
        if (d < 1.21 || d > 2.19 || (rs < 1 && y < 0)) continue;
        const idx = floorIndex(d) * 4;
        const z = (y * ce) / se,
          dot = lx * x + ly * y + lz * z;
        const shade = dot < 0 && d * d - dot * dot < 0.97 ? 0.16 : 1.12;
        const opacity = rings[idx + 3] / 255;
        const old = (out[off + 3] / 255) * (1 - opacity),
          a = opacity + old;
        if (a > 0)
          for (let q = 0; q < 3; q++)
            out[off + q] =
              (old * out[off + q] + opacity * rings[idx + q] * shade) / a;
        out[off + 3] = 255 * a;
      }
    function floorIndex(r) {
      return min(2047, max(0, Math.floor(((r - 1.21) / 0.98) * 2048)));
    }
    ctx.putImageData(pixels, 0, 0);
    return c;
  }
  return { sky, sun, globe, load, init };
})();
