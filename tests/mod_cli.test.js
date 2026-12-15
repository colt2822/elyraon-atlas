"use strict";
const { test, after } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { spawnSync } = require("node:child_process");
const AtlasScenarios = require("../web/scenarios.js");
const crew = require("../web/crew.json");

const ROOT = path.resolve(__dirname, "..");
const CLI = path.join(ROOT, "tools", "atlas-mod.cjs");
const TMP = fs.mkdtempSync(path.join(os.tmpdir(), "atlas-mod-"));

after(() => fs.rmSync(TMP, { recursive: true, force: true }));

function run(args) {
  return spawnSync(process.execPath, [CLI, ...args], { cwd: ROOT, encoding: "utf8" });
}

function write(name, value) {
  const file = path.join(TMP, name);
  fs.writeFileSync(file, typeof value === "string" ? value : JSON.stringify(value, null, 2) + "\n");
  return file;
}

function samplePlan() {
  const site = (over = {}) => ({
    id: "earth", name: "Kepler Station", kind: "Station", body: "Earth",
    custom: "", alt: 400, dry: 86000, days: 90, profile: "Human",
    count: 6, unit: 90, support: 450, daily: 4, ...over,
  });
  return {
    version: 1,
    sites: [
      site(),
      site({ id: "moon", name: "Shackleton", kind: "Base", body: "Moon", alt: 0, dry: 12000, profile: "Robot", count: 2, unit: 180, support: 35, daily: 0.1 }),
      site({ id: "waypoint", name: "L1 depot", kind: "Station", body: "Custom", custom: "Waypoint", point: [1.2, -3.4, 0.5], alt: 1, dry: 1000, days: 30, profile: "Probe", count: 1, unit: 25, support: 5, daily: 0 }),
    ],
    routes: [{
      id: "out", name: "Lunar supply", from: "earth", to: "moon", mode: "Auto",
      days: 1, dv: 0, isp: 450, cargo: 1000, share: 0, dry: 4500,
      profile: "Robot", count: 2, unit: 180, support: 35, daily: 0.1,
    }],
    chain: ["out"],
    ships: [{ id: "ship-nyx", siteId: "earth", name: "Nyx", count: 2, dry: 500, profile: "Human", crew: 2 }],
  };
}

test("init creates a valid envelope and refuses to overwrite", () => {
  const file = path.join(TMP, "fresh-mod.json");
  const created = run(["init", file]);
  assert.equal(created.status, 0, created.stderr);
  assert.match(created.stdout, /created/);
  const mod = JSON.parse(fs.readFileSync(file, "utf8"));
  assert.equal(mod.format, "atlas.crew-mod");
  assert.equal(mod.version, 1);
  assert.deepEqual(Object.keys(mod.profiles), ["Author"]);

  const before = fs.readFileSync(file, "utf8");
  const second = run(["init", file]);
  assert.notEqual(second.status, 0);
  assert.match(second.stderr, /overwrite/);
  assert.equal(fs.readFileSync(file, "utf8"), before);

  const validated = run(["validate", file]);
  assert.equal(validated.status, 0, validated.stderr);
  assert.match(validated.stdout, /Author unit=120 support=20 daily=1/);
});

test("validate accepts web/crew.json and well-formed envelopes", () => {
  const builtin = run(["validate", path.join(ROOT, "web", "crew.json")]);
  assert.equal(builtin.status, 0, builtin.stderr);
  assert.match(builtin.stdout, /3 profile\(s\)/);
  assert.match(builtin.stdout, /effective profiles: Human, Probe, Robot/);

  const envelope = write("envelope.json", {
    format: "atlas.crew-mod", version: 1,
    profiles: { Martian: { unit: 75, support: 15, daily: 2 } },
  });
  const result = run(["validate", envelope]);
  assert.equal(result.status, 0, result.stderr);
  assert.match(result.stdout, /Martian unit=75 support=15 daily=2/);
});

test("validate rejects unsafe, malformed and out-of-range mods", () => {
  const cases = [
    ["unknown-field.json", { Author: { unit: 1, support: 2, daily: 3, extra: 1 } }],
    ["negative.json", { Author: { unit: -1, support: 0, daily: 0 } }],
    ["too-large-number.json", { Author: { unit: 1000000000001, support: 0, daily: 0 } }],
    ["string-number.json", { Author: { unit: "1", support: 2, daily: 3 } }],
    ["missing-field.json", { Author: { unit: 1, support: 2 } }],
    ["array.json", "[]"],
    ["empty.json", "{}"],
    ["bad-json.json", "not json"],
    ["proto.json", '{"__proto__":{"unit":1,"support":2,"daily":3}}'],
    ["constructor.json", '{"constructor":{"unit":1,"support":2,"daily":3}}'],
    ["version.json", { format: "atlas.crew-mod", version: 2, profiles: { Author: { unit: 1, support: 2, daily: 3 } } }],
    ["format.json", { format: "other-mod", version: 1, profiles: { Author: { unit: 1, support: 2, daily: 3 } } }],
    ["envelope-extra.json", { format: "atlas.crew-mod", version: 1, profiles: { Author: { unit: 1, support: 2, daily: 3 } }, extra: true }],
    ["no-profiles.json", { format: "atlas.crew-mod", version: 1 }],
    ["oversized.json", JSON.stringify({ Author: { unit: 1, support: 2, daily: 3 }, pad: "x".repeat(1024 * 1024) })],
  ];
  for (const [name, value] of cases) {
    const file = write(name, value);
    const result = run(["validate", file]);
    assert.notEqual(result.status, 0, name + " should be rejected");
    assert.ok(result.stderr.trim().length > 0, name + " needs an error message");
  }
  const missing = run(["validate", path.join(TMP, "does-not-exist.json")]);
  assert.notEqual(missing.status, 0);
  assert.match(missing.stderr, /cannot read/);
});

test("validate refuses symlinked mods", () => {
  const target = write("regular.json", { Author: { unit: 1, support: 2, daily: 3 } });
  const link = path.join(TMP, "linked.json");
  fs.symlinkSync(target, link);
  const result = run(["validate", link]);
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /symbolic link/);
});
test("SDK round trip", async () => {
  const modDir = path.join(TMP, "sdk-round-trip.json");
  const outFile = path.join(TMP, "sdk-round-trip.out.json");

  fs.rmSync(modDir, { recursive: true, force: true });
  fs.rmSync(outFile, { force: true });

  try {
    let r = run(["init", modDir]);
    assert.equal(r.status, 0, r.stderr || r.stdout);
    assert.ok(fs.existsSync(modDir), "init creates mod file");

    r = run(["test", modDir]);
    assert.equal(r.status, 0, r.stderr || r.stdout);

    r = run(["build", modDir, outFile]);
    assert.equal(r.status, 0, r.stderr || r.stdout);
    assert.ok(fs.existsSync(outFile), "build writes output file");

    const fileText = fs.readFileSync(outFile, "utf8");
    assert.ok(fileText.length > 0, "build output is not empty");

    const scenario = await AtlasScenarios.unpack(fileText);
    assert.ok(scenario.hash, "unpacked scenario has hash");
    assert.equal(scenario.profiles.Author.unit, 120);

    r = run(["build", modDir, outFile]);
    assert.notEqual(r.status, 0, "build refuses to overwrite existing output");
    assert.match(`${r.stderr || ""}${r.stdout || ""}`, /exist|overwrite|already/i);

    r = run(["build", modDir]);
    assert.equal(r.status, 0, r.stderr || r.stdout);
    assert.equal(r.stdout, fileText, "stdout build matches file bytes");

    const py = spawnSync(
      "python3",
      ["-m", "atlas.mods", "validate", modDir],
      { cwd: ROOT, encoding: "utf8" }
    );
    assert.equal(py.status, 0, py.stderr || py.stdout);
  } finally {
    fs.rmSync(modDir, { recursive: true, force: true });
    fs.rmSync(outFile, { force: true });
  }
});
