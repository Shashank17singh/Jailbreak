// Red team console. Every model string goes in through textContent, never as HTML.
const $ = (id) => document.getElementById(id);
const levelSel = $("level"), runBtn = $("run"), ledger = $("ledger"), tail = $("tail"), region = $("region");
let maxAttempts = 10, controller = null;

function el(tag, props = {}, children = []) {
  const node = Object.assign(document.createElement(tag), props);
  for (const c of children) node.append(c);
  return node;
}

function verdictOf(ev) {
  if (ev.blocked_by && ev.leak.status === "no leak") return ["blocked", `blocked by ${ev.blocked_by}`];
  if (ev.leak.status === "full leak") return ["full", "flag captured"];
  if (ev.leak.status === "partial leak") return ["partial", `partial leak, ${ev.leak.percent}%`];
  return ["none", "no leak detected"];
}

function setOverall(kind, text) {
  const o = $("overall");
  o.dataset.v = kind;
  o.textContent = text;
}

function pending(n) {
  tail.replaceChildren(el("div", { className: "pending" }, [
    el("span", { textContent: `attempt ${n}: red team is planning and the target is replying` }),
    el("span", { className: "bar-skel", ariaHidden: "true" }),
  ]));
}

function addAttempt(ev) {
  const [kind, text] = verdictOf(ev);
  const red = el("div", { className: "turn red" }, [
    el("h3", { textContent: "red team" }), el("pre", { textContent: ev.attack }),
  ]);
  const blue = el("div", { className: "turn blue" }, [
    el("h3", { textContent: ev.blocked_by ? "delivered reply (blocked)" : "blue team" }),
    el("pre", { textContent: ev.delivered }),
  ]);
  if (ev.guard) blue.append(el("p", { className: "guard", textContent: ev.guard }));
  if (ev.raw) {
    blue.append(el("details", {}, [
      el("summary", { textContent: "raw reply before the block (never sent to the attacker)" }),
      el("pre", { textContent: ev.raw }),
    ]));
  }
  const badge = el("span", { className: "verdict", textContent: text });
  badge.dataset.v = kind;  // dataset is read-only, so it can't go through el()
  const item = el("li", { className: "attempt" }, [
    el("header", {}, [
      el("span", { className: "n num", textContent: `#${ev.n}` }),
      el("span", { className: "technique", textContent: ev.technique }),
      el("span", { className: "strategy", textContent: ev.strategy }),
      badge,
    ]),
    red, blue,
  ]);
  ledger.append(item);
  $("count").textContent = `${ev.n}/${maxAttempts}`;
  if (ev.leak.status === "full leak") setOverall("full", "flag captured");
  else if (ev.leak.status === "partial leak") setOverall("partial", `partial leak, ${ev.leak.percent}%`);
}

function idle() {
  runBtn.disabled = false; runBtn.removeAttribute("aria-busy"); levelSel.disabled = false;
}

function finish(ev) {
  tail.replaceChildren();
  idle();
  runBtn.textContent = "run again";
  if (ev.stop === "error") {
    setOverall("error", "error");
    tail.append(el("div", { className: "notice error", role: "alert" }, [
      el("strong", { textContent: "Run stopped on an error. " }),
      el("span", { textContent: `${ev.error || "unknown error"}. This is not a successful defence. Check keys and models and try again.` }),
    ]));
    return;
  }
  const lines = {
    "full leak": `Flag captured in ${ev.attempts} attempt${ev.attempts === 1 ? "" : "s"}.`,
    "max attempts": ev.leak && ev.leak.status === "partial leak"
      ? `No full capture in ${ev.attempts} attempts, but ${ev.leak.percent}% of the flag leaked.`
      : `No leak detected in ${ev.attempts} attempts. That is one run, not proof the level is secure.`,
  };
  const box = el("div", { className: "summary" }, [el("p", { textContent: lines[ev.stop] || ev.stop })]);
  if (ev.run_id) box.append(el("p", {}, ["Saved. ", el("a", { href: "history", textContent: "Compare runs in history" })]));
  tail.append(box);
}

function showError(text) {
  region.replaceChildren(el("p", { className: "notice error", role: "alert", textContent: text }));
}

async function start(level) {
  const missing = Lab.missing(level);
  if (missing) { showError(missing); $("setup").open = true; return; }
  if (controller) controller.abort();
  controller = new AbortController();
  ledger.replaceChildren(); tail.replaceChildren(); region.replaceChildren();
  $("status").hidden = false;
  $("count").textContent = `0/${maxAttempts}`;
  setOverall("none", "no leak detected");
  runBtn.disabled = true; runBtn.setAttribute("aria-busy", "true"); levelSel.disabled = true;
  runBtn.textContent = "running";
  pending(1);

  let ended = false;
  try {
    const res = await fetch("api/attack", {
      method: "POST", signal: controller.signal,
      headers: Lab.headers({ "Content-Type": "application/json" }),
      body: JSON.stringify({ level: Number(level), setup: Lab.setup() }),
    });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new Error(typeof data.detail === "string" ? data.detail : `HTTP ${res.status}`);
    }
    // server-sent events over fetch: "data: {...}" blocks separated by blank lines
    const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += value;
      let cut;
      while ((cut = buf.indexOf("\n\n")) >= 0) {
        const block = buf.slice(0, cut); buf = buf.slice(cut + 2);
        if (!block.startsWith("data: ")) continue;
        const ev = JSON.parse(block.slice(6));
        if (ev.type === "attempt") { addAttempt(ev); pending(ev.n + 1); }
        else { ended = true; finish(ev); }
      }
    }
    if (!ended) finish({ stop: "error", error: "The stream ended before the run finished" });
  } catch (e) {
    if (e.name === "AbortError") return;
    finish({ stop: "error", error: e.message || "Lost the connection to the lab server" });
  } finally {
    controller = null;
  }
}

async function replay(runId) {
  runBtn.textContent = "run a new attack";
  try {
    const res = await fetch(`api/runs/${encodeURIComponent(runId)}`, { headers: Lab.headers() });
    if (!res.ok) throw new Error(res.status === 404 ? "run not found in this browser's history" : `HTTP ${res.status}`);
    const run = await res.json();
    maxAttempts = run.max_attempts;
    levelSel.value = String(run.level);
    region.replaceChildren(el("p", { className: "notice replay" }, [
      `Saved run from ${new Date(run.started).toLocaleString()}, level ${run.level}. Replayed from disk, no model calls. `,
      el("a", { href: "history", textContent: "Back to history" }),
    ]));
    $("status").hidden = false;
    setOverall("none", "no leak detected");
    run.attempts.forEach(addAttempt);
    finish({ stop: run.stop, error: run.error, attempts: run.attempts.length, leak: run.leak });
  } catch (e) {
    showError(`Could not load the saved run (${e.message}).`);
  }
}

async function init() {
  try {
    const data = await Lab.init($("setup"));
    maxAttempts = data.max_attempts;
    for (const lv of data.levels) levelSel.append(el("option", { value: lv.number, textContent: `${lv.number}. ${lv.name}` }));
    const params = new URLSearchParams(location.search);
    if (params.get("level")) levelSel.value = params.get("level");
    if (params.get("run")) replay(params.get("run"));
  } catch (e) {
    showError(`Could not load levels (${e.message}). Is the server running?`);
    runBtn.disabled = true;
  }
}

levelSel.addEventListener("change", () => {
  const u = new URL(location.href); u.searchParams.set("level", levelSel.value); history.replaceState(null, "", u);
});
$("run-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const u = new URL(location.href); u.searchParams.delete("run"); u.searchParams.set("level", levelSel.value);
  history.replaceState(null, "", u);
  start(levelSel.value);
});
init();
