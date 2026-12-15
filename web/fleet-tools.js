"use strict";
/*
 * ATLAS Solar workbench.
 *
 * A native, no-framework bridge between the saved fleet plan, the reusable
 * AtlasScenarios library and the Solar UI. It deliberately renders with
 * textContent/createElement only, stores through window.atlasFleet, and keeps
 * the legacy v1 fleet plan shape.
 */
(() => {
  const NM = window.NetworkModel || (typeof NetworkModel !== "undefined" ? NetworkModel : null);
  const Scenarios = window.AtlasScenarios;
  const fleet = window.atlasFleet;
  const doc = document;
  const $ = (id) => doc.getElementById(id);
  const EXAMPLES = {
    earth: "example-earth-400",
    moon: "example-moon-surface",
    route: "example-earth-moon",
    ship: "example-ares",
  };
  const TRANSIT_MS = 7000;
  const state = {
    plan: { version: 1, sites: [], routes: [], chain: [], ships: [] },
    revision: 0,
    crewProfiles: {},
    customProfiles: {},
    routes: [],
    compare: [],
    routeId: "",
    transitProfile: "",
    transit: null,
    fraction: 0,
    playing: false,
    animation: 0,
    animationStart: 0,
    animationFrom: 0,
    busy: false,
    bundle: null,
    source: null,
    bundleProfiles: {},
    crewSource: "Reading /crew.json…",
  };

  function el(tag, attrs, ...children) {
    const node = doc.createElement(tag);
    if (attrs) {
      for (const [key, value] of Object.entries(attrs)) {
        if (value === undefined || value === null) continue;
        if (key === "text") node.textContent = String(value);
        else if (key === "className") node.className = String(value);
        else if (key === "value") node.value = String(value);
        else if (key === "disabled") node.disabled = !!value;
        else if (key.startsWith("data-")) node.setAttribute(key, String(value));
        else node.setAttribute(key, String(value));
      }
    }
    for (const child of children) {
      if (child === undefined || child === null || child === false) continue;
      node.append(child.nodeType ? child : doc.createTextNode(String(child)));
    }
    return node;
  }

  function setText(id, text) {
    const node = $(id);
    if (node) node.textContent = text == null ? "" : String(text);
  }

  function asV1(input) {
    return {
      version: 1,
      sites: Array.isArray(input?.sites) ? input.sites : [],
      routes: Array.isArray(input?.routes) ? input.routes : [],
      chain: Array.isArray(input?.chain) ? input.chain : [],
      ships: Array.isArray(input?.ships) ? input.ships : [],
    };
  }

  function profileOverrides() {
    return { ...(state.source ? state.bundleProfiles : state.crewProfiles), ...state.customProfiles };
  }

  function resolvedProfiles() {
    try {
      return Scenarios.resolveProfiles(profileOverrides());
    } catch (_) {
      return {};
    }
  }

  function profileNames() {
    return Object.keys(resolvedProfiles());
  }

  function finite(value) {
    const n = Number(value);
    return Number.isFinite(n) ? n : null;
  }

  function mass(value) {
    const n = finite(value);
    return n === null ? "—" : n.toLocaleString(undefined, { maximumFractionDigits: 1 }) + " kg";
  }

  function decimal(value, digits) {
    const n = finite(value);
    return n === null ? "—" : n.toFixed(digits == null ? 2 : digits);
  }

  function siteName(id) {
    const site = state.plan.sites.find((item) => item && item.id === id);
    return site ? (site.name || site.id) : id;
  }

  function routeName(route) {
    return route?.name || route?.id || "Unnamed route";
  }

  function selectedRoute() {
    return state.plan.routes.find((route) => route && route.id === state.routeId) || null;
  }

  function cryptoReady() {
    return !!(
      window.crypto &&
      window.crypto.subtle &&
      typeof window.crypto.subtle.digest === "function" &&
      typeof TextEncoder === "function"
    );
  }

  function status(text) {
    setText("workbenchStatus", text);
  }

  function bundleStatus(text) {
    setText("bundleStatus", text);
  }

  function disableBundle(reason) {
    for (const id of ["exportBundle", "forkBundle", "bundleFile"]) {
      const node = $(id);
      if (node) node.disabled = true;
    }
    setText("cryptoNote", reason);
  }

  function readFileText(file) {
    if (file && typeof file.text === "function") return file.text();
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || ""));
      reader.onerror = () => reject(reader.error || new Error("File could not be read."));
      reader.readAsText(file);
    });
  }

  function downloadText(text, filename) {
    const blob = new Blob([text], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const anchor = doc.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    anchor.rel = "noopener";
    doc.body.append(anchor);
    anchor.click();
    anchor.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  const BUNDLE_STORE = NM?.bundleKey;
  const HISTORY = "atlas.scenario.history.";

  function archive(record) {
    const key = HISTORY + record.hash.toLowerCase();
    localStorage.setItem(key, JSON.stringify(record));
  }

  function renderHistory() {
    const list = $("scenarioHistory");
    if (!list) return;
    list.replaceChildren();
    try {
      for (const key of Object.keys(localStorage).sort()) {
        if (!key.startsWith(HISTORY)) continue;
        const hash = key.slice(HISTORY.length);
        if (!/^[a-f0-9]{64}$/.test(hash)) continue;
        const parent = hash === state.bundle?.parentHash;
        const current = hash === state.bundle?.hash;
        const label = parent ? "Parent" : current ? "Current" : "Saved";
        list.append(el("option", { value: hash, text: label + " · " + hash.slice(0, 12) }));
        if (parent) list.value = hash;
      }
    } catch { /* Storage may be disabled. */ }
    $("reopenScenario").disabled = !list.length || !cryptoReady();
  }

  function reopenScenario() {
    const hash = $("scenarioHistory").value;
    if (!hash || !confirm("Replace the active fleet with this saved scenario?")) return;
    try {
      const record = JSON.parse(localStorage.getItem(HISTORY + hash));
      if (record?.hash?.toLowerCase() !== hash) throw new Error("Missing or mismatched scenario.");
      importBundle(new Blob([JSON.stringify(record)]));
    } catch (error) {
      bundleStatus("Cannot reopen scenario: " + error.message);
    }
  }

  let bundleGeneration = 0;
  let restoring;

  function showBundle(record, profiles, draft = false) {
    bundleGeneration++;
    state.source = record;
    state.bundle = draft ? null : record;
    state.bundleProfiles = profiles;
    NM.setProfiles(profiles);
    renderHistory();
    setText("bundleHash", draft ? `Edited plan · source ${record.hash}` : record ? `Hash ${record.hash} · parent ${record.parentHash || "none"}` : "");
    renderProfiles();
  }

  function matchesFleet(plan) {
    try {
      return Scenarios.stableStringify(Scenarios.validate(state.plan)) ===
        Scenarios.stableStringify(Scenarios.validate(plan));
    } catch (_) {
      return false;
    }
  }

  function inheritedParentHash() {
    return state.bundle ? state.bundle.parentHash : state.source?.hash ?? null;
  }

  async function restoreBundle() {
    if (!cryptoReady()) return;
    const generation = ++bundleGeneration;
    const revision = state.revision;
    try {
      const text = localStorage.getItem(BUNDLE_STORE);
      if (!text) return;
      const opened = await Scenarios.openSaved(text, state.plan);
      if (!opened || revision !== state.revision || generation !== bundleGeneration || localStorage.getItem(BUNDLE_STORE) !== text ||
          (!opened.draft && !matchesFleet(opened.plan))) return;
      showBundle(opened.record, opened.profiles, opened.draft);
      refreshCompare();
    } catch (_) {
      // A bad cache cannot authorize a plan or delete another tab's newer data.
    }
  }

  function savePlanChecked(next, expected = state.revision, bundle) {
    if (typeof fleet.saveChecked === "function") return fleet.saveChecked(next, expected, bundle);
    return fleet.save(next);
  }

  function syncPlan() {
    if (!fleet || typeof fleet.getPlan !== "function") return;
    state.plan = asV1(fleet.getPlan());
    state.revision = typeof fleet.getRevision === "function" ? fleet.getRevision() : state.revision;
    if (state.bundle && !matchesFleet(state.bundle.plan)) showBundle(state.bundle, state.bundleProfiles, true);
    renderRoutes();
    renderRouteDetail();
    refreshCompare();
  }

  function renderRoutes() {
    const select = $("workbenchRoute");
    if (!select) return;
    const routes = state.plan.routes.filter((route) => route && route.id);
    if (!routes.some((route) => route.id === state.routeId)) state.routeId = routes[0]?.id || "";
    select.replaceChildren();
    if (!routes.length) {
      select.append(el("option", { value: "", text: "No saved routes" }));
      select.disabled = true;
      return;
    }
    select.disabled = false;
    for (const route of routes) {
      select.append(el("option", {
        value: route.id,
        text: `${routeName(route)} · ${siteName(route.from)} → ${siteName(route.to)}`,
      }));
    }
    select.value = state.routeId;
  }

  function renderRouteDetail() {
    const note = $("workbenchRouteDetail");
    const route = selectedRoute();
    if (!route) {
      if (note) note.textContent = "Load the Earth–Moon example or save a route in Fleet first.";
      return;
    }
    if (note) {
      note.textContent = [
        `${siteName(route.from)} → ${siteName(route.to)}`,
        `${route.mode || "Auto"} transfer`,
        `ISP ${decimal(route.isp, 0)} s`,
        `cargo ${mass(route.cargo)}`,
        `route profile ${route.profile || "Human"}`,
      ].join(" · ");
    }
  }

  function renderProfiles() {
    setText("crewSource", state.source
      ? "Saved scenario profiles loaded. Custom files override matching names."
      : state.crewSource);
    const list = $("profileList");
    if (list) {
      list.replaceChildren();
      const names = profileNames();
      if (!names.length) list.append(el("p", { text: "No valid profiles available." }));
      for (const name of names) {
        const profile = resolvedProfiles()[name];
        list.append(el("div", { className: "workbench-profile", "data-profile": name },
          el("strong", { text: name }),
          el("span", { text: `${profile.unit} unit · ${profile.support} support · ${profile.daily} kg/d` })
        ));
      }
    }
    renderForkOptions();
  }

  function renderForkOptions() {
    const select = $("forkProfile");
    if (!select) return;
    const previous = select.value;
    const names = profileNames();
    select.replaceChildren();
    for (const name of names) select.append(el("option", { value: name, text: name }));
    if (names.includes(previous)) select.value = previous;
    else if (names.includes("Human")) select.value = "Human";
    else if (names.length) select.value = names[0];
  }

  function clearCompare(message) {
    state.compare = [];
    state.transit = null;
    const box = $("workbenchCompare");
    if (box) box.replaceChildren();
    setText("massSummary", "");
    setText("compareNote", message);
    resetAiPreview(message);
    renderTransitProfiles();
    updateTransit();
  }

  function refreshCompare() {
    const route = selectedRoute();
    if (!route) {
      clearCompare("Select a saved route to compare crew profiles.");
      return;
    }
    let results;
    try {
      results = Scenarios.compare(route, state.plan.sites, profileOverrides());
    } catch (error) {
      clearCompare("Comparison unavailable: " + error.message);
      return;
    }
    if (!Array.isArray(results) || !results.length) {
      clearCompare("Comparison returned no crew profiles.");
      return;
    }
    state.compare = results;
    const human = results.find(row => row.profile === "Human");
    const robot = results.find(row => row.profile === "Robot");
    const delta = human.wet - robot.wet;
    const units = route.count.toLocaleString();
    setText("massSummary", delta === 0
      ? "Human and Robot profiles have the same departure mass."
      : `${units} × Robot ${delta > 0 ? "saves" : "adds"} ${mass(Math.abs(delta))} at departure compared with ${units} × Human.`);
    setText("compareNote", "Departure mass includes carried mass and propellant. Cargo at arrival is an estimate. The timeline does not change inventory.");
    renderCompareTable(results, route);
    renderTransitProfiles();
    updateTransit();
    renderAiPreview();
  }

  function renderCompareTable(results, route) {
    const box = $("workbenchCompare");
    if (!box) return;
    const table = el("table", { className: "workbench-table", id: "compareTable" });
    const head = el("thead");
    const headRow = el("tr");
    for (const label of ["Profile", "Δv km/s", "Days", "Equipment", "Supplies", "Delivery", "Carried", "Propellant", "Departure"])
      headRow.append(el("th", { text: label, scope: "col" }));
    head.append(headRow);
    const body = el("tbody");
    for (const result of results) {
      const current = result.profile === route.profile;
      const row = el("tr", {
        className: current ? "is-current" : "",
        "data-profile": result.profile,
        title: current ? "Profile used by the saved route" : undefined,
      });
      row.append(
        el("th", { text: result.profile + (current ? " · saved" : ""), scope: "row" }),
        el("td", { text: decimal(result.dv, 3) }),
        el("td", { text: decimal(result.days, 2) }),
        el("td", { text: mass(result.equipment) }),
        el("td", { text: mass(result.supplies) }),
        el("td", { text: mass(result.delivery) }),
        el("td", { text: mass(result.carried) }),
        el("td", { text: mass(result.fuel) }),
        el("td", { text: mass(result.wet) })
      );
      body.append(row);
    }
    table.append(head, body);
    box.replaceChildren(table);
  }

  function promptNumber(value, digits) {
    const n = finite(value);
    if (n === null) return "unknown";
    return n.toFixed(digits == null ? 2 : digits);
  }

  function promptMissionRows(route) {
    const fields = [
      ...(route.mode === "Manual"
        ? [
            ["Transfer-time input", route.days, "d", 2],
            ["Delta-v input", route.dv, "km/s", 3],
          ]
        : []),
      ["Specific impulse", route.isp, "s", 0],
      ["Cargo mass", route.cargo, "kg", 1],
      ["Destination share input", route.share, "%", 1],
      ["Dry mass", route.dry, "kg", 1],
      ["Crew count", route.count, "units", 0],
    ];
    const rows = fields
      .filter(([, value]) => finite(value) !== null)
      .map(([label, value, unit, digits]) => `- ${label}: ${promptNumber(value, digits)} ${unit}`);
    return rows.length ? rows : ["- No numeric route inputs are available."];
  }

  function promptResultTable(route, results) {
    const lines = [
      "| Profile role | Delta-v (km/s) | Transfer (d) | Equipment (kg) | Supplies (kg) | Delivery at arrival (kg) | Carried at departure (kg) | Propellant (kg) | Departure wet (kg) |",
      "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ];
    let alternate = 0;
    for (const result of results) {
      const role = ["Human", "Robot", "Probe"].includes(result.profile)
        ? result.profile
        : `Alternate profile ${++alternate}`;
      lines.push([
        "|", role,
        "|", promptNumber(result.dv, 3),
        "|", promptNumber(result.days, 2),
        "|", promptNumber(result.equipment, 1),
        "|", promptNumber(result.supplies, 1),
        "|", promptNumber(result.delivery, 1),
        "|", promptNumber(result.carried, 1),
        "|", promptNumber(result.fuel, 1),
        "|", promptNumber(result.wet, 1), "|",
      ].join(" "));
    }
    return lines.join("\n");
  }

  function aiTargetLabel() {
    const select = $("aiTarget");
    return select && select.value ? select.value : "Other chat";
  }

  function resetAiPreview(message) {
    const preview = $("aiPrompt");
    if (preview) preview.value = "";
    const button = $("aiCopy");
    if (button) button.disabled = true;
    setText("aiStatus", message || "Select a saved route to prepare a prompt.");
  }

  function renderAiPreview() {
    const preview = $("aiPrompt");
    if (!preview) return;
    const route = selectedRoute();
    if (!route) {
      resetAiPreview("Select a saved route to prepare a design-review prompt.");
      return;
    }
    let results;
    try {
      results = Scenarios.compare(route, state.plan.sites, profileOverrides());
    } catch (error) {
      resetAiPreview("Prompt unavailable: " + error.message);
      return;
    }
    if (!Array.isArray(results) || !results.length) {
      resetAiPreview("Prompt unavailable: the selected route has no profile comparison.");
      return;
    }
    const lines = [
      "ATLAS solar logistics — design tradeoff review",
      "",
      "Review the single mission concept represented by the numbers below. Treat profile labels as anonymous roles. Use only these values, units, and assumptions; do not add or infer names, locations, coordinates, IDs, custom text, provider details, or data from other routes.",
      "",
      "Current-route numeric inputs",
      ...promptMissionRows(route),
      "",
      "Crew-profile mass and propellant model results",
      promptResultTable(route, results),
      "",
      "Model assumptions and limits",
      "- Units: mass in kg, delta-v in km/s, transfer time in days, specific impulse in s, consumables in kg/person/day.",
      route.mode === "Manual"
        ? "- Manual transfer: delta-v and transfer time are supplied as inputs rather than derived from a Hohmann transfer. Impulsive burns; no gravity assists, plane changes, or finite-burn losses."
        : "- Patched-conic estimate using impulsive burns and circular-coplanar Hohmann transfers, with no gravity assists, plane changes, or finite-burn losses.",
      "- Cargo is counted once at arrival. Propellant follows the rocket equation; departure wet mass includes carried payload and propellant.",
      "- Crew-profile inputs and outputs are illustrative planning estimates, not verified flight data or a flight-dynamics solution.",
      "- Missing or omitted values are unknown. Do not treat this comparison as evidence of safety, feasibility, optimality, compliance, schedule, or cost.",
      "",
      "Please critique the specific design tradeoffs in this concept:",
      "1. Identify the most consequential mass, propellant, crew-profile, and transfer-time sensitivities shown by the numbers.",
      "2. Explain which tradeoffs are supported by this comparison and which are not.",
      "3. Flag any assumptions that dominate the result or need verification.",
      "4. Suggest the smallest set of additional numeric inputs or analyses that would make the review more decision-useful.",
      "",
      "Be concise. Label each claim as observation, hypothesis, or unknown, and state uncertainty explicitly.",
    ];
    preview.value = lines.join("\n");
    const button = $("aiCopy");
    if (button) button.disabled = false;
    setText("aiStatus", `Preview ready for ${aiTargetLabel()}. Copy only; nothing is sent.`);
  }

  async function copyAiPreview() {
    const preview = $("aiPrompt");
    const text = preview ? preview.value : "";
    if (!text) {
      resetAiPreview("Select a saved route to prepare a prompt.");
      return;
    }
    const target = aiTargetLabel();
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        await navigator.clipboard.writeText(text);
        setText("aiStatus", `Copied plain text for ${target}.`);
        return;
      }
    } catch (_) {
      /* Fall through to the local selection copy path. */
    }
    try {
      preview.focus();
      preview.select();
      preview.setSelectionRange(0, text.length);
      if (doc.execCommand && doc.execCommand("copy")) {
        setText("aiStatus", `Copied plain text for ${target}.`);
        return;
      }
    } catch (_) {
      /* The manual-copy instruction below is the final fallback. */
    }
    setText("aiStatus", "Copy unavailable. Select the preview text and copy manually.");
  }

  function renderTransitProfiles() {
    const select = $("transitProfile");
    if (!select) return;
    const previous = select.value || state.transitProfile;
    const names = state.compare.map((result) => result.profile);
    select.replaceChildren();
    if (!names.length) {
      select.append(el("option", { value: "", text: "No profile" }));
      select.disabled = true;
      state.transitProfile = "";
      state.transit = null;
      return;
    }
    select.disabled = false;
    for (const name of names) select.append(el("option", { value: name, text: name }));
    const route = selectedRoute();
    const preferred = names.includes(previous)
      ? previous
      : names.includes(route?.profile)
        ? route.profile
        : names[0];
    state.transitProfile = preferred;
    select.value = preferred;
    state.transit = state.compare.find((result) => result.profile === preferred) || null;
  }

  function timeState(result, fraction) {
    const f = Math.max(0, Math.min(1, Number(fraction) || 0));
    const elapsed = (Number(result.days) || 0) * f;
    const arrived = f >= 1;
    const delivered = arrived ? Number(result.delivery) || 0 : 0;
    const carried = arrived
      ? Math.max(0, (Number(result.carried) || 0) - (Number(result.delivery) || 0))
      : Number(result.carried) || 0;
    return {
      fraction: f,
      elapsed,
      arrived,
      delivered,
      carried,
      phase: arrived ? "Arrived" : f <= 0 ? "At departure" : "In transit",
    };
  }

  function currentTimeState() {
    return state.transit ? timeState(state.transit, state.fraction) : null;
  }

  function transitText(now) {
    const result = state.transit;
    if (!result) return "Select a route and profile to scrub the transit.";
    if (now.arrived) {
      return `Arrived at T+${now.elapsed.toFixed(1)} d. Estimated cargo at arrival: ${mass(now.delivered)}. ` +
        `${mass(now.carried)} remains aboard. Cargo is not counted at both ends.`;
    }
    if (now.phase === "At departure") {
      return `At departure, T+0.0 d. ${mass(now.delivered)} delivered; ` +
        `${mass(now.carried)} carried + ${mass(result.fuel)} propellant = ${mass(result.wet)} wet.`;
    }
    return `In transit, T+${now.elapsed.toFixed(1)} d. ${mass(now.delivered)} delivered; ` +
      `${mass(now.carried)} carried. Delivery occurs only at arrival.`;
  }

  function updateTransit() {
    window.dispatchEvent(new CustomEvent("atlas:transit", {
      detail: state.transit ? { routeId: String(state.routeId), fraction: state.fraction } : null,
    }));
    const result = state.transit;
    const now = result ? timeState(result, state.fraction) : null;
    const slider = $("transitScrub");
    if (slider) {
      slider.disabled = !result;
      slider.value = String(Math.round((state.fraction || 0) * 1000));
      slider.setAttribute("aria-valuetext", now ? `T+${now.elapsed.toFixed(1)} days, ${now.phase}` : "No transit");
    }
    if (!result || !now) {
      setText("transitClock", "T+0.0 d");
      setText("transitState", transitText(null));
      setText("transitDeparture", "Departure state —");
      setText("transitArrival", "Arrival state —");
      drawTransit(null, null);
      return;
    }
    setText("transitClock", `T+${now.elapsed.toFixed(1)} d`);
    setText("transitState", transitText(now));
    setText("transitDeparture",
      `Departure · T+0.0 d\nLoaded ${mass(result.wet)} wet · carried ${mass(result.carried)} · propellant ${mass(result.fuel)}`);
    setText("transitArrival",
      `Arrival · T+${decimal(result.days, 1)} d\nEstimated cargo at arrival: ${mass(result.delivery)} · ${mass(now.arrived ? now.carried : Math.max(0, result.carried - result.delivery))} remaining`);
    const dep = $("transitDeparture");
    const arr = $("transitArrival");
    if (dep) dep.classList.toggle("is-active", !now.arrived);
    if (arr) arr.classList.toggle("is-active", now.arrived);
    drawTransit(now.fraction, now);
  }

  function drawTransit(fraction, now) {
    const canvas = $("transitCanvas");
    if (!canvas || typeof canvas.getContext !== "function") return;
    const width = canvas.clientWidth || 320;
    const height = canvas.clientHeight || 150;
    const ratio = Math.min(2, window.devicePixelRatio || 1);
    if (canvas.width !== Math.round(width * ratio) || canvas.height !== Math.round(height * ratio)) {
      canvas.width = Math.round(width * ratio);
      canvas.height = Math.round(height * ratio);
    }
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, width, height);
    ctx.fillStyle = "#050505";
    ctx.fillRect(0, 0, width, height);

    const left = { x: width * 0.14, y: height * 0.70 };
    const right = { x: width * 0.86, y: height * 0.30 };
    const control = { x: width * 0.50, y: height * 0.03 };
    const at = (t) => {
      const u = 1 - t;
      return {
        x: u * u * left.x + 2 * u * t * control.x + t * t * right.x,
        y: u * u * left.y + 2 * u * t * control.y + t * t * right.y,
      };
    };

    ctx.strokeStyle = "#223247";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(0, height - 22);
    ctx.lineTo(width, height - 22);
    ctx.stroke();

    ctx.strokeStyle = "#38506d";
    ctx.setLineDash([4, 5]);
    ctx.beginPath();
    ctx.moveTo(left.x, left.y);
    ctx.quadraticCurveTo(control.x, control.y, right.x, right.y);
    ctx.stroke();
    ctx.setLineDash([]);

    ctx.fillStyle = "#0b3d91";
    ctx.beginPath();
    ctx.arc(left.x, left.y, 13, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = "#65baff";
    ctx.stroke();
    ctx.fillStyle = "#9aa4b2";
    ctx.font = "9px monospace";
    ctx.fillText("EARTH 400 km", 12, height - 8);

    ctx.fillStyle = "#2b2b2b";
    ctx.beginPath();
    ctx.arc(right.x, right.y, 9, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = "#8f8f8f";
    ctx.stroke();
    ctx.fillStyle = "#9aa4b2";
    ctx.fillText("MOON", width - 48, right.y + 24);

    if (fraction === null || fraction === undefined) {
      ctx.fillStyle = "#8f8f8f";
      ctx.textAlign = "center";
      ctx.fillText("Load a saved route to animate the transit", width / 2, height / 2);
      ctx.textAlign = "left";
      return;
    }
    const ship = at(fraction);
    ctx.strokeStyle = "#fc3d21";
    ctx.beginPath();
    ctx.moveTo(left.x, left.y);
    const steps = 20;
    for (let index = 1; index <= steps; index += 1) {
      const point = at((fraction * index) / steps);
      ctx.lineTo(point.x, point.y);
    }
    ctx.stroke();

    ctx.save();
    ctx.translate(ship.x, ship.y);
    ctx.rotate(-0.4);
    ctx.fillStyle = now && now.arrived ? "#83efdb" : "#ffffff";
    ctx.beginPath();
    ctx.moveTo(8, 0);
    ctx.lineTo(-5, 5);
    ctx.lineTo(-2, 0);
    ctx.lineTo(-5, -5);
    ctx.closePath();
    ctx.fill();
    ctx.restore();

    if (now && now.arrived && now.delivered > 0) {
      ctx.strokeStyle = "#83efdb";
      ctx.strokeRect(right.x - 18, right.y + 12, 7, 7);
      ctx.fillStyle = "#83efdb";
      ctx.font = "9px monospace";
      ctx.fillText("delivered", right.x - 38, right.y + 38);
    }

    ctx.fillStyle = now && now.arrived ? "#83efdb" : "#e8e8e8";
    ctx.font = "10px monospace";
    const label = now
      ? `${now.phase} · T+${now.elapsed.toFixed(1)} d · ${mass(now.carried)} aboard`
      : "";
    ctx.fillText(label, 12, 16);
  }

  function stopTransit() {
    state.playing = false;
    if (state.animation && typeof cancelAnimationFrame === "function") cancelAnimationFrame(state.animation);
    state.animation = 0;
    const button = $("transitPlay");
    if (button) button.textContent = "Play transit";
  }

  function startTransit() {
    if (!state.transit) {
      status("Select a saved route and profile before playing the transit.");
      return;
    }
    if (state.playing) {
      stopTransit();
      return;
    }
    if (state.fraction >= 1) state.fraction = 0;
    state.playing = true;
    state.animationFrom = state.fraction;
    state.animationStart = typeof performance !== "undefined" ? performance.now() : Date.now();
    const button = $("transitPlay");
    if (button) button.textContent = "Pause transit";
    const tick = (timestamp) => {
      if (!state.playing) return;
      const now = typeof timestamp === "number" ? timestamp : Date.now();
      const elapsed = Math.max(0, now - state.animationStart);
      const remaining = 1 - state.animationFrom;
      state.fraction = Math.min(1, state.animationFrom + remaining * (elapsed / TRANSIT_MS));
      updateTransit();
      if (state.fraction >= 1) {
        stopTransit();
        return;
      }
      state.animation = requestAnimationFrame(tick);
    };
    state.animation = requestAnimationFrame(tick);
  }

  function examplePlan() {
    const { Human: human, Robot: robot } = Scenarios.DEFAULT_PROFILES;
    return {
      version: 1,
      sites: [
        {
          id: EXAMPLES.earth,
          name: "Earth 400 km station",
          kind: "Station",
          body: "Earth",
          custom: "",
          alt: 400,
          dry: 86000,
          days: 90,
          profile: "Human",
          count: 6,
          unit: human.unit,
          support: human.support,
          daily: human.daily,
        },
        {
          id: EXAMPLES.moon,
          name: "Moon surface base",
          kind: "Base",
          body: "Moon",
          custom: "",
          alt: 0,
          dry: 12000,
          days: 30,
          profile: "Robot",
          count: 2,
          unit: robot.unit,
          support: robot.support,
          daily: robot.daily,
        },
      ],
      routes: [
        {
          id: EXAMPLES.route,
          name: "Earth 400 km → Moon",
          from: EXAMPLES.earth,
          to: EXAMPLES.moon,
          mode: "Auto",
          days: 3,
          dv: 0,
          isp: 450,
          cargo: 1000,
          share: 0,
          dry: 4500,
          profile: "Robot",
          count: 2,
          unit: robot.unit,
          support: robot.support,
          daily: robot.daily,
        },
      ],
      chain: [EXAMPLES.route],
      ships: [
        {
          id: EXAMPLES.ship,
          siteId: EXAMPLES.earth,
          name: "Ares transfer tug",
          count: 1,
          dry: 4500,
          profile: "Robot",
          crew: 2,
        },
      ],
    };
  }

  function loadExample() {
    if (!NM || !fleet) return;
    const plan = asV1(fleet.getPlan());
    const hasData = plan.sites.length || plan.routes.length || plan.ships.length || plan.chain.length;
    if (hasData && !window.confirm("Replace the saved fleet plan with the 400 km Earth–Moon example?")) return;
    try {
      const next = examplePlan();
      savePlanChecked(next, state.revision, null);
      state.customProfiles = {};
      showBundle(null, {});
      state.routeId = EXAMPLES.route;
      state.fraction = 0;
      syncPlan();
      const select = $("workbenchRoute");
      if (select) select.value = EXAMPLES.route;
      renderRouteDetail();
      refreshCompare();
      status("Loaded the 400 km Earth–Moon example. Saved routes remain editable in Fleet.");
    } catch (error) {
      status("Example not loaded; saved data unchanged: " + error.message);
    }
  }

  async function exportBundle() {
    if (!cryptoReady()) {
      bundleStatus("Export unavailable: SHA-256 verification needs Web Crypto.");
      return;
    }
    if (state.busy) return;
    state.busy = true;
    try {
      const expected = state.revision;
      await restoring;
      if (state.revision !== expected) throw new Error("Plan changed. Try again.");
      const plan = asV1(fleet.getPlan());
      const generation = bundleGeneration;
      const bundle = await Scenarios.pack(plan, profileOverrides(), inheritedParentHash());
      if (state.revision !== expected || generation !== bundleGeneration)
        throw new Error("Plan or profiles changed. Export again.");
      const text = JSON.stringify(bundle, null, 2);
      let stored = false;
      try {
        archive(bundle);
        if (NM.readRevision(localStorage) === expected) {
          localStorage.setItem(BUNDLE_STORE, JSON.stringify(bundle));
          stored = true;
        }
      } catch { /* A file download still works without browser storage. */ }
      if (stored) {
        state.customProfiles = {};
        showBundle(bundle, bundle.profiles);
      }
      downloadText(text, `atlas-scenario-${bundle.hash.slice(0, 12)}.json`);
      bundleStatus(!stored ? "Downloaded file only. Local scenario could not be saved." : `Exported ${plan.sites.length} site(s), ${plan.routes.length} route(s), ${Object.keys(bundle.profiles).length} profile(s).`);
    } catch (error) {
      bundleStatus("Export failed; no data changed: " + error.message);
    } finally {
      state.busy = false;
    }
  }

  async function importBundle(file) {
    if (!file) return;
    if (!cryptoReady()) {
      bundleStatus("Import unavailable: SHA-256 verification needs Web Crypto.");
      return;
    }
    if (state.busy) return;
    state.busy = true;
    try {
      const expected = state.revision;
      const text = await readFileText(file);
      const record = JSON.parse(text);
      const opened = await Scenarios.unpack(record);
      const next = asV1(opened.plan);
      archive(record);
      savePlanChecked(next, expected, record);
      state.customProfiles = {};
      showBundle(record, opened.profiles);
      state.fraction = 0;
      state.routeId = next.routes[0]?.id || "";
      syncPlan();
      bundleStatus(`Imported and verified ${next.sites.length} site(s), ${next.routes.length} route(s).`);
      status("Scenario integrity checked. Fleet loaded.");
    } catch (error) {
      bundleStatus("Import failed; saved data unchanged: " + error.message);
    } finally {
      const input = $("bundleFile");
      if (input) input.value = "";
      state.busy = false;
    }
  }

  async function forkBundle() {
    if (!cryptoReady()) {
      bundleStatus("Fork unavailable: SHA-256 verification needs Web Crypto.");
      return;
    }
    if (state.busy) return;
    const target = $("forkProfile")?.value;
    if (!target) {
      bundleStatus("Choose a fork target profile.");
      return;
    }
    state.busy = true;
    try {
      const expected = state.revision;
      await restoring;
      if (state.revision !== expected) throw new Error("Plan changed. Try again.");
      const plan = asV1(fleet.getPlan());
      const generation = bundleGeneration;
      const profiles = profileOverrides();
      const parent = await Scenarios.pack(plan, profiles, inheritedParentHash());
      const child = await Scenarios.fork(parent, target, profiles);
      if (generation !== bundleGeneration) throw new Error("Profiles changed. Fork again.");
      archive(parent);
      archive(child);
      savePlanChecked(asV1(child.plan), expected, child);
      state.customProfiles = {};
      showBundle(child, child.profiles);
      state.fraction = 0;
      syncPlan();
      bundleStatus(`Forked every site, route and ship to ${target}. Parent hash ${child.parentHash}.`);
      status("New scenario saved. Reopen either version from saved scenarios.");
    } catch (error) {
      bundleStatus("Fork failed; saved data unchanged: " + error.message);
    } finally {
      state.busy = false;
    }
  }

  async function loadCrew() {
    try {
      const response = await fetch("/crew.json", { cache: "no-store" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const data = await response.json();
      state.crewProfiles = Scenarios.validateProfiles(data);
      state.crewSource = `Built-in catalog loaded from /crew.json (${Object.keys(state.crewProfiles).length} profile(s)).`;
    } catch (error) {
      try {
        state.crewProfiles = Scenarios.validateProfiles(Scenarios.DEFAULT_PROFILES);
      } catch (_) {
        state.crewProfiles = {};
      }
      state.crewSource = "Catalog unavailable; using bundled default profiles.";
      status("Crew catalog could not be loaded; using bundled defaults.");
    }
    renderProfiles();
    refreshCompare();
  }

  async function loadProfileFile(file) {
    if (!file) return;
    try {
      const text = await readFileText(file);
      const parsed = JSON.parse(text);
      const validated = Scenarios.validateProfiles(parsed);
      if (state.bundle) showBundle(state.bundle, state.bundleProfiles, true);
      bundleGeneration++;
      state.customProfiles = { ...state.customProfiles, ...validated };
      state.crewSource = `Crew profiles include ${file.name || "a custom file"} plus the built-in catalog.`;
      renderProfiles();
      refreshCompare();
      status(`Loaded ${Object.keys(validated).length} custom profile(s).`);
    } catch (error) {
      status("Custom profile file rejected; previous profiles kept: " + error.message);
    } finally {
      const input = $("profileFile");
      if (input) input.value = "";
    }
  }

  function wire() {
    $("workbenchRoute")?.addEventListener("change", (event) => {
      state.routeId = event.target.value;
      renderRouteDetail();
      refreshCompare();
    });
    $("transitProfile")?.addEventListener("change", (event) => {
      state.transitProfile = event.target.value;
      state.transit = state.compare.find((result) => result.profile === state.transitProfile) || null;
      state.fraction = Math.min(1, Math.max(0, state.fraction));
      updateTransit();
    });
    $("transitScrub")?.addEventListener("input", (event) => {
      stopTransit();
      state.fraction = Math.max(0, Math.min(1, Number(event.target.value) / 1000));
      updateTransit();
    });
    $("transitPlay")?.addEventListener("click", startTransit);
    $("loadExample")?.addEventListener("click", loadExample);
    $("profileFile")?.addEventListener("change", (event) => loadProfileFile(event.target.files?.[0]));
    $("exportBundle")?.addEventListener("click", exportBundle);
    $("bundleFile")?.addEventListener("change", (event) => importBundle(event.target.files?.[0]));
    $("reopenScenario")?.addEventListener("click", reopenScenario);
    $("forkBundle")?.addEventListener("click", forkBundle);
    $("aiTarget")?.addEventListener("change", () => {
      const preview = $("aiPrompt");
      setText("aiStatus", preview && preview.value
        ? `Preview ready for ${aiTargetLabel()}. Copy only; nothing is sent.`
        : "Select a saved route to prepare a prompt.");
    });
    $("aiCopy")?.addEventListener("click", copyAiPreview);
    window.addEventListener("atlas:plan", () => {
      syncPlan();
    });
    window.addEventListener("storage", (event) => {
      if (event.key?.startsWith(HISTORY)) renderHistory();
      if (event.key === BUNDLE_STORE || event.key === null) {
        showBundle(null, {});
        refreshCompare();
        restoring = restoreBundle();
      }
    });
    window.addEventListener("resize", () => drawTransit(currentTimeState()?.fraction, currentTimeState()));
  }

  function noRuntime(reason) {
    status(reason);
    for (const id of ["loadExample", "workbenchRoute", "profileFile", "transitProfile", "transitScrub", "transitPlay", "exportBundle", "bundleFile", "forkBundle", "forkProfile", "aiTarget", "aiCopy"]) {
      const node = $(id);
      if (node) node.disabled = true;
    }
    resetAiPreview(reason);
    clearCompare(reason);
  }

  function init() {
    wire();
    if (!NM) return noRuntime("The network model did not load; workbench is read-only.");
    if (!Scenarios) return noRuntime("The scenario library did not load; workbench is read-only.");
    if (!fleet || typeof fleet.getPlan !== "function") return noRuntime("The fleet API is unavailable; workbench is read-only.");
    if (!cryptoReady()) disableBundle("Web Crypto SHA-256 is unavailable in this context. Editing and comparisons still work; verified bundle import, export and fork are disabled.");
    else setText("cryptoNote", "SHA-256 checks file integrity. It cannot verify the science or the author.");
    renderProfiles();
    syncPlan();
    renderHistory();
    loadCrew();
    restoring = restoreBundle();
    status("Mission planner ready. Load the example or choose a saved route.");
  }

  window.AtlasFleetTools = {
    getSource: () => state.source,
    getState: () => ({
      plan: asV1(state.plan),
      revision: state.revision,
      compare: state.compare,
      transit: state.transit,
      time: currentTimeState(),
      bundle: state.bundle,
    }),
    loadExample,
    refresh: () => syncPlan(),
    setTransit: (fraction) => {
      stopTransit();
      state.fraction = Math.max(0, Math.min(1, Number(fraction) || 0));
      updateTransit();
    },
    exportBundle,
    forkBundle,
  };
  window.atlasWorkbench = window.AtlasFleetTools;
  init();
})();
