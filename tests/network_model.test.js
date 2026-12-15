"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const {
  profiles,
  manifest,
  siteError,
  estimate,
  routeError,
  budget,
} = require("../web/network-model.js");

const site = (body, alt = 0) => ({
  id: body,
  body,
  alt,
  kind: alt ? "Station" : "Base",
  profile: "Robot",
  ...profiles.Robot,
  count: 2,
  dry: 5000,
  days: 50,
});
const earth = site("Earth", 400),
  moon = site("Moon"),
  sites = [earth, moon];
const flight = {
  mode: "Auto",
  from: "Earth",
  to: "Moon",
  profile: "Human",
  ...profiles.Human,
  count: 2,
  dry: 2000,
  isp: 450,
  cargo: 100,
  share: 25,
};
function near(value, expected, tolerance = 1e-9) {
  assert.ok(
    Math.abs(value - expected) <= tolerance,
    `${value} differs from ${expected}`,
  );
}
test("Earth parking orbit to synchronous altitude conserves energy and angular momentum", () => {
  const transfer = estimate(earth, site("Earth", 35793));
  const mu = 398600.44,
    r = 6771,
    s = 42164;
  const v1 = Math.sqrt(mu / r) + transfer.departure,
    v2 = Math.sqrt(mu / s) - transfer.arrival;
  near(r * v1, s * v2);
  near((v1 * v1) / 2 - mu / r, (v2 * v2) / 2 - mu / s);
  near(transfer.dv, 3.857, 0.001);
  near(transfer.days * 24, 5.29, 0.01);
});
test("primary, sibling moon and interplanetary estimates include reciprocal arrival burns", () => {
  for (const [a, b, primary, days, dv] of [
    [earth, moon, "Earth", 4.982, 5.6],
    [site("Io", 100), site("Europa", 150), "Jupiter", 1.305, 2.543],
    [earth, site("Mars", 250), "Sun", 258.871, 5.668],
  ]) {
    const t = estimate(a, b),
      rev = estimate(b, a);
    assert.equal(t.primary, primary);
    near(t.days, days, 0.001);
    near(t.dv, dv, 0.001);
    near(t.departure, rev.arrival);
    near(t.arrival, rev.departure);
    near(t.days, rev.days);
    near(t.dv, t.departure + t.arrival);
  }
  // At a resting lunar surface the arrival burn exceeds local escape speed.
  assert.ok(estimate(earth, moon).arrival > Math.sqrt((2 * 4902.8) / 1737.4));
});
test("mass ledger includes ship profile, duration, site delivery, cargo and propellant once", () => {
  assert.deepEqual(manifest(moon, 50), {
    equipment: 430,
    supplies: 10,
    total: 5440,
  });
  const trip = budget(flight, sites);
  near(trip.delivery, 1460);
  near(trip.equipment, 1080);
  near(trip.supplies, 8 * trip.days);
  near(trip.carried, 2000 + 1080 + 8 * trip.days + 1460);
  near(trip.wet - trip.fuel, trip.carried);
  near((Math.log(trip.wet / trip.carried) * 9.80665 * 450) / 1000, trip.dv);
  const noShare = budget({ ...flight, share: 0 }, sites);
  near(noShare.delivery, 100);
  near(trip.wet / noShare.wet, trip.carried / noShare.carried);
});
test("independent profiles, zero crew, and editable per-unit values", () => {
  const byProfile = (profile) =>
    budget({ ...flight, profile, ...profiles[profile] }, sites);
  const human = byProfile("Human"),
    robot = byProfile("Robot"),
    probe = byProfile("Probe");
  near(human.delivery, probe.delivery);
  assert.ok(human.wet > robot.wet && robot.wet > probe.wet);
  near(probe.supplies, 0);
  near(budget({ ...flight, daily: 5 }, sites).supplies, 10 * human.days);
  near(budget({ ...flight, count: 0 }, sites).total, 2000);
});
test("custom bodies, disjoint frames and matching orbital radii require manual estimates", () => {
  const manual = { ...flight, mode: "Manual", days: 5, dv: 0 };
  for (const target of [
    { ...site("Custom"), custom: "Kepler outpost" },
    site("Europa"),
    { ...earth, id: "peer" },
  ]) {
    const endpoints = [earth, target];
    const route = { ...manual, to: target.id };
    const trip = budget(route, endpoints);
    near(trip.fuel, 0);
    near(trip.total, 3120);
    assert.equal(budget({ ...route, mode: "Auto" }, endpoints), null);
  }
});
test("bad locations, nonphysical manifests and inherited object keys fail closed", () => {
  for (const override of [
    { alt: 0 },
    { alt: -1 },
    { alt: 2e6 },
    { alt: NaN },
    { body: "Moon", alt: 70000 },
    { body: "Custom", custom: " " },
    { body: "__proto__" },
    { body: "constructor" },
    { kind: "Base" },
    { kind: "Base", body: "Saturn", alt: 0 },
    { kind: "Depot" },
    { profile: "toString" },
    { count: 1.5 },
    { count: -1 },
    { dry: 0, count: 0 },
    { days: -1 },
    { dry: Infinity },
    { support: -1 },
    { unit: "5" },
  ]) {
    const bad = { ...earth, ...override };
    assert.ok(siteError(bad), JSON.stringify(override));
    assert.equal(budget(flight, [bad, moon]), null);
  }
});
test("invalid manual flight inputs, self loops and mass overflow return messages", () => {
  for (const override of [
    { to: "Earth" },
    { to: "unknown" },
    { mode: "AUTO" },
    { days: 0 },
    { dv: -1 },
    { isp: 0 },
    { isp: Infinity },
    { dv: 1e6 },
    { share: 101 },
    { share: -1 },
    { cargo: -2 },
    { profile: "Alien" },
    { count: 0.5 },
    { daily: NaN },
    { dry: -1 },
  ]) {
    const route = { ...flight, mode: "Manual", days: 4, dv: 6, ...override };
    assert.ok(routeError(route, sites), JSON.stringify(override));
    assert.equal(budget(route, sites), null);
  }
});

test("Shared plan revision rejects stale tabs and rolls back interrupted writes", () => {
  const { storageKey, commitPlan, readRevision } = require("../web/network-model.js");
  const legacy = ' { "version":1, "ships":[{"id":"a"}], "sites":[{"point":[1,2,3]}] }';
  const values = new Map([[storageKey, legacy]]);
  const store = {
    getItem: k => values.get(k) ?? null,
    setItem: (k,v) => values.set(k,v),
    removeItem: k => values.delete(k),
  };
  const edited = {...JSON.parse(legacy), chain:[]};
  const old = readRevision(store);
  assert.equal(commitPlan(store,edited,old),1);
  assert.equal(values.get(storageKey+".backup"),legacy);
  assert.throws(()=>commitPlan(store,{},old),/another tab/);
  store.setItem = (k,v) => {
    if(k.endsWith(".rev")) throw Error("interrupted");
    values.set(k,v);
  };
  assert.throws(()=>commitPlan(store,{},1),/interrupted/);
  assert.deepEqual(JSON.parse(values.get(storageKey)),edited);
  assert.equal(readRevision(store),1);
});

test("Shared save checks raw plan identity and rolls back both plan and scenario", () => {
  const { storageKey, bundleKey, commitPlan } = require("../web/network-model.js");
  const original = [[storageKey, "old"], [bundleKey, "parent"]];
  const data = new Map(original);
  const store = {
    getItem: key => data.get(key) ?? null,
    removeItem: key => data.delete(key),
    setItem(key, value) {
      if (key.endsWith(".rev")) throw Error("quota");
      data.set(key, value);
    },
  };
  assert.throws(() => commitPlan(store, {}, 0, "stale", {}), /changed/);
  assert.deepEqual([...data], original);
  assert.throws(() => commitPlan(store, {}, 0, "old", {}), /quota/);
  for (const [key, value] of original) assert.equal(data.get(key), value);
});
