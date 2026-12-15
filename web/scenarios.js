"use strict";
/*
 * AtlasScenarios — reusable scenario import/export/fork library.
 *
 * Browser: load after web/network-model.js; exposes globalThis.AtlasScenarios.
 * Node: require("./web/scenarios.js"); NetworkModel is loaded lazily from
 *       ./network-model.js unless injected with setNetworkModel().
 *
 * No network access and no remote schema resolution are performed.
 */
(function (root, factory) {
  /* `root` is passed in so the factory closure can see it in every runtime. */
  const api = factory(root);
  if (typeof module === "object" && module && module.exports) {
    module.exports = api;
  } else {
    root.AtlasScenarios = api;
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function (root) {
  "use strict";

  const ENGINE = "atlas-network-model/1";
  const BUNDLE_FORMAT = "atlas.scenario";
  const BUNDLE_VERSION = 1;
  const PLAN_VERSION = 2;
  const MAX = 1e12;
  const HASH_RE = /^[0-9a-f]{64}$/;
  const ID_RE = /^[A-Za-z0-9_-]{1,64}$/;
  const PROFILE_NAME_RE = /^[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}$/;
  const RESERVED_NAMES = new Set(["__proto__", "prototype", "constructor"]);
  const CONTROL_RE = /[\u0000-\u001f\u007f]/;

  const DEFAULT_PROFILES = {
    Human: { unit: 90, support: 450, daily: 4 },
    Robot: { unit: 180, support: 35, daily: 0.1 },
    Probe: { unit: 25, support: 5, daily: 0 },
  };

  const PLAN_KEYS = new Set(["version", "sites", "routes", "chain", "ships"]);
  const BUNDLE_KEYS = new Set([
    "format",
    "version",
    "engine",
    "parentHash",
    "plan",
    "profiles",
    "hash",
  ]);
  const SITE_KEYS = new Set([
    "id",
    "name",
    "kind",
    "body",
    "custom",
    "point",
    "alt",
    "dry",
    "days",
    "profile",
    "count",
    "unit",
    "support",
    "daily",
  ]);
  const ROUTE_KEYS = new Set([
    "id",
    "name",
    "from",
    "to",
    "mode",
    "days",
    "dv",
    "isp",
    "cargo",
    "share",
    "dry",
    "profile",
    "count",
    "unit",
    "support",
    "daily",
  ]);
  const SHIP_KEYS = new Set([
    "id",
    "siteId",
    "name",
    "count",
    "dry",
    "profile",
    "crew",
  ]);
  const PROFILE_KEYS = new Set(["unit", "support", "daily"]);
  const CHANGE_KEYS = new Set([
    "profiles",
    "profile",
    "plan",
    "version",
    "sites",
    "routes",
    "chain",
    "ships",
  ]);

  let injectedModel = null;

  function fail(message) {
    throw new Error("AtlasScenarios: " + message);
  }

  function model() {
    if (injectedModel) return injectedModel;
    /* A browser loads web/network-model.js as a script, so it is both a global
     * lexical binding and a property of the global object. Resolve it through
     * `root` first: that is safe in every runtime, including Node modules
     * where a bare `NetworkModel` identifier is not declared. */
    if (root && root.NetworkModel) return root.NetworkModel;
    try {
      if (typeof NetworkModel !== "undefined" && NetworkModel) return NetworkModel;
    } catch (_) {
      /* Not present as a global lexical binding. */
    }
    if (typeof require === "function") {
      try {
        return require("./network-model.js");
      } catch (error) {
        fail("NetworkModel could not be loaded: " + error.message);
      }
    }
    fail(
      "NetworkModel is unavailable. Load web/network-model.js first or inject it with setNetworkModel().",
    );
  }

  function setNetworkModel(value) {
    if (!value || typeof value !== "object") fail("NetworkModel must be an object.");
    for (const name of ["siteError", "routeError", "budget", "profiles", "bodies"])
      if (!(name in value)) fail("NetworkModel is missing " + name + ".");
    injectedModel = value;
    return api;
  }

  function isPlain(value) {
    if (value === null || typeof value !== "object" || Array.isArray(value))
      return false;
    const proto = Object.getPrototypeOf(value);
    return proto === Object.prototype || proto === null;
  }

  function assertPlain(value, path) {
    if (!isPlain(value)) fail(path + " must be a plain object.");
  }

  function assertAllowed(object, allowed, path) {
    for (const key of Object.keys(object))
      if (!allowed.has(key))
        fail(path + ' has unknown property "' + key + '".');
    for (const symbol of Object.getOwnPropertySymbols(object))
      fail(path + " has an unsupported symbol property.");
  }

  function assertArray(value, path) {
    if (!Array.isArray(value)) fail(path + " must be an array.");
  }

  function textValue(value, path, max = 56) {
    if (
      typeof value !== "string" ||
      !value.trim() ||
      value.length > max ||
      CONTROL_RE.test(value)
    )
      fail(path + " must be 1-" + max + " printable characters.");
    return value;
  }

  function idValue(value, path) {
    if (typeof value !== "string" || !ID_RE.test(value))
      fail(path + " must match [A-Za-z0-9_-]{1,64}.");
    return value;
  }

  function profileName(value, path) {
    if (
      typeof value !== "string" ||
      !PROFILE_NAME_RE.test(value) ||
      RESERVED_NAMES.has(value)
    )
      fail(path + " is not a valid crew profile name.");
    return value;
  }

  function numberValue(value, path, options) {
    const opts = options || {};
    if (typeof value !== "number" || !Number.isFinite(value))
      fail(path + " must be a finite number.");
    if (opts.integer && !Number.isSafeInteger(value))
      fail(path + " must be a whole number.");
    if (value < (opts.min === undefined ? 0 : opts.min) || value > (opts.max === undefined ? MAX : opts.max))
      fail(path + " is outside the allowed range.");
    if (opts.positive && value <= 0) fail(path + " must be positive.");
    return value;
  }

  function pointValue(value, path) {
    if (!Array.isArray(value) || value.length !== 3)
      fail(path + " must be [x, y, z] AU.");
    return value.map((coordinate, index) =>
      numberValue(coordinate, path + "[" + index + "]", {
        min: -1e9,
        max: 1e9,
      }),
    );
  }

  function deepFreeze(value) {
    if (value && typeof value === "object" && !Object.isFrozen(value)) {
      Object.freeze(value);
      for (const key of Object.keys(value)) deepFreeze(value[key]);
    }
    return value;
  }

  function cloneJson(value) {
    return JSON.parse(JSON.stringify(value));
  }

  function validateProfiles(input) {
    assertPlain(input, "profiles");
    const names = Object.keys(input);
    if (names.length > 64) fail("profiles may contain at most 64 entries.");
    const output = {};
    for (const name of names) {
      const path = 'profiles["' + name + '"]';
      profileName(name, path);
      const profile = input[name];
      assertPlain(profile, path);
      assertAllowed(profile, PROFILE_KEYS, path);
      output[name] = {
        unit: numberValue(profile.unit, path + ".unit"),
        support: numberValue(profile.support, path + ".support"),
        daily: numberValue(profile.daily, path + ".daily"),
      };
    }
    return output;
  }

  function effectiveProfiles(input) {
    const overrides = validateProfiles(input == null ? {} : input);
    const output = {};
    for (const [name, profile] of Object.entries(DEFAULT_PROFILES))
      output[name] = { ...profile };
    for (const [name, profile] of Object.entries(overrides))
      output[name] = { ...profile };
    return output;
  }

  function modelCheck(check, path) {
    let problem;
    try {
      problem = check();
    } catch (error) {
      fail(path + ": NetworkModel rejected the value (" + error.message + ").");
    }
    if (problem) fail(path + ": " + problem);
  }

  function cleanSite(raw, index, network) {
    const path = "sites[" + index + "]";
    assertPlain(raw, path);
    assertAllowed(raw, SITE_KEYS, path);
    const id = idValue(raw.id, path + ".id");
    const name = textValue(raw.name, path + ".name");
    if (raw.kind !== "Station" && raw.kind !== "Base")
      fail(path + '.kind must be "Station" or "Base".');
    if (typeof raw.body !== "string") fail(path + ".body must be a string.");
    const body = raw.body;
    const known = Object.hasOwn(network.bodies, body);
    if (!known && body !== "Custom")
      fail(path + ".body must be a known body or Custom.");
    let custom = "";
    if (raw.custom !== undefined) {
      if (typeof raw.custom !== "string") fail(path + ".custom must be a string.");
      if (raw.custom.length > 56 || CONTROL_RE.test(raw.custom))
        fail(path + ".custom must be at most 56 printable characters.");
      custom = raw.custom;
    }
    if (body === "Custom" && !custom.trim())
      fail(path + '.custom is required when body is "Custom".');
    const alt = numberValue(raw.alt, path + ".alt");
    const dry = numberValue(raw.dry, path + ".dry");
    const days = numberValue(raw.days, path + ".days");
    const profile = profileName(raw.profile, path + ".profile");
    const count = numberValue(raw.count, path + ".count", { integer: true });
    const unit = numberValue(raw.unit, path + ".unit");
    const support = numberValue(raw.support, path + ".support");
    const daily = numberValue(raw.daily, path + ".daily");
    const clean = {
      id,
      name,
      kind: raw.kind,
      body,
      custom,
      alt,
      dry,
      days,
      profile,
      count,
      unit,
      support,
      daily,
    };
    if (raw.point !== undefined) clean.point = pointValue(raw.point, path + ".point");
    modelCheck(() => network.siteError({ ...clean, profile: "Human" }), path);
    return clean;
  }

  function cleanRoute(raw, index, sites, network) {
    const path = "routes[" + index + "]";
    assertPlain(raw, path);
    assertAllowed(raw, ROUTE_KEYS, path);
    const id = idValue(raw.id, path + ".id");
    const name = textValue(raw.name, path + ".name");
    const from = idValue(raw.from, path + ".from");
    const to = idValue(raw.to, path + ".to");
    if (from === to) fail(path + " must connect two different sites.");
    if (!sites.some((site) => site.id === from))
      fail(path + ".from references a missing site.");
    if (!sites.some((site) => site.id === to))
      fail(path + ".to references a missing site.");
    if (raw.mode !== "Auto" && raw.mode !== "Manual")
      fail(path + '.mode must be "Auto" or "Manual".');
    const days = numberValue(raw.days, path + ".days");
    const dv = numberValue(raw.dv, path + ".dv");
    const isp = numberValue(raw.isp, path + ".isp", { positive: true });
    const cargo = numberValue(raw.cargo, path + ".cargo");
    const share = numberValue(raw.share, path + ".share", { max: 100 });
    const dry = numberValue(raw.dry, path + ".dry");
    const profile = profileName(raw.profile, path + ".profile");
    const count = numberValue(raw.count, path + ".count", { integer: true });
    const unit = numberValue(raw.unit, path + ".unit");
    const support = numberValue(raw.support, path + ".support");
    const daily = numberValue(raw.daily, path + ".daily");
    const clean = {
      id,
      name,
      from,
      to,
      mode: raw.mode,
      days,
      dv,
      isp,
      cargo,
      share,
      dry,
      profile,
      count,
      unit,
      support,
      daily,
    };
    modelCheck(
      () =>
        network.routeError(
          { ...clean, profile: "Human" },
          sites.map((site) => ({ ...site, profile: "Human" })),
        ),
      path,
    );
    return clean;
  }

  function cleanShip(raw, index, siteIds, network) {
    const path = "ships[" + index + "]";
    assertPlain(raw, path);
    assertAllowed(raw, SHIP_KEYS, path);
    const id = idValue(raw.id, path + ".id");
    const siteId = idValue(raw.siteId, path + ".siteId");
    if (!siteIds.has(siteId)) fail(path + ".siteId references a missing site.");
    const name = textValue(raw.name, path + ".name");
    const count = numberValue(raw.count, path + ".count", { integer: true });
    const dry = numberValue(raw.dry, path + ".dry");
    const profile = profileName(raw.profile, path + ".profile");
    const crew =
      raw.crew === undefined
        ? 0
        : numberValue(raw.crew, path + ".crew", { integer: true });
    if (!Object.hasOwn(network.profiles, profile) && !profile)
      fail(path + ".profile is invalid.");
    return { id, siteId, name, count, dry, profile, crew };
  }

  function validate(plan) {
    assertPlain(plan, "plan");
    if (plan.version !== 1 && plan.version !== 2)
      fail("plan.version must be 1 (legacy) or 2.");
    assertAllowed(plan, PLAN_KEYS, "plan");
    assertArray(plan.sites, "plan.sites");
    assertArray(plan.routes, "plan.routes");
    if (plan.chain === undefined) fail("plan.chain is required.");
    assertArray(plan.chain, "plan.chain");
    if (plan.ships !== undefined) assertArray(plan.ships, "plan.ships");
    if (plan.sites.length > 200) fail("plan.sites exceeds 200 entries.");
    if (plan.routes.length > 500) fail("plan.routes exceeds 500 entries.");
    if (plan.chain.length > 1000) fail("plan.chain exceeds 1000 entries.");
    if (plan.ships !== undefined && plan.ships.length > 1000)
      fail("plan.ships exceeds 1000 entries.");

    const network = model();
    const ids = new Set();
    const sites = plan.sites.map((site, index) => {
      const clean = cleanSite(site, index, network);
      if (ids.has(clean.id)) fail("Duplicate plan identifier: " + clean.id);
      ids.add(clean.id);
      return clean;
    });
    const routes = plan.routes.map((route, index) => {
      const clean = cleanRoute(route, index, sites, network);
      if (ids.has(clean.id)) fail("Duplicate plan identifier: " + clean.id);
      ids.add(clean.id);
      return clean;
    });
    const siteIds = new Set(sites.map((site) => site.id));
    const ships = (plan.ships === undefined ? [] : plan.ships).map((ship, index) => {
      const clean = cleanShip(ship, index, siteIds, network);
      if (ids.has(clean.id)) fail("Duplicate plan identifier: " + clean.id);
      ids.add(clean.id);
      return clean;
    });

    const routeById = new Map(routes.map((route) => [route.id, route]));
    let previous = null;
    const chain = plan.chain.map((id, index) => {
      const routeId = idValue(id, "plan.chain[" + index + "]");
      const route = routeById.get(routeId);
      if (!route) fail("plan.chain[" + index + "] references a missing route.");
      if (previous !== null && route.from !== previous)
        fail("plan.chain[" + index + "] is disconnected.");
      previous = route.to;
      return routeId;
    });

    return { version: PLAN_VERSION, sites, routes, chain, ships };
  }

  function stableStringify(value) {
    const stack = new Set();
    function walk(item) {
      if (item === null) return "null";
      const type = typeof item;
      if (type === "number") {
        if (!Number.isFinite(item)) fail("Cannot hash a non-finite number.");
        return JSON.stringify(item);
      }
      if (type === "string" || type === "boolean") return JSON.stringify(item);
      if (type !== "object") fail("Cannot hash a non-JSON value.");
      if (stack.has(item)) fail("Cannot hash a cyclic value.");
      stack.add(item);
      let result;
      if (Array.isArray(item)) {
        result = "[" + item.map(walk).join(",") + "]";
      } else {
        const keys = Object.keys(item).sort();
        result =
          "{" +
          keys
            .map((key) => JSON.stringify(key) + ":" + walk(item[key]))
            .join(",") +
          "}";
      }
      stack.delete(item);
      return result;
    }
    return walk(value);
  }

  async function sha256(text) {
    const bytes =
      typeof TextEncoder === "function"
        ? new TextEncoder().encode(text)
        : null;
    if (root.crypto && root.crypto.subtle && bytes)
      try {
        const digest = await root.crypto.subtle.digest("SHA-256", bytes);
        return Array.from(new Uint8Array(digest))
          .map((byte) => byte.toString(16).padStart(2, "0"))
          .join("");
      } catch (_) {
        /* Fall through to a synchronous runtime implementation. */
      }
    if (typeof require === "function") {
      try {
        const crypto = require("node:crypto");
        return crypto.createHash("sha256").update(text, "utf8").digest("hex");
      } catch (error) {
        fail("SHA-256 is unavailable: " + error.message);
      }
    }
    fail("SHA-256 is unavailable in this environment.");
  }

  function referencedProfiles(plan) {
    const names = new Set();
    for (const site of plan.sites) names.add(site.profile);
    for (const route of plan.routes) names.add(route.profile);
    for (const ship of plan.ships) names.add(ship.profile);
    return names;
  }

  function requireProfileSnapshot(plan, profiles, context) {
    for (const name of referencedProfiles(plan))
      if (!Object.hasOwn(profiles, name))
        fail(context + ': missing crew profile "' + name + '".');
  }

  async function pack(plan, profiles, parentHash = null) {
    const cleanPlan = validate(plan);
    const snapshot = effectiveProfiles(profiles);
    requireProfileSnapshot(cleanPlan, snapshot, "pack");
    let parent = null;
    if (parentHash !== null && parentHash !== undefined) {
      if (typeof parentHash !== "string" || !HASH_RE.test(parentHash.toLowerCase()))
        fail("parentHash must be null or a SHA-256 hex digest.");
      parent = parentHash.toLowerCase();
    }
    const payload = {
      format: BUNDLE_FORMAT,
      version: BUNDLE_VERSION,
      engine: ENGINE,
      parentHash: parent,
      plan: cleanPlan,
      profiles: snapshot,
    };
    const hash = await sha256(stableStringify(payload));
    return {
      format: payload.format,
      version: payload.version,
      engine: payload.engine,
      parentHash: parent,
      plan: cleanPlan,
      profiles: deepFreeze(snapshot),
      hash,
    };
  }

  function parseMaybeJson(value, path) {
    if (typeof value !== "string") return value;
    try {
      return JSON.parse(value);
    } catch (error) {
      fail(path + " is not valid JSON: " + error.message);
    }
  }

  async function unpack(input) {
    const bundle = parseMaybeJson(input, "bundle");
    assertPlain(bundle, "bundle");
    assertAllowed(bundle, BUNDLE_KEYS, "bundle");
    if (bundle.format !== BUNDLE_FORMAT)
      fail('bundle.format must be "' + BUNDLE_FORMAT + '".');
    if (bundle.version !== BUNDLE_VERSION)
      fail("bundle.version is not supported.");
    if (bundle.engine !== ENGINE)
      fail('bundle.engine must be "' + ENGINE + '".');
    if (bundle.parentHash !== null) {
      if (
        typeof bundle.parentHash !== "string" ||
        !HASH_RE.test(bundle.parentHash.toLowerCase())
      )
        fail("bundle.parentHash must be null or a SHA-256 hex digest.");
    }
    if (typeof bundle.hash !== "string" || !HASH_RE.test(bundle.hash.toLowerCase()))
      fail("bundle.hash must be a SHA-256 hex digest.");
    assertPlain(bundle.plan, "bundle.plan");
    assertPlain(bundle.profiles, "bundle.profiles");
    const expected = await sha256(
      stableStringify({
        format: bundle.format,
        version: bundle.version,
        engine: bundle.engine,
        parentHash: bundle.parentHash,
        plan: bundle.plan,
        profiles: bundle.profiles,
      }),
    );
    if (expected !== bundle.hash.toLowerCase())
      fail("bundle integrity check failed.");
    const plan = validate(bundle.plan);
    const profiles = validateProfiles(bundle.profiles);
    requireProfileSnapshot(plan, profiles, "unpack");
    return { plan, profiles, hash: expected };
  }

  async function openSaved(text, plan) {
    if (!text) return null;
    const saved = JSON.parse(text);
    // An edited v1 fleet can inherit a checked snapshot without claiming
    // that its new inputs are covered by the original integrity hash.
    const draft = saved?.format === "atlas.local-draft";
    const record = draft ? saved.source : saved;
    // RC2 stored only the unpacked fields. Verify the reconstructed header too.
    if (record && Object.keys(record).sort().join() === "hash,parentHash,plan,profiles") {
      Object.assign(record, { format: BUNDLE_FORMAT, version: BUNDLE_VERSION, engine: ENGINE });
    }
    const opened = await unpack(record);
    const expected = draft ? validate(saved.plan) : opened.plan;
    if (stableStringify(validate(plan)) !== stableStringify(expected)) return null;
    requireProfileSnapshot(expected, opened.profiles, "saved plan");
    return { record, ...opened, draft };
  }

  function draftFor(source, plan) {
    return source ? { format: "atlas.local-draft", source, plan } : undefined;
  }

  function compare(route, sites, profiles) {
    assertPlain(route, "route");
    assertArray(sites, "sites");
    const network = model();
    const cleanSites = sites.map((site, index) => cleanSite(site, index, network));
    const routeSource = {
      id: route.id === undefined ? "comparison-route" : route.id,
      name: route.name === undefined ? "Comparison route" : route.name,
      ...route,
    };
    const cleanRouteValue = cleanRoute(routeSource, 0, cleanSites, network);
    const safeSites = cleanSites.map((site) => ({ ...site, profile: "Human" }));
    const effective = effectiveProfiles(profiles);
    const output = [];
    for (const [name, profile] of Object.entries(effective)) {
      const option = {
        ...cleanRouteValue,
        profile: "Human",
        unit: profile.unit,
        support: profile.support,
        daily: profile.daily,
      };
      const trip = network.budget(option, safeSites);
      if (!trip) {
        const problem = network.routeError(option, safeSites);
        fail(
          'compare failed for profile "' +
            name +
            '": ' +
            (problem || "budget is unavailable"),
        );
      }
      output.push({ profile: name, ...trip });
    }
    return output;
  }

  function applyProfile(plan, name, profiles) {
    const profile = profiles[name];
    if (!profile) fail('fork: missing crew profile "' + name + '".');
    for (const site of plan.sites) {
      site.profile = name;
      site.unit = profile.unit;
      site.support = profile.support;
      site.daily = profile.daily;
    }
    for (const route of plan.routes) {
      route.profile = name;
      route.unit = profile.unit;
      route.support = profile.support;
      route.daily = profile.daily;
    }
    for (const ship of plan.ships) ship.profile = name;
  }

  async function fork(bundle, change, profiles) {
    const opened = await unpack(bundle);
    let nextPlan = opened.plan;
    const nextProfiles = validateProfiles(opened.profiles);
    let applied = false;

    if (profiles !== undefined && profiles !== null)
      Object.assign(nextProfiles, validateProfiles(profiles));

    if (change === undefined || change === null) {
      /* An unchanged fork still records the parent hash. */
    } else if (typeof change === "string") {
      applyProfile(nextPlan, change, nextProfiles);
      applied = true;
    } else if (typeof change === "function") {
      const result = change(nextPlan, nextProfiles);
      if (result !== undefined) {
        if (!isPlain(result)) fail("fork: change function must return a plan object.");
        nextPlan = result;
      }
      applied = true;
    } else if (isPlain(change)) {
      assertAllowed(change, CHANGE_KEYS, "fork.change");
      if (Object.hasOwn(change, "profiles"))
        Object.assign(nextProfiles, validateProfiles(change.profiles));
      if (Object.hasOwn(change, "profile")) {
        if (typeof change.profile !== "string")
          fail("fork.change.profile must be a profile name.");
        applyProfile(nextPlan, change.profile, nextProfiles);
        applied = true;
      }
      if (Object.hasOwn(change, "plan")) {
        if (typeof change.plan === "function") {
          const result = change.plan(nextPlan, nextProfiles);
          if (result !== undefined) {
            if (!isPlain(result))
              fail("fork: change.plan function must return a plan object.");
            nextPlan = result;
          }
        } else if (isPlain(change.plan)) nextPlan = change.plan;
        else fail("fork.change.plan must be a plan object or function.");
        applied = true;
      } else {
        const planKeys = ["version", "sites", "routes", "chain", "ships"];
        if (planKeys.some((key) => Object.hasOwn(change, key))) {
          nextPlan = { ...nextPlan };
          for (const key of planKeys)
            if (Object.hasOwn(change, key)) nextPlan[key] = change[key];
          applied = true;
        }
      }
    } else {
      fail("fork.change must be a profile name, function, or change object.");
    }

    if (!applied && change !== undefined && change !== null)
      fail("fork.change did not contain a plan or profile change.");
    return pack(nextPlan, nextProfiles, opened.hash);
  }

  const api = {
    ENGINE,
    BUNDLE_FORMAT,
    BUNDLE_VERSION,
    PLAN_VERSION,
    DEFAULT_PROFILES: deepFreeze(cloneJson(DEFAULT_PROFILES)),
    validate,
    migrate: validate,
    validateProfiles,
    resolveProfiles: effectiveProfiles,
    pack,
    unpack,
    openSaved,
    draftFor,
    compare,
    fork,
    setNetworkModel,
    stableStringify,
  };
  return api;
});
