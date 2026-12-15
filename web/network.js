"use strict";
(async () => {
  const M = NetworkModel,
    $ = (id) => document.getElementById(id),
    form = $("draft");
  const key = M.storageKey;
  const status = (message) => ($("status").textContent = message);
  const node = (tag, text = "", cls = "") => {
    const el = document.createElement(tag);
    el.textContent = text;
    el.className = cls;
    return el;
  };
  const format = (n) =>
    Math.abs(n) >= 1e9 || (n !== 0 && Math.abs(n) < 0.001)
      ? n.toExponential(3)
      : n.toLocaleString("en-US", { maximumFractionDigits: 3 });
  const kg = (n) => format(n) + " kg";
  const host = (s) => (s.body === "Custom" ? s.custom : s.body);
  const crew = (profile, count) => ({ profile, count, ...M.profiles[profile] });
  function site(id, name, body, kind = "Station", alt = 400) {
    return {
      id,
      name,
      kind,
      body,
      custom: "",
      alt,
      dry: 12000,
      days: 90,
      ...crew("Robot", 2),
    };
  }
  function route(id, name, from, to) {
    return {
      id,
      name,
      from,
      to,
      mode: "Auto",
      days: 1,
      dv: 0,
      isp: 450,
      cargo: 1000,
      share: 0,
      dry: 4500,
      ...crew("Probe", 1),
    };
  }
  const sample = {
    version: 1,
    sites: [
      {
        ...site("earth", "Kepler Station", "Earth"),
        dry: 86000,
        ...crew("Human", 6),
      },
      site("moon", "Shackleton", "Moon", "Base", 0),
      {
        ...site("mars", "Arcadia", "Mars", "Base", 0),
        dry: 26000,
        ...crew("Robot", 4),
      },
    ],
    routes: [
      {
        ...route("out", "Lunar supply", "earth", "moon"),
        share: 25,
        ...crew("Robot", 2),
      },
      { ...route("return", "Sample return", "moon", "earth"), cargo: 40 },
      { ...route("cargo", "Mars cargo", "earth", "mars"), cargo: 3000 },
    ],
    chain: [],
  };
  let plan = sample,
    type,
    draft,
    saved = null,
    revision = 0,
    blocked = false,
    source = null;
  const isSite = () => type === "sites";
  const siteById = (id) => plan.sites.find((s) => s.id === id);
  const flightById = (id) => plan.routes.find((r) => r.id === id);
  const uid = () => crypto.randomUUID();
  const textOk = (x) =>
    typeof x === "string" &&
    x.trim() &&
    x.length <= 56 &&
    !/[\u0000-\u001f]/.test(x);
  function error(x, group, sites) {
    const base = group === "sites";
    if (!textOk(x.name)) return "Enter a name of 1–56 characters.";
    if (!Object.hasOwn(M.profiles, x.profile)) return "Choose a crew profile.";
    const numbers = [
      "dry",
      "count",
      "daily",
      "unit",
      "support",
      "days",
      ...(base ? ["alt"] : ["cargo", "isp", "share", "dv"]),
    ];
    if (numbers.some((k) => !Number.isFinite(x[k]) || x[k] < 0 || x[k] > 1e12))
      return "Complete all quantities using nonnegative numbers up to 10¹².";
    if (!Number.isInteger(x.count)) return "Use a whole number of crew units.";
    if (base) {
      if (!Object.hasOwn(M.bodies, x.body) && x.body !== "Custom")
        return "Unknown body.";
      if (
        typeof x.custom !== "string" ||
        x.custom.length > 56 ||
        (x.body === "Custom" && !textOk(x.custom))
      )
        return "Name the custom body.";
      return M.siteError(x);
    }
    const problem = M.routeError(x, sites);
    if (problem) return problem;
    const trip = M.budget(x, sites);
    if (!trip || !Number.isFinite(trip.wet * 1000))
      return "Unable to calculate this flight. Check endpoints, transfer mode and propulsion.";
    return "";
  }
  function validate(data) {
    if (
      data?.version !== 1 ||
      !Array.isArray(data.sites) ||
      !Array.isArray(data.routes) ||
      !Array.isArray(data.chain)
    )
      return "Expected an ATLAS network v1 file.";
    if (
      data.sites.length > 200 ||
      data.routes.length > 500 ||
      data.chain.length > 1000
    )
      return "Plan limit reached (200 sites, 500 flights or 1,000 itinerary legs).";
    const ids = new Set();
    for (const group of ["sites", "routes"]) {
      for (const x of data[group]) {
        if (
          typeof x?.id !== "string" ||
          !/^[A-Za-z0-9_-]{1,64}$/.test(x.id) ||
          ids.has(x.id)
        )
          return "Missing or duplicate identifier.";
        ids.add(x.id);
        const problem = error(x, group, data.sites);
        if (problem) return (textOk(x.name) ? x.name + " — " : "") + problem;
      }
    }
    let end;
    for (const id of data.chain) {
      const r = data.routes.find((x) => x.id === id);
      if (!r || (end && end !== r.from))
        return "Disconnected itinerary. Undo affected legs before changing endpoints.";
      end = r.to;
    }
    return "";
  }
  function save(data, message, replacing = false) {
    const problem = validate(data);
    if (problem) {
      status(problem);
      return false;
    }
    try {
      if (
        (!replacing && blocked) || localStorage.getItem(key) !== saved ||
        M.readRevision(localStorage) !== revision
      ) {
        status(
          "Storage changed or could not be loaded. Export the current plan before reloading.",
        );
        return false;
      }
      const next = JSON.stringify(data);
      const context = replacing ? null : AtlasScenarios.draftFor(source, data);
      revision = M.commitPlan(localStorage, data, revision, saved, context);
      if (replacing) source = null;
      saved = next;
      blocked = false;
    } catch {
      message =
        "Session only · Browser storage unavailable. Export JSON before leaving.";
    }
    plan = data;
    status(message);
    return true;
  }
  function fields() {
    $("fields").replaceChildren();
    function add(name, label, options) {
      const wrap = node("label", label);
      const input = node(options ? "select" : "input");
      input.name = name;
      if (options) {
        for (const value of options) {
          const [id, title] = Array.isArray(value) ? value : [value, value];
          input.add(new Option(title, id));
        }
      } else if (["name", "custom"].includes(name)) input.maxLength = 56;
      else {
        input.type = "number";
        input.min = 0;
        input.max = 1e12;
        input.step = name === "count" ? 1 : "any";
      }
      input.required = true;
      input.value = draft[name];
      wrap.append(input);
      $("fields").append(wrap);
    }
    add("name", isSite() ? "Site name" : "Flight name");
    if (isSite()) {
      add("body", "Body", [...Object.keys(M.bodies), "Custom"]);
      add("kind", "Facility", ["Station", "Base"]);
      add("custom", "Custom body");
      add("alt", "Orbit altitude · km");
      add("days", "Autonomy · days");
    } else {
      const sites = plan.sites.map((x) => [x.id, x.name + " · " + host(x)]);
      add("from", "Departure", sites);
      add("to", "Arrival", sites);
      add("mode", "Transfer", ["Auto", "Manual"]);
      add("isp", "Specific impulse · s");
      add("dv", "Total Δv · km/s");
      add("days", "Flight time · days");
      add("cargo", "Other cargo · kg");
      add("share", "Destination share · %");
    }
    add("dry", (isSite() ? "Site" : "Ship") + " dry mass · kg");
    add("profile", "Crew profile", Object.keys(M.profiles));
    add("count", "Crew units");
    add("unit", "Mass per unit · kg");
    add("support", "Support per unit · kg");
    add("daily", "Stores · kg/unit/day");
    visibility();
  }
  const control = (k) => form.elements.namedItem(k);
  function visibility() {
    function toggle(k, on) {
      const el = control(k);
      el.disabled = !on;
      el.parentElement.hidden = !on;
    }
    if (isSite()) {
      toggle("custom", draft.body === "Custom");
      toggle("alt", draft.kind === "Station");
    } else {
      toggle("dv", draft.mode === "Manual");
      toggle("days", draft.mode === "Manual");
    }
  }
  form.oninput = (e) => {
    const el = e.target;
    draft[el.name] = el.type === "number" ? el.valueAsNumber : el.value;
    if (el.name === "profile") {
      Object.assign(draft, M.profiles[draft.profile]);
      for (const k of ["unit", "support", "daily"]) control(k).value = draft[k];
    }
    if (el.name === "kind") {
      draft.alt = draft.kind === "Base" ? 0 : 400;
      control("alt").value = draft.alt;
    }
    if (el.name === "mode" && draft.mode === "Auto") {
      draft.dv = 0;
      draft.days = 1;
      control("days").value = 1;
      control("dv").value = 0;
    }
    visibility();
    preview();
  };
  function candidate(previewOnly = false) {
    const item = { ...draft, name: draft.name.trim() };
    if (previewOnly && !item.name) item.name = "Draft";
    if (isSite())
      item.custom = draft.body === "Custom" ? draft.custom.trim() : "";
    const rows = plan[type].slice(),
      i = rows.findIndex((x) => x.id === item.id);
    rows[i < 0 ? rows.length : i] = item;
    return { ...plan, [type]: rows };
  }
  function preview() {
    const box = $("preview");
    box.replaceChildren();
    function metric(label, value) {
      const line = node("div", label);
      line.append(node("b", value));
      box.append(line);
    }
    const problem = validate(candidate(true));
    $("save").disabled = Boolean(problem) || !draft.name.trim();
    if (!draft.name.trim())
      box.append(node("div", "Enter a name to save this draft.", "wide"));
    if (problem) {
      box.append(node("div", problem, "wide warning"));
      return;
    }
    const x = isSite()
      ? M.manifest(draft, draft.days)
      : M.budget(draft, plan.sites);
    if (!isSite()) {
      metric("Flight time", format(x.days) + " d");
      metric("Total Δv", format(x.dv) + " km/s");
      if (draft.mode === "Auto") {
        metric("Departure", format(x.departure) + " km/s");
        metric("Arrival", format(x.arrival) + " km/s");
        box.append(
          node(
            "div",
            "Ideal transfer · " +
              x.primary +
              " frame · No losses or launch windows",
            "wide",
          ),
        );
      } else
        box.append(
          node(
            "div",
            "Manual flight time and Δv · Feasibility unchecked",
            "wide",
          ),
        );
    }
    metric("Crew + support", kg(x.equipment));
    metric("Stores", kg(x.supplies));
    if (isSite()) {
      metric("Site mass", kg(x.total));
      metric("Daily usage", kg(draft.daily * draft.count));
      if (draft.body === "Custom")
        box.append(
          node("div", "Custom body · Supply manual flight budgets.", "wide"),
        );
    } else {
      metric("Delivered payload", kg(x.delivery));
      metric("Mass before fuel", kg(x.carried));
      metric("Propellant", kg(x.fuel));
      metric("Departure mass", kg(x.wet));
      if (draft.share)
        box.append(
          node(
            "div",
            "Destination share includes crew and supplies. Avoid counting them twice.",
            "wide",
          ),
        );
    }
    const compare = node("section", "", "wide comparison");
    compare.append(
      node(
        "div",
        "Default " +
          (isSite() ? "site mass" : "departure mass") +
          " · " +
          draft.count +
          " units",
        "wide",
      ),
    );
    for (const profile of Object.keys(M.profiles)) {
      const option = { ...draft, ...crew(profile, draft.count) };
      const mass = isSite()
        ? M.manifest(option, option.days)?.total
        : M.budget(option, plan.sites)?.wet;
      const card = node("div", profile);
      card.append(
        node("span", Number.isFinite(mass) ? kg(mass) : "Out of range"),
      );
      compare.append(card);
    }
    box.append(compare);
  }
  function edit(group, x, scroll = true) {
    type = group;
    draft = { ...x };
    const exists = plan[group].some((r) => r.id === x.id);
    const label = isSite() ? "site" : "flight";
    $("mode").textContent = (exists ? "Edit " : "New ") + label;
    $("save").textContent = "Save " + label;
    $("copy").disabled = $("delete").disabled = !exists;
    fields();
    preview();
    board();
    if (scroll && matchMedia("(max-width:850px)").matches)
      document.querySelector(".editor").scrollIntoView();
  }
  function newSite(body = "Earth", scroll = true) {
    const known = Object.hasOwn(M.bodies, body);
    const x = site(uid(), "", known ? body : "Custom");
    if (!known) x.custom = body.slice(0, 56);
    edit("sites", x, scroll);
  }
  function openDefault() {
    if (plan.routes.length) edit("routes", plan.routes[0], false);
    else if (plan.sites.length) edit("sites", plan.sites[0], false);
    else newSite("Earth", false);
  }
  $("newSite").onclick = () => newSite();
  $("newRoute").onclick = () => {
    const from = flightById(plan.chain.at(-1))?.to || plan.sites[0].id;
    edit(
      "routes",
      route(uid(), "", from, plan.sites.find((s) => s.id !== from).id),
    );
  };
  $("copy").onclick = () =>
    edit(type, {
      ...draft,
      id: uid(),
      name: draft.name.slice(0, 49) + " copy",
    });
  $("delete").onclick = () => {
    if (
      isSite() &&
      (plan.routes.some((r) => [r.from, r.to].includes(draft.id)) ||
        plan.ships?.some((ship) => ship.siteId === draft.id))
    ) {
      status("Site in use. Remove its flights and stationed ships first.");
      return;
    }
    if (!isSite() && plan.chain.includes(draft.id)) {
      status("Flight in use. Remove its itinerary legs first.");
      return;
    }
    if (
      confirm("Delete this saved " + (isSite() ? "site" : "flight") + "?") &&
      save(
        { ...plan, [type]: plan[type].filter((x) => x.id !== draft.id) },
        "Deleted locally.",
      )
    )
      openDefault();
  };
  form.onsubmit = (e) => {
    e.preventDefault();
    if (save(candidate(), "Saved locally · Export JSON for a portable copy.")) {
      edit(
        type,
        plan[type].find((x) => x.id === draft.id),
        false,
      );
      if (matchMedia("(max-width:850px)").matches)
        document.querySelector(".board").scrollIntoView();
    }
  };
  function itinerary(chain) {
    if (save({ ...plan, chain }, "Itinerary saved locally.")) {
      board();
      preview();
    }
  }
  $("clear").onclick = () => itinerary([]);
  $("back").onclick = () => itinerary(plan.chain.slice(0, -1));
  function board() {
    $("counts").textContent =
      plan.sites.length + " sites · " + plan.routes.length + " flights";
    $("newRoute").disabled = plan.sites.length < 2;
    const legs = plan.chain.map(flightById);
    const end = legs.at(-1)?.to;
    for (const group of ["sites", "routes"]) {
      const list = $(group);
      list.replaceChildren();
      for (const x of plan[group]) {
        const row = node("div", "", "row");
        const button = node(
          "button",
          x.name,
          draft.id === x.id ? "current" : "",
        );
        button.onclick = () => edit(group, x);
        row.append(button);
        if (group === "sites") {
          const place =
            x.kind === "Base" ? "surface base" : format(x.alt) + " km station";
          button.append(
            node(
              "small",
              [
                host(x),
                place,
                x.count + " × " + x.profile,
                kg(M.manifest(x, x.days).total),
              ].join(" · "),
            ),
          );
        } else {
          const trip = M.budget(x, plan.sites);
          button.append(
            node(
              "small",
              siteById(x.from).name +
                " → " +
                siteById(x.to).name +
                " · " +
                x.profile +
                " · " +
                format(trip.days) +
                " d · " +
                kg(trip.wet) +
                " wet · " +
                x.mode,
            ),
          );
          const add = node("button", "+ Leg");
          add.disabled = Boolean(end && x.from !== end);
          add.title = add.disabled
            ? "Continue from " + siteById(end).name
            : "Append " + x.name;
          add.onclick = () => itinerary([...plan.chain, x.id]);
          row.append(add);
        }
        list.append(row);
      }
      if (!list.childElementCount)
        list.append(
          node(
            "p",
            group === "sites"
              ? "Create a station or surface base."
              : plan.sites.length < 2
                ? "Add two sites to plan a flight."
                : "Create a flight between saved sites.",
          ),
        );
    }
    $("back").disabled = $("clear").disabled = !legs.length;
    $("chain").textContent = legs.length
      ? [
          siteById(legs[0].from).name,
          ...legs.map((x) => siteById(x.to).name),
        ].join(" → ")
      : "Choose + Leg on a saved flight. Continue from its destination.";
    const totals = { days: 0, dv: 0, delivery: 0, fuel: 0, wet: 0 };
    for (const r of legs) {
      const trip = M.budget(r, plan.sites);
      for (const k of Object.keys(totals)) totals[k] += trip[k];
    }
    $("sums").textContent = legs.length
      ? [
          format(totals.days) + " days",
          format(totals.dv) + " km/s",
          kg(totals.delivery) + " delivered",
          kg(totals.fuel) + " propellant",
          kg(totals.wet) + " summed departures",
          "Each stop supplies a fresh ship. Waiting time excluded.",
        ].join(" · ")
      : "";
    diagram();
  }
  function diagram() {
    const container = $("diagram");
    container.replaceChildren();
    if (!plan.sites.length) return;
    const svg = (tag, attrs = {}, text = "") => {
      const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
      for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
      el.textContent = text;
      return el;
    };
    const width = 600,
      cols = Math.min(3, plan.sites.length);
    const height = 70 + Math.ceil(plan.sites.length / cols) * 116;
    const map = svg("svg", {
      class: "map",
      viewBox: "0 0 " + width + " " + height,
      "aria-label": "Schematic network of saved flights",
    });
    function interactive(group, x) {
      const g = svg("g", {
        role: "button",
        tabindex: 0,
        "aria-label": "Inspect " + x.name,
      });
      g.append(svg("title", {}, x.name));
      g.onclick = () => edit(group, x);
      g.onkeydown = (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          g.onclick();
        }
      };
      return g;
    }
    const points = new Map();
    plan.sites.forEach((s, i) =>
      points.set(s.id, [
        (((i % cols) + 0.5) * width) / cols,
        60 + Math.floor(i / cols) * 116 + (i % cols === 1 ? 42 : 0),
      ]),
    );
    const repetitions = new Map();
    for (const r of plan.routes) {
      const g = interactive("routes", r);
      const [x, y] = points.get(r.from),
        [u, v] = points.get(r.to);
      const dx = u - x,
        dy = v - y,
        len = Math.hypot(dx, dy);
      const pair = r.from + ":" + r.to;
      const index = repetitions.get(pair) || 0;
      repetitions.set(pair, index + 1);
      const bend = Math.min(98, len * 0.23) + index * 20;
      const cx = (x + u) / 2 + (dy * bend) / len,
        cy = (y + v) / 2 - (dx * bend) / len;
      const d = "M " + x + " " + y + " Q " + cx + " " + cy + " " + u + " " + v;
      const color =
        draft.id === r.id
          ? "#ffab72"
          : plan.chain.includes(r.id)
            ? "#84ffe3"
            : "#629be3";
      const mx = (x + u + 2 * cx) / 4,
        my = (y + v + 2 * cy) / 4;
      g.append(
        svg("path", {
          d,
          fill: "none",
          stroke: "transparent",
          "stroke-width": 16,
        }),
        svg("path", { d, fill: "none", stroke: color, "stroke-width": 2 }),
        svg("path", {
          d: "M-7 -5 L6 0 L-7 5 Z",
          fill: color,
          transform:
            "translate(" +
            mx +
            " " +
            my +
            ") rotate(" +
            (Math.atan2(dy, dx) * 180) / Math.PI +
            ")",
        }),
      );
      map.append(g);
    }
    const shorten = (s) => (s.length > 21 ? s.slice(0, 20) + "…" : s);
    for (const s of plan.sites) {
      const [x, y] = points.get(s.id),
        g = interactive("sites", s);
      const color = draft.id === s.id ? "#ffab72" : "#84ffe3";
      g.append(
        svg("circle", { cx: x, cy: y, r: 20, fill: "#08192e", stroke: color }),
        s.kind === "Base"
          ? svg("path", {
              d: "M-10 7 L0 -9 L10 7 Z",
              transform: "translate(" + x + " " + y + ")",
              fill: color,
            })
          : svg("rect", {
              x: x - 7,
              y: y - 7,
              width: 14,
              height: 14,
              fill: color,
            }),
        svg("text", { x, y: y + 36, "text-anchor": "middle" }, shorten(s.name)),
        svg(
          "text",
          { x, y: y + 52, "text-anchor": "middle", opacity: 0.78 },
          shorten(host(s)),
        ),
      );
      map.append(g);
    }
    container.append(map);
  }
  $("exportPlan").onclick = () => {
    const a = node("a");
    a.href = URL.createObjectURL(
      new Blob([JSON.stringify(plan, null, 2)], { type: "application/json" }),
    );
    a.download = "atlas-network.json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    status(
      "Exported saved sites, flights and itinerary. Draft changes excluded.",
    );
  };
  const blank = node("button", "New network");
  blank.id = "blankPlan";
  $("importPlan").after(blank);
  blank.onclick = () => {
    if (
      !confirm(
        "Start a blank network? This replaces the current sites, flights, itinerary and draft. Export JSON first to keep a copy.",
      )
    )
      return;
    if (
      save(
        { version: 1, sites: [], routes: [], chain: [] },
        "New network · Add two sites to plan a flight.",
      )
    ) {
      history.replaceState(null, "", location.pathname);
      newSite();
    }
  };
  $("importPlan").onclick = () => $("file").click();
  $("file").onchange = async (e) => {
    const file = e.target.files[0];
    e.target.value = "";
    if (!file) return;
    try {
      if (file.size > 2e6) throw Error("Maximum file size is 2 MB.");
      const data = JSON.parse(await file.text());
      const problem = validate(data);
      if (problem) throw Error(problem);
      if (
        confirm(
          "Replace your current network and draft with " +
            data.sites.length +
            " sites and " +
            data.routes.length +
            " flights?",
        ) &&
        save(data, "Imported network saved locally.", true)
      )
        openDefault();
    } catch (err) {
      status("Import failed · " + err.message);
    }
  };
  try {
    revision = M.readRevision(localStorage);
    saved = localStorage.getItem(key);
    if (saved) {
      const parsed = JSON.parse(saved);
      try {
        const opened = await AtlasScenarios.openSaved(localStorage.getItem(M.bundleKey), parsed);
        if (opened) {
          source = opened.record;
          M.setProfiles(opened.profiles);
        }
      } catch {
        // A damaged scenario must never supply profile values to the editor.
      }
      if (validate(parsed)) throw Error("Unsupported data");
      plan = parsed;
      status("Loaded local network.");
    } else
      status("Editable example · Save changes in this browser or export JSON.");
  } catch {
    blocked = Boolean(saved);
    status(
      blocked
        ? "Local plan could not be read. Import a valid network to replace it."
        : "Session only · Export JSON to preserve changes.",
    );
  }
  function destination() {
    let body;
    try {
      body = decodeURIComponent(location.hash.slice(1)).trim();
    } catch {
      body = "";
    }
    if (body) newSite(body);
    else openDefault();
  }
  window.addEventListener("hashchange", destination);
  destination();
})();
