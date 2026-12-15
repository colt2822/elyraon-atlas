"use strict";
// JPL mean radii (km), rounded gravitational parameters (km³/s²),
// primary, approximate orbital radius (km), surface allowed.
const NetworkModel = (() => {
  const au = 149597870.7;
  const bodies = {
    Mercury: [2439.4, 22032, "Sun", 0.3871 * au, true],
    Venus: [6051.8, 324859, "Sun", 0.7233 * au, true],
    Earth: [6371, 398600.44, "Sun", au, true],
    Moon: [1737.4, 4902.8, "Earth", 384400, true],
    Mars: [3389.5, 42828.4, "Sun", 1.52371 * au, true],
    Phobos: [11.08, 0.0007087, "Mars", 9376, true],
    Deimos: [6.2, 0.0000962, "Mars", 23463, true],
    Jupiter: [69911, 126686534, "Sun", 5.2029 * au, false],
    Io: [1821.5, 5959.9, "Jupiter", 421800, true],
    Europa: [1560.8, 3202.7, "Jupiter", 671100, true],
    Ganymede: [2631.2, 9887.8, "Jupiter", 1070400, true],
    Callisto: [2410.3, 7179.3, "Jupiter", 1882700, true],
    Saturn: [58232, 37931207, "Sun", 9.537 * au, false],
    Titan: [2574.76, 8978.1, "Saturn", 1221900, true],
    Enceladus: [252.1, 7.21, "Saturn", 238000, true],
    Uranus: [25362, 5793951, "Sun", 19.19 * au, false],
    Titania: [788.9, 226.9, "Uranus", 435900, true],
    Neptune: [24622, 6835100, "Sun", 30.07 * au, false],
    Triton: [1352.6, 1428.5, "Neptune", 354800, true],
    Pluto: [1188.3, 869.6, "Sun", 39.48 * au, true],
    Charon: [606, 106.1, "Pluto", 19596, true],
    Ceres: [469.7, 62.63, "Sun", 2.77 * au, true],
    Eris: [1163, 1099, "Sun", 67.8 * au, true],
  };
  // Illustrative per-unit masses (kg) and daily rates (kg per unit-day).
  const profiles = {
    Human: { unit: 90, support: 450, daily: 4 },
    Robot: { unit: 180, support: 35, daily: 0.1 },
    Probe: { unit: 25, support: 5, daily: 0 },
  };
  const defaults = { ...profiles };
  function setProfiles(snapshot) {
    for (const name of Object.keys(profiles)) delete profiles[name];
    Object.assign(profiles, defaults, snapshot);
  }
  const sunMu = 132712440018;
  const nonnegative = (n) => Number.isFinite(n) && n >= 0;
  const knownBody = (body) =>
    typeof body === "string" && Object.hasOwn(bodies, body);

  // The circular Hill radius is an outer plausibility screen only.
  // https://academic.oup.com/mnras/article/472/1/8/4004754 section 5.1.
  function locationError(x) {
    if (!x || !["Station", "Base"].includes(x.kind))
      return "Choose a station or a base.";
    if (!nonnegative(x.alt)) return "Enter a nonnegative altitude in km.";
    if (x.kind === "Base" && x.alt !== 0)
      return "A surface base requires zero altitude.";
    if (x.kind === "Station" && x.alt === 0)
      return "Enter a positive station altitude.";
    if (x.body === "Custom")
      return typeof x.custom === "string" && x.custom.trim()
        ? ""
        : "Name the custom body.";
    if (!knownBody(x.body)) return "Choose a known body or a custom location.";
    const [radius, gm, primary, orbit, surface] = bodies[x.body];
    if (x.kind === "Base")
      return surface ? "" : "This giant planet requires a station.";
    const parentGM = primary === "Sun" ? sunMu : bodies[primary][1];
    const hill = orbit * Math.cbrt(gm / (3 * parentGM));
    if (radius + x.alt >= hill)
      return (
        "Station outside the approximate Hill sphere. Use an altitude below " +
        (hill - radius).toPrecision(4) +
        " km."
      );
    return "";
  }
  function manifest(x, days) {
    if (
      !x ||
      !Number.isSafeInteger(x.count) ||
      x.count < 0 ||
      ![x.unit, x.support, x.daily, x.dry, days].every(nonnegative)
    )
      return null;
    const equipment = x.count * (x.unit + x.support),
      supplies = x.count * x.daily * days;
    const total = x.dry + equipment + supplies;
    if (!Number.isFinite(total) || x.dry + equipment <= 0) return null;
    return { equipment, supplies, total };
  }
  function validProfile(x) {
    return typeof x?.profile === "string" && Object.hasOwn(profiles, x.profile);
  }
  function siteError(x) {
    return (
      locationError(x) ||
      (!validProfile(x)
        ? "Choose a crew profile."
        : !manifest(x, x.days)
          ? "Check the site mass, whole unit count and days. Dry mass plus equipment must be positive."
          : "")
    );
  }
  // An endpoint either sits directly in the transfer frame or has a local
  // escape/capture hyperbola. Surface endpoints start/end at rest.
  function estimate(a, b) {
    if (
      locationError(a) ||
      locationError(b) ||
      !knownBody(a.body) ||
      !knownBody(b.body)
    )
      return null;
    const A = bodies[a.body],
      B = bodies[b.body];
    const same = a.body === b.body;
    const primary = same
      ? a.body
      : A[2] === B[2]
        ? A[2]
        : A[2] === b.body
          ? b.body
          : B[2] === a.body
            ? a.body
            : null;
    if (!primary) return null;
    const mu = primary === "Sun" ? sunMu : bodies[primary][1];
    const radius = (x, data) =>
      x.body === primary ? data[0] + x.alt : data[3];
    const r = radius(a, A),
      s = radius(b, B);
    if (r === s) return null;
    const axis = (r + s) / 2;
    function burn(x, data, d) {
      const v = Math.sqrt(mu * (2 / d - 1 / axis));
      const circular = Math.sqrt(mu / d);
      if (x.body === primary)
        return x.kind === "Base" ? v : Math.abs(v - circular);
      const vc = Math.sqrt(data[1] / (data[0] + x.alt));
      return (
        Math.hypot(v - circular, Math.SQRT2 * vc) - (x.kind === "Base" ? 0 : vc)
      );
    }
    const departure = burn(a, A, r),
      arrival = burn(b, B, s);
    return {
      departure,
      arrival,
      dv: departure + arrival,
      days: (Math.PI * Math.sqrt(axis ** 3 / mu)) / 86400,
      primary,
    };
  }
  function calculate(route, sites) {
    if (
      !route ||
      !Array.isArray(sites) ||
      !route.from ||
      !route.to ||
      route.from === route.to
    )
      return "Choose two different sites.";
    const a = sites.find((x) => x?.id === route.from),
      b = sites.find((x) => x?.id === route.to);
    if (!a || !b) return "Select existing departure and arrival sites.";
    const error = siteError(a) || siteError(b);
    if (error) return error;
    if (!validProfile(route)) return "Choose a ship crew profile.";
    if (!["Manual", "Auto"].includes(route.mode))
      return "Choose Auto or Manual.";
    if (
      !nonnegative(route.cargo) ||
      !nonnegative(route.share) ||
      route.share > 100
    )
      return "Use nonnegative cargo and a destination share from 0 to 100%.";
    if (!Number.isFinite(route.isp) || route.isp <= 0)
      return "Specific impulse must be positive.";
    const trip =
      route.mode === "Manual"
        ? { dv: route.dv, days: route.days }
        : estimate(a, b);
    if (!trip)
      return "Use Manual for custom bodies, equal orbital radii or transfers across different systems.";
    if (!nonnegative(trip.dv) || !Number.isFinite(trip.days) || trip.days <= 0)
      return "Enter positive flight time and nonnegative delta-v.";
    const crew = manifest(route, trip.days);
    if (!crew)
      return "Check ship masses and whole unit count. Dry mass plus equipment must be positive.";
    const delivery =
      route.cargo + manifest(b, b.days).total * (route.share / 100);
    const carried = crew.total + delivery;
    // The final burn still carries all stores. Use expm1 for small delta-v.
    const fuel = carried * Math.expm1((trip.dv * 1000) / (9.80665 * route.isp));
    const wet = carried + fuel;
    if (!Number.isFinite(wet))
      return "Mass exceeds the model's numeric range. Check inputs and units.";
    return { ...trip, ...crew, delivery, carried, fuel, wet };
  }
  function budget(route, sites) {
    const result = calculate(route, sites);
    return typeof result === "string" ? null : result;
  }
  function routeError(route, sites) {
    const result = calculate(route, sites);
    return typeof result === "string" ? result : "";
  }
  const storageKey = "atlas.network.v1";
  function readRevision(store) {
    const value = Number(store.getItem(storageKey + ".rev"));
    if (!Number.isSafeInteger(value) || value < 0 || value >= Number.MAX_SAFE_INTEGER)
      throw new Error("Invalid plan revision.");
    return value;
  }
  const bundleKey = "atlas.workbench.bundle.v1";
  function commitPlan(store, data, expected, expectedText, bundle) {
    const current = readRevision(store);
    if (current !== expected) throw new Error("Plan changed in another tab. Refresh before saving.");
    const previous = store.getItem(storageKey);
    if (expectedText !== undefined && previous !== expectedText)
      throw new Error("Plan changed in another tab. Refresh before saving.");
    const oldBundle = store.getItem(bundleKey);
    const backup = storageKey + ".backup";
    if (previous !== null && store.getItem(backup) === null)
      store.setItem(backup, previous);
    store.setItem(storageKey, JSON.stringify(data));
    try {
      if (bundle !== undefined) store.setItem(bundleKey, JSON.stringify(bundle));
      store.setItem(storageKey + ".rev", String(current + 1));
    } catch (error) {
      if (previous === null) store.removeItem(storageKey);
      else store.setItem(storageKey, previous);
      if (bundle !== undefined && store.getItem(bundleKey) !== oldBundle) {
        if (oldBundle === null) store.removeItem(bundleKey);
        else store.setItem(bundleKey, oldBundle);
      }
      throw error;
    }
    return current + 1;
  }
  return {
    storageKey, bundleKey, readRevision, commitPlan,
    bodies,
    profiles, setProfiles,
    manifest,
    estimate,
    budget,
    siteError,
    routeError,
  };
})();
if (typeof module !== "undefined") module.exports = NetworkModel;
