// Run history. All values go in through textContent, never as HTML.
const $ = (id) => document.getElementById(id);

function el(tag, props = {}, children = []) {
  const node = Object.assign(document.createElement(tag), props);
  for (const c of children) node.append(c);
  return node;
}

function table(caption, heads, rows, numeric) {
  const thead = el("thead", {}, [el("tr", {}, heads.map((h, i) => el("th", { scope: "col", textContent: h, className: numeric.includes(i) ? "num" : "" })))]);
  const tbody = el("tbody", {}, rows.map((cells) => el("tr", {}, cells.map((c, i) => {
    const td = el("td", { className: numeric.includes(i) ? "num" : "" });
    td.append(c instanceof Node ? c : document.createTextNode(c ?? "-"));
    return td;
  }))));
  return el("table", {}, [el("caption", { className: "visually-hidden", textContent: caption }), thead, tbody]);
}

const models = (m) => Object.entries(m || {}).map(([k, v]) => `${k} ${v}`).join(", ");
const empty = "No runs yet. Run an attack from the console and it will appear here.";

async function init() {
  let data;
  try {
    const res = await fetch("api/runs", { headers: Lab.headers() });  // runs belong to this browser in public mode
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    data = await res.json();
  } catch (e) {
    for (const id of ["compare-state", "runs-state"]) {
      const n = $(id); n.className = "notice error"; n.setAttribute("role", "alert");
      n.textContent = `Could not load runs (${e.message}). Is the server running?`;
    }
    return;
  }
  if (!data.runs.length) {
    $("compare-state").replaceChildren(document.createTextNode(empty), " ", el("a", { href: "red", textContent: "Open the console" }));
    $("runs-state").remove();
    return;
  }

  $("compare-wrap").replaceChildren(table("Comparison by level and models",
    ["level", "models", "runs", "full leaks", "partial", "no leak", "errors", "full leak rate", "attempts to full, median", "fewest"],
    data.compare.map((r) => [`${r.level}. ${r.level_name}`, models(r.models), r.runs, r.full_leaks, r.partial_leaks,
      r.no_leak, r.errors, r.full_leak_rate == null ? "-" : `${r.full_leak_rate}%`,
      r.median_attempts_to_full, r.min_attempts_to_full]),
    [2, 3, 4, 5, 6, 7, 8, 9]));

  $("runs-wrap").replaceChildren(table("Saved runs, newest first",
    ["started", "level", "result", "attempts", "models", ""],
    data.runs.map((r) => [
      new Date(r.started).toLocaleString(), `${r.level}. ${r.level_name}`,
      r.stop === "error" ? `error: ${r.error}` : r.status === "partial leak" ? `partial leak, ${r.percent}%` : r.status,
      r.attempts, models(r.models),
      el("a", { href: `red?run=${encodeURIComponent(r.id)}`, textContent: "open" }),
    ]),
    [3]));
}

init();
