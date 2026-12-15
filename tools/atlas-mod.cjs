#!/usr/bin/env node
"use strict";
/*
 * atlas-mod — local crew profile mod tool for ATLAS.
 * Commands: init PATH | validate PATH | test PATH | build PATH [OUTPUT]
 * JSON only. No eval, no network, no external libraries.
 */
const fs = require("node:fs");
const AtlasScenarios = require("../web/scenarios.js");

const CREW_MOD_FORMAT = "atlas.crew-mod";
const CREW_MOD_VERSION = 1;
const MAX_FILE_BYTES = 1024 * 1024;
const ENVELOPE_KEYS = new Set(["format", "version", "profiles"]);

class CliError extends Error {
  constructor(message, code) { super(message); this.name = "CliError"; this.code = code === undefined ? 1 : code; }
}
class UsageError extends CliError {
  constructor(message) { super(message, 2); this.name = "UsageError"; }
}

const USAGE = [
  "usage: node tools/atlas-mod.cjs <command> PATH [OUTPUT]",
  "",
  "commands:",
  "  init PATH            create a starter crew mod (never overwrites)",
  "  validate PATH        validate a local crew mod JSON file",
  "  test PATH            validate and run compare/pack/unpack self-checks",
  "  build PATH [OUTPUT]  write a deterministic atlas.scenario bundle",
  "",
  "A crew mod is a JSON profile catalog shaped like web/crew.json, or an",
  'envelope: {"format":"atlas.crew-mod","version":1,"profiles":{...}}.',
  "Maximum input size: 1 MiB. Output files are never overwritten.",
].join("\n");

function readModFile(file) {
  let stat;
  try { stat = fs.lstatSync(file); }
  catch (error) { throw new CliError("cannot read " + file + ": " + (error.code || error.message)); }
  if (stat.isSymbolicLink()) throw new CliError("refusing to read symbolic link: " + file);
  if (!stat.isFile()) throw new CliError("crew mod path is not a regular file: " + file);
  if (stat.size > MAX_FILE_BYTES) throw new CliError("crew mod file is too large (" + stat.size + " bytes; max " + MAX_FILE_BYTES + ")");
  const buffer = fs.readFileSync(file);
  if (buffer.length > MAX_FILE_BYTES) throw new CliError("crew mod file is too large (max " + MAX_FILE_BYTES + " bytes)");
  try { return new TextDecoder("utf-8", { fatal: true }).decode(buffer); }
  catch (_) { throw new CliError("crew mod file is not valid UTF-8"); }
}

function parseMod(file) {
  const text = readModFile(file);
  let raw;
  try { raw = JSON.parse(text); }
  catch (error) { throw new CliError("crew mod is not valid JSON: " + error.message); }
  if (raw === null || typeof raw !== "object" || Array.isArray(raw)) throw new CliError("crew mod must be a JSON object");
  let profiles = raw;
  if (Object.hasOwn(raw, "format") && typeof raw.format === "string") {
    for (const key of Object.keys(raw))
      if (!ENVELOPE_KEYS.has(key)) throw new CliError('crew mod envelope has unknown property "' + key + '"');
    if (raw.format !== CREW_MOD_FORMAT) throw new CliError('unsupported crew mod format "' + raw.format + '" (expected "' + CREW_MOD_FORMAT + '")');
    if (raw.version !== CREW_MOD_VERSION) throw new CliError("unsupported crew mod version " + JSON.stringify(raw.version) + " (expected " + CREW_MOD_VERSION + ")");
    if (!Object.hasOwn(raw, "profiles")) throw new CliError("crew mod envelope is missing profiles");
    profiles = raw.profiles;
  }
  let clean;
  try { clean = AtlasScenarios.validateProfiles(profiles); }
  catch (error) { throw new CliError(error.message); }
  if (Object.keys(clean).length === 0) throw new CliError("crew mod must define at least one profile");
  return clean;
}

/* Canonical fixture mirrors tests/scenarios.test.js. */
function examplePlan() {
  const site = (over) => ({
    id: "earth", name: "Kepler Station", kind: "Station", body: "Earth",
    custom: "", alt: 400, dry: 86000, days: 90, profile: "Human",
    count: 6, unit: 90, support: 450, daily: 4, ...(over || {}),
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

function exampleRoute(plan) {
  return {
    ...plan.routes[0], mode: "Manual", days: 5, dv: 0, isp: 450, cargo: 0,
    share: 0, dry: 2000, count: 2, profile: "Human", unit: 0, support: 0, daily: 0,
  };
}

function initMod(file) {
  const text = JSON.stringify({
    format: CREW_MOD_FORMAT,
    version: CREW_MOD_VERSION,
    profiles: { Author: { unit: 120, support: 20, daily: 1 } },
  }, null, 2) + "\n";
  let fd;
  try { fd = fs.openSync(file, "wx", 0o644); }
  catch (error) {
    if (error.code === "EEXIST") throw new CliError("refusing to overwrite existing file: " + file);
    throw new CliError("cannot create " + file + ": " + (error.code || error.message));
  }
  try { fs.writeFileSync(fd, text, "utf8"); } finally { fs.closeSync(fd); }
  process.stdout.write("created " + file + "\n");
}

function validateMod(file) {
  const profiles = parseMod(file);
  const names = Object.keys(profiles).sort();
  const effective = Object.keys(AtlasScenarios.resolveProfiles(profiles)).sort();
  process.stdout.write("OK " + file + ": " + names.length + " profile(s) " + names.join(", ") + "\n");
  for (const name of names) {
    const p = profiles[name];
    process.stdout.write(name + " unit=" + p.unit + " support=" + p.support + " daily=" + p.daily + "\n");
  }
  process.stdout.write("effective profiles: " + effective.join(", ") + "\n");
}

function writeBundle(file, text) {
  let stat = null;
  try { stat = fs.lstatSync(file); } catch (_) { stat = null; }
  if (stat) throw new CliError("refusing to overwrite existing file: " + file);
  let fd;
  try { fd = fs.openSync(file, "wx", 0o644); }
  catch (error) {
    if (error.code === "EEXIST") throw new CliError("refusing to overwrite existing file: " + file);
    throw new CliError("cannot create " + file + ": " + (error.code || error.message));
  }
  try { fs.writeFileSync(fd, text, "utf8"); } finally { fs.closeSync(fd); }
}

async function runSelfTest(file) {
  const profiles = parseMod(file);
  const plan = examplePlan();
  const results = AtlasScenarios.compare(exampleRoute(plan), plan.sites, profiles);
  const effective = AtlasScenarios.resolveProfiles(profiles);
  for (const result of results)
    if (!Number.isFinite(result.total) || result.total < 0)
      throw new CliError('compare produced an invalid total for "' + result.profile + '"');
  if (results.length !== Object.keys(effective).length)
    throw new CliError("compare did not evaluate every effective profile");
  const byName = new Map(results.map((result) => [result.profile, result]));
  if (!Object.hasOwn(profiles, "Human") && !Object.hasOwn(profiles, "Robot")) {
    const diff = byName.get("Human").total - byName.get("Robot").total;
    if (diff !== 689) throw new CliError("fixture check failed: expected Human-Robot = 689, got " + diff);
  }
  const bundle = await AtlasScenarios.pack(plan, profiles);
  const again = await AtlasScenarios.pack(plan, profiles);
  if (bundle.hash !== again.hash) throw new CliError("pack is not deterministic");
  const reopened = await AtlasScenarios.unpack(JSON.stringify(bundle));
  if (reopened.hash !== bundle.hash) throw new CliError("unpack hash mismatch");
  if (JSON.stringify(reopened.profiles) !== JSON.stringify(bundle.profiles))
    throw new CliError("unpack profile snapshot mismatch");
  process.stdout.write(JSON.stringify({
    command: "test", file, profiles: Object.keys(profiles),
    compare: results.map((r) => ({ profile: r.profile, total: r.total })),
    hash: bundle.hash,
  }) + "\n");
}

async function buildMod(file, output) {
  const profiles = parseMod(file);
  const bundle = await AtlasScenarios.pack(examplePlan(), profiles);
  const text = JSON.stringify(bundle, null, 2) + "\n";
  const reopened = await AtlasScenarios.unpack(text);
  if (reopened.hash !== bundle.hash) throw new CliError("bundle self-check failed");
  if (output) {
    writeBundle(output, text);
    process.stdout.write("built " + output + " sha256=" + bundle.hash + "\n");
  } else {
    process.stdout.write(text);
  }
}

async function main(argv) {
  if (!argv.length || argv[0] === "-h" || argv[0] === "--help") { process.stdout.write(USAGE + "\n"); return; }
  const [command, file, output, ...rest] = argv;
  if (rest.length) throw new UsageError("too many arguments");
  if (!file) throw new UsageError("missing PATH");
  if (command === "init") {
    if (output) throw new UsageError("init takes exactly one PATH");
    initMod(file);
  } else if (command === "validate") {
    if (output) throw new UsageError("validate takes exactly one PATH");
    validateMod(file);
  } else if (command === "test") {
    if (output) throw new UsageError("test takes exactly one PATH");
    await runSelfTest(file);
  } else if (command === "build") {
    await buildMod(file, output);
  } else {
    throw new UsageError('unknown command "' + command + '"');
  }
}

main(process.argv.slice(2)).catch((error) => {
  const message = error && error.message ? error.message : String(error);
  process.stderr.write("atlas-mod: " + message + "\n");
  if (error instanceof UsageError) process.stderr.write(USAGE + "\n");
  process.exitCode = error instanceof CliError ? error.code : 1;
});
