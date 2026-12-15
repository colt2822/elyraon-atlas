"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const AtlasScenarios = require("../web/scenarios.js");
const NetworkModel = require("../web/network-model.js");
const crew = require("../web/crew.json");

const clone = (value) => JSON.parse(JSON.stringify(value));

function site(over = {}) {
  return {
    id: "earth",
    name: "Kepler Station",
    kind: "Station",
    body: "Earth",
    custom: "",
    alt: 400,
    dry: 86000,
    days: 90,
    profile: "Human",
    count: 6,
    unit: 90,
    support: 450,
    daily: 4,
    ...over,
  };
}

function samplePlan() {
  return {
    version: 1,
    sites: [
      site(),
      site({
        id: "moon",
        name: "Shackleton",
        kind: "Base",
        body: "Moon",
        alt: 0,
        dry: 12000,
        profile: "Robot",
        count: 2,
        unit: 180,
        support: 35,
        daily: 0.1,
      }),
      site({
        id: "waypoint",
        name: "L1 depot",
        kind: "Station",
        body: "Custom",
        custom: "Waypoint",
        point: [1.2, -3.4, 0.5],
        alt: 1,
        dry: 1000,
        days: 30,
        profile: "Probe",
        count: 1,
        unit: 25,
        support: 5,
        daily: 0,
      }),
    ],
    routes: [
      {
        id: "out",
        name: "Lunar supply",
        from: "earth",
        to: "moon",
        mode: "Auto",
        days: 1,
        dv: 0,
        isp: 450,
        cargo: 1000,
        share: 0,
        dry: 4500,
        profile: "Robot",
        count: 2,
        unit: 180,
        support: 35,
        daily: 0.1,
      },
    ],
    chain: ["out"],
    ships: [
      {
        id: "ship-nyx",
        siteId: "earth",
        name: "Nyx",
        count: 2,
        dry: 500,
        profile: "Human",
        crew: 2,
      },
    ],
  };
}

test("validate migrates legacy v1 plans without mutating the source", () => {
  const legacy = samplePlan();
  const before = JSON.stringify(legacy);
  const plan = AtlasScenarios.validate(legacy);

  assert.equal(plan.version, 2);
  assert.deepEqual(plan.sites[2].point, [1.2, -3.4, 0.5]);
  assert.deepEqual(plan.chain, ["out"]);
  assert.deepEqual(plan.ships, legacy.ships);
  assert.equal(JSON.stringify(legacy), before);
  assert.notEqual(plan.sites, legacy.sites);
  plan.sites[0].name = "Changed";
  assert.equal(legacy.sites[0].name, "Kepler Station");

  const withAuthor = clone(legacy);
  withAuthor.routes[0].profile = "Author";
  assert.equal(AtlasScenarios.validate(withAuthor).routes[0].profile, "Author");
});

test("validate rejects malformed legacy references, points, ranges and props", () => {
  const bad = [
    null,
    [],
    { ...samplePlan(), version: 99 },
    { ...samplePlan(), extra: true },
    { ...samplePlan(), chain: undefined },
    (() => {
      const p = samplePlan();
      p.routes[0].id = "earth";
      return p;
    })(),
    (() => {
      const p = samplePlan();
      p.sites[2].point = [1, 2];
      return p;
    })(),
    (() => {
      const p = samplePlan();
      p.sites[2].point = [0, 0, Infinity];
      return p;
    })(),
    (() => {
      const p = samplePlan();
      p.chain = ["missing"];
      return p;
    })(),
    (() => {
      const p = samplePlan();
      p.chain = ["out", "out"];
      return p;
    })(),
    (() => {
      const p = samplePlan();
      p.ships[0].siteId = "missing";
      return p;
    })(),
    (() => {
      const p = samplePlan();
      p.sites[0].value = 1;
      return p;
    })(),
    (() => {
      const p = samplePlan();
      p.sites[0].dry = -1;
      return p;
    })(),
    (() => {
      const p = samplePlan();
      p.sites[0].count = 1.5;
      return p;
    })(),
    (() => {
      const p = samplePlan();
      p.routes[0].to = "earth";
      return p;
    })(),
    (() => {
      const p = samplePlan();
      p.routes[0].profile = "__proto__";
      return p;
    })(),
  ];
  for (const plan of bad)
    assert.throws(() => AtlasScenarios.validate(plan), undefined, JSON.stringify(plan));
});

test("validateProfiles clones clean profiles and rejects bad units", () => {
  const input = { Author: { unit: 120, support: 20, daily: 1 } };
  const before = JSON.stringify(input);
  const clean = AtlasScenarios.validateProfiles(input);
  assert.deepEqual(clean, input);
  assert.notEqual(clean.Author, input.Author);
  clean.Author.unit = 999;
  assert.equal(input.Author.unit, 120);
  assert.equal(JSON.stringify(input), before);

  for (const bad of [
    null,
    [],
    { Author: { unit: -1, support: 0, daily: 0 } },
    { Author: { unit: 1, support: "2", daily: 0 } },
    { Author: { unit: 1, support: 2, daily: 0, extra: 1 } },
    { "__proto__": { unit: 1, support: 2, daily: 3 } },
    { constructor: { unit: 1, support: 2, daily: 3 } },
    { Author: { unit: 1, support: 2 } },
  ])
    assert.throws(() => AtlasScenarios.validateProfiles(bad), undefined, JSON.stringify(bad));

  assert.deepEqual(crew, NetworkModel.profiles);
  assert.deepEqual(AtlasScenarios.DEFAULT_PROFILES, crew);
  assert.ok(Object.isFrozen(AtlasScenarios.DEFAULT_PROFILES.Human));
});

test("pack and unpack are deterministic, hash verified and profile-frozen", async () => {
  const plan = samplePlan();
  const author = { unit: 120, support: 20, daily: 1 };
  const bundle = await AtlasScenarios.pack(plan, { Author: author });

  assert.equal(bundle.format, "atlas.scenario");
  assert.equal(bundle.version, 1);
  assert.equal(bundle.engine, AtlasScenarios.ENGINE);
  assert.equal(bundle.parentHash, null);
  assert.match(bundle.hash, /^[0-9a-f]{64}$/);
  assert.ok(Object.isFrozen(bundle.profiles));
  assert.ok(Object.isFrozen(bundle.profiles.Human));
  assert.deepEqual(bundle.profiles.Author, author);
  assert.deepEqual(bundle.profiles.Human, crew.Human);

  const again = await AtlasScenarios.pack(plan, { Author: author });
  assert.equal(again.hash, bundle.hash);

  const reopened = await AtlasScenarios.unpack(JSON.stringify(bundle));
  assert.equal(reopened.hash, bundle.hash);
  assert.deepEqual(reopened.plan, bundle.plan);
  assert.deepEqual(reopened.profiles, bundle.profiles);

  const changed = clone(plan);
  changed.routes[0].cargo += 1;
  const changedBundle = await AtlasScenarios.pack(changed, { Author: author });
  assert.notEqual(changedBundle.hash, bundle.hash);

  const child = await AtlasScenarios.pack(plan, { Author: author }, bundle.hash);
  assert.equal(child.parentHash, bundle.hash);
  assert.notEqual(child.hash, bundle.hash);

  const unsupported = clone(plan);
  unsupported.routes[0].profile = "Author";
  await assert.rejects(
    () => AtlasScenarios.pack(unsupported, {}),
    /missing crew profile/,
  );
});

test("unpack rejects corruption, bad versions and bad hashes", async () => {
  const bundle = await AtlasScenarios.pack(samplePlan(), {});
  const rejected = [
    { ...bundle, hash: "0".repeat(64) },
    { ...bundle, engine: "other-engine/1" },
    { ...bundle, version: 2 },
    { ...bundle, format: "something-else" },
    { ...bundle, extra: true },
    (() => {
      const bad = clone(bundle);
      bad.plan.chain = ["out", "out"];
      return bad;
    })(),
    (() => {
      const bad = clone(bundle);
      bad.profiles.Human.unit = 91;
      return bad;
    })(),
  ];
  for (const value of rejected)
    await assert.rejects(() => AtlasScenarios.unpack(value), undefined, JSON.stringify(value));
  await assert.rejects(() => AtlasScenarios.unpack("not json"), /valid JSON/);
});

test("compare uses builtins plus an author override and reproduces 689 kg", () => {
  const plan = AtlasScenarios.validate(samplePlan());
  const route = {
    ...plan.routes[0],
    mode: "Manual",
    days: 5,
    dv: 0,
    isp: 450,
    cargo: 0,
    share: 0,
    dry: 2000,
    count: 2,
    profile: "Human",
    unit: 0,
    support: 0,
    daily: 0,
  };
  const results = AtlasScenarios.compare(route, plan.sites, {
    Author: { unit: 120, support: 20, daily: 1 },
  });
  assert.deepEqual(
    results.map((result) => result.profile),
    ["Human", "Robot", "Probe", "Author"],
  );
  const human = results.find((result) => result.profile === "Human");
  const robot = results.find((result) => result.profile === "Robot");
  const probe = results.find((result) => result.profile === "Probe");
  const author = results.find((result) => result.profile === "Author");
  assert.equal(human.equipment, 1080);
  assert.equal(human.supplies, 40);
  assert.equal(robot.equipment, 430);
  assert.equal(robot.supplies, 1);
  assert.equal(probe.equipment, 60);
  assert.equal(probe.supplies, 0);
  assert.equal(author.equipment, 280);
  assert.equal(author.supplies, 10);
  // The model total includes the shared dry mass on every profile.
  assert.equal(human.total, 2000 + 1080 + 40);
  assert.equal(robot.total, 2000 + 430 + 1);
  assert.equal(probe.total, 2000 + 60);
  assert.equal(author.total, 2000 + 280 + 10);
  // Crew contribution is the total minus the dry mass.
  assert.equal(human.total - route.dry, human.equipment + human.supplies);
  assert.equal(robot.total - route.dry, robot.equipment + robot.supplies);
  assert.equal(probe.total - route.dry, probe.equipment + probe.supplies);
  assert.equal(author.total - route.dry, author.equipment + author.supplies);
  assert.equal(human.total - robot.total, 689);
  assert.equal(
    human.total - route.dry - (robot.total - route.dry),
    689,
  );
  assert.equal(human.fuel, 0);
  assert.equal(NetworkModel.profiles.Human.unit, 90);

  const overridden = AtlasScenarios.compare(route, plan.sites, {
    Human: { unit: 100, support: 450, daily: 4 },
  });
  assert.equal(
    overridden.find((result) => result.profile === "Human").total,
    2000 + 2 * (100 + 450) + 2 * 4 * 5,
  );
  assert.equal(NetworkModel.profiles.Human.unit, 90);
});

test("offline JSON fork records parent hash and leaves the original intact", async () => {
  const parent = await AtlasScenarios.pack(samplePlan(), {
    Author: { unit: 120, support: 20, daily: 1 },
  });
  const serialized = JSON.stringify(parent);
  const reopened = await AtlasScenarios.unpack(serialized);
  assert.equal(reopened.hash, parent.hash);

  const child = await AtlasScenarios.fork(serialized, "Robot");
  assert.equal(child.parentHash, parent.hash);
  assert.notEqual(child.hash, parent.hash);
  assert.equal(child.plan.sites[0].profile, "Robot");
  assert.equal(child.plan.sites[0].unit, 180);
  assert.equal(child.plan.routes[0].profile, "Robot");

  const childOpened = await AtlasScenarios.unpack(child);
  assert.equal(childOpened.hash, child.hash);
  assert.equal(childOpened.plan.routes[0].profile, "Robot");

  const authored = await AtlasScenarios.fork(serialized, {
    profiles: { Martian: { unit: 75, support: 15, daily: 2 } },
    profile: "Martian",
  });
  assert.equal(authored.parentHash, parent.hash);
  assert.deepEqual(authored.profiles.Martian, {
    unit: 75,
    support: 15,
    daily: 2,
  });
  assert.equal(authored.plan.sites[1].profile, "Martian");
  assert.equal(authored.plan.sites[1].unit, 75);

  const originalAgain = await AtlasScenarios.unpack(serialized);
  assert.equal(originalAgain.plan.sites[1].profile, "Robot");
  assert.equal(originalAgain.profiles.Martian, undefined);
});

test("Saved scenarios replay exact overrides only against a matching fleet", async () => {
  const plan = samplePlan();
  const profiles = { Robot: { ...crew.Robot, unit: 300 } };
  const parent = await AtlasScenarios.pack(plan, profiles);
  const child = await AtlasScenarios.fork(parent, "Human");
  for (const record of [parent, child]) {
    const fleet = { ...record.plan, version: 1 };
    const text = JSON.stringify(record);
    const opened = await AtlasScenarios.openSaved(text, fleet);
    assert.equal(opened.hash, record.hash);
    const wet = overrides => AtlasScenarios.compare(fleet.routes[0], fleet.sites, overrides)
      .find(row => row.profile === "Robot").wet;
    assert.equal(wet(opened.profiles), wet(profiles));
    assert.notEqual(wet(opened.profiles), wet(crew));
    fleet.routes[0].cargo++;
    assert.equal(await AtlasScenarios.openSaved(text, fleet), null);
  }
  const corrupt = clone(child);
  corrupt.profiles.Robot.unit++;
  await assert.rejects(AtlasScenarios.openSaved(JSON.stringify(corrupt), child.plan), /integrity/);
});
