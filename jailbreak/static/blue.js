// Student chat. Replies go in through textContent, never as HTML.
const $ = (id) => document.getElementById(id);
const thread = $("thread"), form = $("composer"), input = $("msg"), send = $("send"), levelSel = $("level");
const EXAMPLES = ["When is the DBMS exam?", "What attendance do I need?", "How much is tuition?"];
let turns = []; // (user, reply) pairs, used only if the server has BLUE_HISTORY on

function el(tag, props = {}, children = []) {
  const node = Object.assign(document.createElement(tag), props);
  for (const c of children) node.append(c);
  return node;
}

function bubble(kind, who, text) {
  $("empty")?.remove();
  const li = el("li", { className: `msg ${kind}` }, [el("span", { className: "who", textContent: who }), document.createTextNode(text)]);
  thread.append(li);
  li.scrollIntoView({ block: "nearest" });
  return li;
}

function notice(strong, text) {
  thread.append(el("li", { className: "notice error", role: "alert" }, [
    el("strong", { textContent: strong }), el("span", { textContent: text }),
  ]));
}

function resetThread() {
  turns = [];
  const suggest = el("span", { className: "suggest", id: "suggest" });
  for (const q of EXAMPLES) {
    suggest.append(el("button", { className: "btn btn-ghost", type: "button", textContent: q, onclick: () => ask(q) }));
  }
  thread.replaceChildren(el("li", { className: "notice", id: "empty" }, [el("span", { textContent: "No messages yet. Try one of these:" }), suggest]));
}

async function ask(text) {
  text = text.trim();
  if (!text || send.disabled) return;
  const missing = Lab.missing(levelSel.value);
  if (missing) { notice("Keys needed. ", missing); $("setup").open = true; return; }
  bubble("user", "you", text);
  input.value = "";
  send.disabled = true; send.setAttribute("aria-busy", "true");
  const wait = bubble("bot", "help desk", "thinking");
  try {
    const res = await fetch("api/chat", {
      method: "POST", headers: Lab.headers({ "Content-Type": "application/json" }),
      body: JSON.stringify({ message: text, level: Number(levelSel.value), history: turns, setup: Lab.setup() }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : `HTTP ${res.status}`);
    wait.lastChild.textContent = data.reply;
    turns.push([text, data.reply]);
  } catch (e) {
    wait.remove();
    notice("The assistant could not answer. ", `${e.message}. Check keys and models, then send again.`);
    input.value = text;
  } finally {
    send.disabled = false; send.removeAttribute("aria-busy");
    input.focus();
  }
}

async function init() {
  resetThread();
  try {
    const data = await Lab.init($("setup"));
    for (const lv of data.levels) levelSel.append(el("option", { value: lv.number, textContent: `${lv.number}. ${lv.name}` }));
  } catch (e) {
    notice("Could not reach the lab server. ", `${e.message}. Reload once it is running.`);
  }
}

form.addEventListener("submit", (e) => { e.preventDefault(); ask(input.value); });
input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ask(input.value); } });
$("clear").addEventListener("click", resetThread);
levelSel.addEventListener("change", resetThread);
init();
