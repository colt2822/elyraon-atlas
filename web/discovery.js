const $ = (id) => document.getElementById(id);
const labels = Object.fromEntries(
  [...$("kind").options].map((o) => [o.value, o.text]),
);
const hints = {
  hidden:
    "Recover an unknown formula sampled from four families with fresh coefficients.",
  gravity:
    "Infer radial acceleration from simulated motion. Test on a second orbit.",
  period:
    "Infer the year length from numerical orbit crossings at different radii.",
  escape:
    "Recover the relation between launch radius and synthetic escape speed.",
  noise: "Negative control. Random observations should fail verification.",
  control:
    "Negative control. This wave lies outside the available expression library.",
};
let current;
function hint() {
  $("hint").textContent = hints[$("kind").value];
}
$("kind").onchange = hint;
hint();
async function request(path, data) {
  const res = await fetch(
    path,
    data
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(data),
        }
      : {},
  );
  const text = await res.text();
  let value;
  try {
    value = JSON.parse(text);
  } catch (e) {
    value = text;
  }
  if (!res.ok) {
    const detail =
      typeof value === "string" && value.trim()
        ? value.trim()
        : "Request failed (" + res.status + ").";
    throw Error(detail);
  }
  return value;
}
async function providerInfo() {
  const response = await fetch("/provider");
  const info = await response.json();
  if (!response.ok) throw Error("Provider status unavailable");
  return info;
}
const localProviders = ["local", "offline"],
  cloudNeedsConsent = (info) =>
    !localProviders.includes(info.provider) && info.enabled !== false;
function providerLabel(info) {
  const name = info.provider || "unknown";
  const label = name.charAt(0).toUpperCase() + name.slice(1);
  return info.local ? label + " (loopback)" : label + " (cloud)";
}
function providerBudget(info) {
  const parts = [
    "Cloud budget: " +
      info.cloud_requests_remaining +
      " of " +
      info.cloud_requests_limit +
      " requests remaining.",
  ];
  if (typeof info.cost_cap === "number")
    parts.push("Estimated max cost cap: $" + info.cost_cap + ".");
  if (typeof info.max_usd === "number")
    parts.push("ATLAS_MAX_USD: $" + info.max_usd + ".");
  return parts.join("\n");
}
function showProvider(info) {
  const el = $("provider");
  if (!el) return;
  el.textContent = info.enabled
    ? "Provider " +
      info.provider +
      (info.local
        ? " · local"
        : " · cloud budget " +
          info.cloud_requests_remaining +
          "/" +
          info.cloud_requests_limit) +
      " · max " +
      info.max_output_tokens +
      " output tokens"
    : "Provider offline. Model comparison unavailable.";
}
const exp = (x) => x.toExponential(2);
function formula(c) {
  return c.terms
    .map(
      (k, i) =>
        (c.weights[i] < 0 ? "− " : i ? " + " : "") +
        Number(Math.abs(c.weights[i]).toPrecision(6)) +
        (k === "1" ? "" : " · " + k),
    )
    .join(" ");
}
function score(...parts) {
  const row = document.createElement("div");
  row.className = "score";
  for (const value of parts) {
    const el = document.createElement("span");
    el.textContent = value;
    row.append(el);
  }
  return row;
}
function plot() {
  if (!current) return;
  const c = $("chart"),
    ctx = c.getContext("2d");
  const w = c.clientWidth,
    h = c.clientHeight;
  c.width = w * 2;
  c.height = h * 2;
  ctx.scale(2, 2);
  const groups = [current.training, current.holdout, current.curve],
    points = groups.flat();
  const xs = points.map((p) => p[0]),
    ys = points.map((p) => p[1]);
  const xmin = Math.min(...xs),
    xmax = Math.max(...xs),
    ymin = Math.min(...ys),
    ymax = Math.max(...ys);
  const X = (x) => 52 + ((w - 68) * (x - xmin)) / (xmax - xmin),
    Y = (y) => h - 30 - ((h - 56) * (y - ymin)) / (ymax - ymin);
  ctx.font = "11px monospace";
  ctx.fillStyle = "#94a7c1";
  ctx.strokeStyle = "#24354a";
  for (let i = 0; i < 5; i++) {
    const x = xmin + (i * (xmax - xmin)) / 4,
      y = ymin + (i * (ymax - ymin)) / 4;
    ctx.beginPath();
    ctx.moveTo(52, Y(y));
    ctx.lineTo(w - 16, Y(y));
    ctx.stroke();
    ctx.textAlign = "right";
    ctx.fillText(Number(y.toPrecision(3)), 44, Y(y) + 4);
    ctx.textAlign = "center";
    ctx.fillText(x.toFixed(2), X(x), h - 8);
  }
  ctx.beginPath();
  ctx.strokeStyle = "#ae96ff";
  ctx.lineWidth = 2;
  for (const [x, y] of current.curve) ctx.lineTo(X(x), Y(y));
  ctx.stroke();
  for (const j of [0, 1])
    for (const [x, y] of groups[j]) {
      ctx.save();
      ctx.translate(X(x), Y(y));
      ctx.fillStyle = j ? "#ffb57e" : "#83efdb";
      ctx.beginPath();
      if (j) {
        ctx.rotate(0.785);
        ctx.rect(-3, -3, 6, 6);
      } else ctx.arc(0, 0, 3, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }
}
window.addEventListener("resize", plot);
const sub = { run: null, prompt: "" };
function bindSubscription(id) {
  if (sub.run === id) return;
  sub.run = id;
  sub.prompt = "";
  $("subPrompt").value = "";
  $("subReply").value = "";
  $("subStatus").textContent = "";
  $("subResult").textContent = "";
}
function assistantName() {
  return $("assistant").value;
}
function subMessage(text) {
  $("subResult").textContent = text;
}
$("assistant").onchange = () =>
  subMessage("Selected assistant: " + assistantName() + " (not sent anywhere).");
function fallbackCopy() {
  const box = $("subPrompt");
  box.focus();
  box.select();
  try {
    if (!document.execCommand("copy")) throw Error();
    return true;
  } catch (e) {
    $("subStatus").textContent =
      "Copy unavailable. Select the preview and copy it manually.";
    return false;
  }
}
function copyPrompt() {
  const text = $("subPrompt").value;
  if (!text) {
    $("subStatus").textContent = "Prepare a prompt first.";
    return;
  }
  if (navigator.clipboard?.writeText)
    navigator.clipboard.writeText(text).then(
      () => ($("subStatus").textContent = "Prompt copied."),
      fallbackCopy,
    );
  else if (fallbackCopy())
    $("subStatus").textContent = "Prompt copied.";
}
$("copy").onclick = copyPrompt;
$("prepare").onclick = () => {
  if (!current) {
    $("subStatus").textContent = "Select a journal run first.";
    return;
  }
  const id = current.id;
  work(async () => {
    const res = await request("/discover", { prepare: id });
    if (res.id !== id || sub.run !== id || current?.id !== id) {
      $("subStatus").textContent =
        "Ignored a prompt for run #" +
        res.id +
        " because run #" +
        id +
        " is no longer selected.";
      return;
    }
    sub.prompt = res.prompt;
    $("subPrompt").value = res.prompt;
    $("subReply").value = "";
    $("subStatus").textContent =
      "Prompt for run #" + id + " ready. Copy it into " + assistantName() + ".";
  });
};
$("subScore").onclick = () => {
  if (!current) {
    subMessage("Select a journal run first.");
    return;
  }
  const id = current.id;
  if (sub.run !== id || !sub.prompt) {
    subMessage("Prepare the prompt for run #" + id + " before scoring.");
    return;
  }
  const assistant = assistantName().trim();
  if (!assistant) {
    subMessage("Choose the chat you used so the score is labelled.");
    return;
  }
  const reply = $("subReply").value.trim();
  if (!reply) {
    subMessage("Paste the shortlist JSON reply first.");
    return;
  }
  const body = reply.replace(/^```json\s*/, "").replace(/```\s*$/, "").trim();
  try {
    JSON.parse(body);
  } catch (e) {
    subMessage("Reply is not valid JSON. Paste only the shortlist array.");
    return;
  }
  work(async () => {
    let child;
    try {
      child = await request("/discover", { review: id, reply, assistant });
    } catch (e) {
      subMessage("Review rejected: " + e.message);
      return;
    }
    await refresh(child.id);
    subMessage(
      "Selected assistant: " +
        assistant +
        " · scored locally as run #" +
        child.id +
        " against run #" +
        id +
        (child.matches ? " · training rankings unchanged." : " · rankings differ."),
    );
  });
};
function show(r) {
  current = r;
  bindSubscription(r.id);
  const winner = r.checks.exhaustive;
  $("runName").textContent = "#" + r.id + " / " + labels[r.kind];
  $("result").textContent = winner.passed ? "PASS" : "REJECTED";
  $("result").className = winner.passed ? "pass" : "fail";
  $("formula").textContent = "y ≈ " + formula(winner.candidate);
  $("export").href = "/journal/" + r.id;
  $("units").textContent =
    {
      gravity: "Radius (AU) vs. acceleration (AU/yr²)",
      period: "Radius (AU) vs. period (yr)",
      escape: "Radius (AU) vs. speed (AU/yr)",
    }[r.kind] || "Synthetic x and y · dimensionless";
  const checks = $("checks");
  checks.replaceChildren();
  const proposedLabel = r.proposal?.model
    ? "Proposed · " + r.proposal.model + " · 3"
    : "Proposed model · 3";
  for (const [name, v] of Object.entries(r.checks)) {
    const el = score(
      {
        exhaustive: "Full search · 91",
        deepseek: proposedLabel,
        random: "Random · 3",
      }[name],
      formula(v.candidate),
      exp(v.error),
      v.passed ? "PASS" : "FAIL",
    );
    el.lastChild.className = v.passed ? "pass" : "fail";
    checks.append(el);
  }
  $("message").textContent =
    r.training.length +
    " training and " +
    r.holdout.length +
    " unseen points. Errors shown are relative RMS on unseen data. " +
    (r.proposal?.error || "") +
    (!r.parent
      ? ""
      : r.manualReview
        ? " Manually scored against #" + r.parent + "."
        : " Replay of #" +
          r.parent +
          (r.matches ? " matched exactly." : " differed."));
  $("rankTitle").textContent = "All " + r.ranked.length + " training scores";
  $("ranked").replaceChildren(
    ...r.ranked.map((c, i) => score("#" + (i + 1), formula(c), exp(c.loss))),
  );
  $("status").textContent = r.stamp + " UTC";
  plot();
}
async function refresh(id) {
  const list = await request("/journal");
  id = id || list[0]?.[0];
  if (id) show(await request("/journal/" + id));
  else {
    current = null;
    sub.run = null;
    sub.prompt = "";
    $("subPrompt").value = "";
    $("subReply").value = "";
    $("subStatus").textContent = "";
    $("subResult").textContent = "";
    $("replay").disabled = true;
    $("status").textContent = "No saved runs yet. Run a search to start.";
  }
  $("journal").replaceChildren(
    ...list.map(([n, date, k, pass]) => {
      const b = document.createElement("button");
      b.className = "entry" + (n === id ? " active" : "");
      b.title = date + " UTC";
      b.textContent = "#" + n + " " + labels[k];
      const tag = document.createElement("span");
      tag.textContent = pass ? "PASS" : "FAIL";
      tag.className = pass ? "pass" : "fail";
      b.append(tag);
      b.onclick = () => work(() => refresh(n));
      return b;
    }),
  );
}
async function work(fn) {
  const controls = document.querySelectorAll("button,select,input");
  controls.forEach((b) => (b.disabled = true));
  $("status").textContent = "Working…";
  try {
    await fn();
    if (!current) $("status").textContent = "Ready";
  } catch (e) {
    $("status").textContent = e.message;
  } finally {
    controls.forEach((b) => (b.disabled = false));
    $("replay").disabled = !current;
  }
}
function submit(payload) {
  work(async () => {
    const results = await request("/discover", payload);
    $("batch").textContent = "";
    if (payload.kind === "suite") {
      const positives = results.filter(
        (r) => !["control", "noise"].includes(r.kind),
      );
      const negatives = results.filter((r) =>
        ["control", "noise"].includes(r.kind),
      );
      $("batch").textContent =
        positives.filter((r) => r.checks.exhaustive.passed).length +
        "/4 laws matched · " +
        negatives.filter((r) => !r.checks.exhaustive.passed).length +
        "/2 controls rejected";
    }
    await refresh(results[0].id);
    $("journal").scrollTop = 0;
  });
}
$("run").onclick = async () => {
  const payload = { kind: $("kind").value, agent: $("agent").checked };
  if (!payload.agent) return submit(payload);
  let info;
  try {
    info = await providerInfo();
  } catch (err) {
    $("status").textContent = "Provider status unavailable. Nothing sent.";
    return;
  }
  showProvider(info);
  if (!info.enabled) {
    $("status").textContent = "Provider offline. Nothing sent.";
    return;
  }
  if (cloudNeedsConsent(info)) {
    const ok = confirm(
      "Send to " +
        providerLabel(info) +
        "?\n\nPayload: synthetic training pairs for \"" +
        labels[payload.kind] +
        "\", allowed term IDs and instructions, up to " +
        info.max_output_tokens +
        " output tokens.\n" +
        providerBudget(info) +
        "\n\nOK to send · Cancel to stop.",
    );
    if (!ok) {
      $("status").textContent = "Cancelled. Nothing sent.";
      return;
    }
    payload.cloud_consent = true;
  }
  submit(payload);
};
$("suite").onclick = () => submit({ kind: "suite" });
$("replay").onclick = () => {
  if (!current) {
    $("status").textContent = "Select a journal run first.";
    return;
  }
  submit({ replay: current.id });
};
providerInfo()
  .then(showProvider)
  .catch(() => showProvider({ enabled: false, provider: "offline" }));
work(() => refresh());
